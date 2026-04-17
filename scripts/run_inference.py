"""
推理入口脚本
"""
import argparse
import sys
import json
from pathlib import Path
from datetime import datetime

project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from src.utils.logger import setup_logger, get_logger
from src.utils.config import load_config
from src.dataset import DatasetBuilder
from src.vllm_inference import VLLMEngine, BatchRunner
from src.evaluator import JSONEvaluator, ReportGenerator


def create_output_dir(base_dir: str, model_name: str, prompt_dir: str) -> Path:
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    prompt_folder = Path(prompt_dir).name
    output_dir = Path(base_dir) / f"{timestamp}_{model_name}_{prompt_folder}"
    output_dir.mkdir(parents=True, exist_ok=True)
    
    (output_dir / "checkpoints").mkdir(exist_ok=True)
    (output_dir / "results").mkdir(exist_ok=True)
    (output_dir / "logs").mkdir(exist_ok=True)
    
    return output_dir


def save_config_snapshot(output_dir: Path, config_manager, config_name: str, args) -> Path:
    config_path = output_dir / "logs" / "config_snapshot.yaml"
    
    import yaml
    
    config_snapshot = {
        "run_info": {
            "timestamp": datetime.now().isoformat(),
            "config_name": config_name,
            "model": args.model or config_manager.current_model,
            "use_lora": not args.no_lora and config_manager.use_lora,
            "sample_rate": args.sample_rate,
        },
        "gpu": config_manager._raw_config.get("gpu", {}),
        "inference": config_manager._raw_config.get("inference", {}),
        "dataset": config_manager._raw_config.get("dataset", {}),
        "models": {
            args.model or config_manager.current_model: 
            config_manager._raw_config.get("models", {}).get(args.model or config_manager.current_model, {})
        },
        "current_model": args.model or config_manager.current_model,
        "use_lora": not args.no_lora and config_manager.use_lora,
    }
    
    with open(config_path, 'w', encoding='utf-8') as f:
        yaml.dump(config_snapshot, f, allow_unicode=True, default_flow_style=False)
    
    return config_path


def save_run_summary(output_dir: Path, metrics: dict, model_name: str, use_lora: bool) -> Path:
    summary_path = output_dir / "logs" / "run_summary.json"
    
    summary = {
        "run_time": datetime.now().isoformat(),
        "model": model_name,
        "use_lora": use_lora,
        "metrics": {
            "total_items": metrics.get("total_items", 0),
            "inference_success_rate": metrics.get("inference_success_rate", "0%"),
            "json_parse_success_rate": metrics.get("json_parse_success_rate", "0%"),
            "field_match_rate": metrics.get("field_match_rate", "0%"),
            "total_matched_fields": metrics.get("total_matched_fields", 0),
            "total_fields": metrics.get("total_fields", 0),
        },
        "type_statistics": metrics.get("type_statistics", {}),
    }
    
    with open(summary_path, 'w', encoding='utf-8') as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    
    return summary_path


