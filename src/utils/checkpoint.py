"""
断点续传模块 - 支持推理进度保存和恢复
"""
import json
import hashlib
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, asdict

from .logger import get_logger

logger = get_logger(__name__)


@dataclass
class CheckpointState:
    task_id: str
    total_items: int
    completed_items: int
    failed_items: int
    processed_indices: List[int]
    results: List[Dict[str, Any]]
    start_time: str
    last_update: str
    config_hash: str
    model_name: str
    
    @property
    def progress(self) -> float:
        if self.total_items == 0:
            return 0.0
        return self.completed_items / self.total_items * 100
    
    @property
    def is_complete(self) -> bool:
        return self.completed_items >= self.total_items


class CheckpointManager:
    def __init__(self, checkpoint_dir: str, task_id: Optional[str] = None):
        self.checkpoint_dir = Path(checkpoint_dir)
        self.checkpoint_dir.mkdir(parents=True, exist_ok=True)
        self.task_id = task_id or datetime.now().strftime("%Y%m%d_%H%M%S")
        self.checkpoint_file = self.checkpoint_dir / f"checkpoint_{self.task_id}.json"
        self._state: Optional[CheckpointState] = None
    
    def _compute_config_hash(self, config: Dict) -> str:
        config_str = json.dumps(config, sort_keys=True)
        return hashlib.md5(config_str.encode()).hexdigest()[:8]
    
    def initialize(
        self,
        total_items: int,
        config: Dict,
        model_name: str
    ) -> CheckpointState:
        now = datetime.now().isoformat()
        self._state = CheckpointState(
            task_id=self.task_id,
            total_items=total_items,
            completed_items=0,
            failed_items=0,
            processed_indices=[],
            results=[],
            start_time=now,
            last_update=now,
            config_hash=self._compute_config_hash(config),
            model_name=model_name
        )
        self.save()
        logger.info(f"Initialized checkpoint: {self.task_id}, total_items={total_items}")
        return self._state
    
    def load(self) -> Optional[CheckpointState]:
        if not self.checkpoint_file.exists():
            return None
        
        try:
            with open(self.checkpoint_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            self._state = CheckpointState(**data)
            logger.info(f"Loaded checkpoint: {self.task_id}, progress={self._state.progress:.1f}%")
            return self._state
        except Exception as e:
            logger.error(f"Failed to load checkpoint: {e}")
            return None
    
    def save(self) -> None:
        if self._state is None:
            return
        
        self._state.last_update = datetime.now().isoformat()
        
        with open(self.checkpoint_file, "w", encoding="utf-8") as f:
            json.dump(asdict(self._state), f, ensure_ascii=False, indent=2)
        
        logger.debug(f"Saved checkpoint: {self._state.completed_items}/{self._state.total_items}")
    
    def update(
        self,
        index: int,
        result: Dict[str, Any],
        is_success: bool = True
    ) -> None:
        if self._state is None:
            raise RuntimeError("Checkpoint not initialized")
        
        if index not in self._state.processed_indices:
            self._state.processed_indices.append(index)
            self._state.completed_items += 1
            if not is_success:
                self._state.failed_items += 1
        
        self._state.results.append({"index": index, "result": result, "success": is_success})
        
        if self._state.completed_items % 10 == 0:
            self.save()
    
    def get_pending_indices(self, total: int) -> List[int]:
        if self._state is None:
            return list(range(total))
        return [i for i in range(total) if i not in self._state.processed_indices]
    
    def validate_config(self, config: Dict) -> bool:
        if self._state is None:
            return True
        current_hash = self._compute_config_hash(config)
        if current_hash != self._state.config_hash:
            logger.warning(f"Config hash mismatch: {current_hash} != {self._state.config_hash}")
            return False
        return True
    
    @property
    def state(self) -> Optional[CheckpointState]:
        return self._state
    
    def clear(self) -> None:
        if self.checkpoint_file.exists():
            self.checkpoint_file.unlink()
            logger.info(f"Cleared checkpoint: {self.task_id}")
        self._state = None
