"""
数据处理入口脚本 - 仅构建数据集，不执行推理
"""
import argparse
import sys
from pathlib import Path

project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from src.utils.logger import setup_logger, get_logger
from src.utils.config import load_config
from src.dataset import DatasetBuilder


def main():
    parser = argparse.ArgumentParser(description="KZ 数据集构建工具")
    parser.add_argument("--config", "-c", default="default", help="配置文件名称")
    parser.add_argument("--sample-rate", "-s", type=int, default=None, help="采样率")
    parser.add_argument("--output", "-o", default=None, help="输出文件路径")
    args = parser.parse_args()
    
    config_manager = load_config(args.config, str(project_root / "config"))
    
    log_config = config_manager._raw_config.get("logging", {})
    setup_logger(
        log_dir=log_config.get("log_dir", "logs"),
        level=log_config.get("level", "INFO"),
        console_output=log_config.get("console_output", True)
    )
    logger = get_logger(__name__)
    
    logger.info("=" * 60)
    logger.info("KZ 数据集构建工具")
    logger.info("=" * 60)
    
    dataset_config = config_manager.dataset
    sample_rate = args.sample_rate or dataset_config.sample_rate
    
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
    logger.info(f"类型分布: {builder.get_type_statistics()}")
    
    output_path = args.output or str(Path(dataset_config.output_dir) / "dataset.jsonl")
    builder.save_jsonl(output_path)
    
    vllm_output = str(Path(dataset_config.output_dir) / "dataset_vllm.jsonl")
    builder.save_vllm_format(vllm_output)
    
    logger.info("=" * 60)
    logger.info("数据集构建完成!")
    logger.info(f"输出文件: {output_path}")
    logger.info(f"vLLM格式: {vllm_output}")
    logger.info("=" * 60)


if __name__ == "__main__":
    main()
