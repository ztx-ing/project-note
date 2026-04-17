"""
批量推理运行器 - 支持断点续传、并行推理
"""
import json
import time
import threading
from pathlib import Path
from typing import Dict, Any, List, Optional, Callable
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed

from .engine import InferenceResult
from .vllm_engine import VLLMEngine
from ..utils.logger import get_logger
from ..utils.config import ConfigManager
from ..utils.checkpoint import CheckpointManager
from ..dataset.dataset_builder import InferenceItem

logger = get_logger(__name__)


class BatchRunner:
    def __init__(
        self,
        engine: VLLMEngine,
        output_dir: str,
        checkpoint_dir: Optional[str] = None,
        max_workers: int = 1
    ):
        self.engine = engine
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.max_workers = max_workers
        
        checkpoint_dir = checkpoint_dir or str(self.output_dir / "checkpoints")
        self.checkpoint_manager = CheckpointManager(checkpoint_dir)
        
        self._write_lock = threading.Lock()
        self._results: List[Dict[str, Any]] = []
        self._progress_callback: Optional[Callable] = None
    
    def set_progress_callback(self, callback: Callable[[int, int, InferenceResult], None]) -> None:
        self._progress_callback = callback
    
    def run(
        self,
        items: List[InferenceItem],
        resume: bool = True,
        save_interval: int = 10
    ) -> List[Dict[str, Any]]:
        total = len(items)
        logger.info(f"开始批量推理: {total} 条数据")
        
        config_hash = {
            "model": self.engine.model_name,
            "use_lora": self.engine.use_lora,
            "total_items": total
        }
        
        if resume:
            state = self.checkpoint_manager.load()
            if state and self.checkpoint_manager.validate_config(config_hash):
                logger.info(f"从断点恢复: {state.completed_items}/{state.total_items}")
                self._results = state.results.copy()
            else:
                self.checkpoint_manager.initialize(total, config_hash, self.engine.model_name)
        else:
            self.checkpoint_manager.initialize(total, config_hash, self.engine.model_name)
        
        pending_indices = self.checkpoint_manager.get_pending_indices(total)
        
        if not pending_indices:
            logger.info("所有数据已处理完成")
            return self._results
        
        logger.info(f"待处理: {len(pending_indices)} 条")
        
        with self.engine:
            for count, idx in enumerate(pending_indices, 1):
                item = items[idx]
                
                start_time = time.time()
                output = self.engine.inference(item.prompt, item.image_path)
                latency_ms = (time.time() - start_time) * 1000
                
                success = not output.startswith(("图片", "推理错误", "模型无输出"))
                
                result = {
                    "item_id": item.item_id,
                    "image_filename": item.image_filename,
                    "drawing_name": item.drawing_name,
                    "type_key": item.type_key,
                    "sheet_name": item.sheet_name,
                    "row_idx": item.row_idx,
                    "gt_json_str": item.gt_json_str,
                    "model_output": output,
                    "success": success,
                    "latency_ms": latency_ms
                }
                
                with self._write_lock:
                    self._results.append(result)
                
                self.checkpoint_manager.update(idx, result, success)
                
                if self._progress_callback:
                    self._progress_callback(
                        self.checkpoint_manager.state.completed_items,
                        total,
                        InferenceResult(
                            item_id=item.item_id,
                            success=success,
                            output=output,
                            latency_ms=latency_ms
                        )
                    )
                
                if count % save_interval == 0:
                    self._save_results()
                    logger.info(f"进度: {count}/{len(pending_indices)} ({count/len(pending_indices)*100:.1f}%)")
        
        self._save_results()
        logger.info(f"批量推理完成: {len(self._results)} 条结果")
        
        return self._results
    
    def _save_results(self) -> str:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_file = self.output_dir / f"inference_results_{timestamp}.json"
        
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(self._results, f, ensure_ascii=False, indent=2)
        
        logger.debug(f"结果已保存: {output_file}")
        return str(output_file)
    
    def get_statistics(self) -> Dict[str, Any]:
        if not self._results:
            return {}
        
        total = len(self._results)
        success = sum(1 for r in self._results if r.get('success'))
        total_latency = sum(r.get('latency_ms', 0) for r in self._results)
        
        type_stats = {}
        for r in self._results:
            type_key = r.get('type_key', 'unknown')
            if type_key not in type_stats:
                type_stats[type_key] = {'total': 0, 'success': 0}
            type_stats[type_key]['total'] += 1
            if r.get('success'):
                type_stats[type_key]['success'] += 1
        
        return {
            "total": total,
            "success": success,
            "success_rate": f"{success/total*100:.2f}%" if total > 0 else "0%",
            "avg_latency_ms": total_latency / total if total > 0 else 0,
            "type_statistics": type_stats
        }
