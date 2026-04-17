"""
评估器基类 - 定义统一的评估接口
"""
from abc import ABC, abstractmethod
from typing import Dict, Any, List, Optional
from dataclasses import dataclass


@dataclass
class EvalResult:
    item_id: int
    type_key: str
    gt_data: Dict[str, Any]
    pred_data: Dict[str, Any]
    metrics: Dict[str, Any]
    field_results: Dict[str, Dict[str, Any]]
    success: bool
    error: Optional[str] = None


class BaseEvaluator(ABC):
    @abstractmethod
    def evaluate(self, gt: str, pred: str, type_key: str) -> EvalResult:
        pass
    
    @abstractmethod
    def batch_evaluate(
        self,
        items: List[Dict[str, Any]]
    ) -> List[EvalResult]:
        pass
    
    @abstractmethod
    def get_metrics(self) -> Dict[str, Any]:
        pass
    
    @abstractmethod
    def reset(self) -> None:
        pass