def main():
    parser = argparse.ArgumentParser(description="KZ VLLM 推理框架")
    parser.add_argument("--config", "-c", default="default", help="配置文件名称")
    parser.add_argument("--model", "-m", default=None, help="模型名称 (覆盖配置文件)")
    parser.add_argument("--no-lora", action="store_true", help="禁用LoRA")
    parser.add_argument("--no-resume", action="store_true", help="禁用断点续传")
    parser.add_argument("--sample-rate", "-s", type=int, default=None, help="采样率")
    args = parser.parse_args()
    
    config_manager = load_config(args.config, str(project_root / "config"))
    
    model_name = args.model or config_manager.current_model
    use_lora = not args.no_lora and config_manager.use_lora
    
    output_config = config_manager._raw_config.get("output", {})
    dataset_config = config_manager.dataset
    
    output_dir = create_output_dir(
        output_config.get("base_dir", "outputs"),
        model_name,
        dataset_config.prompt_dir
    )
    
    log_config = config_manager._raw_config.get("logging", {})
    global_log_dir = log_config.get("log_dir", "logs")
    run_log_file = str(output_dir / "logs" / "run.log")
    
    setup_logger(
        log_dir=global_log_dir,
        level=log_config.get("level", "INFO"),
        console_output=log_config.get("console_output", True),
        log_file_prefix=f"run_{model_name}",
        extra_log_file=run_log_file
    )
    
    logger = get_logger(__name__)
    
    logger.info("=" * 60)
    logger.info("KZ VLLM 推理框架启动")
    logger.info("=" * 60)
    
    logger.info(f"使用模型: {model_name}")
    logger.info(f"使用LoRA: {use_lora}")
    
    config_snapshot_path = save_config_snapshot(output_dir, config_manager, args.config, args)
    logger.info(f"配置快照已保存: {config_snapshot_path}")
    
    sample_rate = args.sample_rate or dataset_config.sample_rate
    
    logger.info("Step 1: 构建数据集...")
    builder = DatasetBuilder(
        xlsx_path=dataset_config.input_xlsx,
        output_dir=dataset_config.output_dir,
        prompt_dir=dataset_config.prompt_dir,
        image_dir=dataset_config.image_dir if dataset_config.image_dir else None,
        sample_rate=sample_rate,
        target_types=dataset_config.target_types
    )
    
    items = builder.build()
    logger.info(f"数据集大小: {len(items)}")
    
    if len(items) == 0:
        logger.error("数据集为空，退出")
        return
    
    stats = builder.get_type_statistics()
    logger.info(f"类型分布: {stats}")
    
    logger.info(f"输出目录: {output_dir}")
    
    logger.info("Step 2: 初始化推理引擎...")
    model_config = config_manager.get_model(model_name)
    if not model_config:
        logger.error(f"模型配置不存在: {model_name}")
        return
    
    engine = VLLMEngine(
        model_config=model_config,
        inference_config=config_manager.inference,
        gpu_config=config_manager.gpu,
        use_lora=use_lora
    )
    
    checkpoint_config = config_manager._raw_config.get("checkpoint", {})
    
    runner = BatchRunner(
        engine=engine,
        output_dir=str(output_dir / "results"),
        checkpoint_dir=str(output_dir / "checkpoints") if checkpoint_config.get("enabled", True) else None
    )
    
    logger.info("Step 3: 执行批量推理...")
    results = runner.run(
        items=items,
        resume=not args.no_resume,
        save_interval=checkpoint_config.get("save_interval", 10)
    )
    
    logger.info("Step 4: 执行评估...")
    evaluator = JSONEvaluator()
    eval_results = evaluator.batch_evaluate(results)
    
    logger.info("Step 5: 生成报告...")
    report_path = str(output_dir / "results" / "inference_results.xlsx")
    report_gen = ReportGenerator(
        output_path=report_path,
        image_dir=dataset_config.image_dir if dataset_config.image_dir else None
    )
    report_gen.generate(results, eval_results, evaluator)
    
    metrics = evaluator.get_metrics()
    
    summary_path = save_run_summary(output_dir, metrics, model_name, use_lora)
    logger.info(f"运行摘要已保存: {summary_path}")
    
    logger.info("=" * 60)
    logger.info("推理完成!")
    logger.info(f"总测试数量: {metrics.get('total_items', 0)}")
    logger.info(f"推理成功率: {metrics.get('inference_success_rate', '0%')}")
    logger.info(f"JSON解析成功率: {metrics.get('json_parse_success_rate', '0%')}")
    logger.info(f"字段匹配率: {metrics.get('field_match_rate', '0%')}")
    logger.info(f"输出目录: {output_dir}")
    logger.info(f"报告路径: {report_path}")
    logger.info("=" * 60)


if __name__ == "__main__":
    main()
