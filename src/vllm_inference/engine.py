"""
推理引擎基类 - 定义统一的推理接口
"""
from abc import ABC, abstractmethod
from typing import Dict, Any, Optional, List
from dataclasses import dataclass


@dataclass
class InferenceResult:
    item_id: int
    success: bool
    output: str
    error: Optional[str] = None
    latency_ms: float = 0.0
    metadata: Dict[str, Any] = None
    
    def __post_init__(self):
        if self.metadata is None:
            self.metadata = {}


class BaseInferenceEngine(ABC):
    @abstractmethod
    def load_model(self) -> None:
        pass
    
    @abstractmethod
    def unload_model(self) -> None:
        pass
    
    @abstractmethod
    def inference(self, prompt: str, image_path: str, **kwargs) -> str:
        pass
    
    @abstractmethod
    def batch_inference(
        self,
        items: List[Dict[str, Any]],
        **kwargs
    ) -> List[InferenceResult]:
        pass
    
    @property
    @abstractmethod
    def model_name(self) -> str:
        pass
    
    @property
    @abstractmethod
    def is_loaded(self) -> bool:
        pass
    
    def __enter__(self):
        if not self.is_loaded:
            self.load_model()
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        self.unload_model()
        return False
