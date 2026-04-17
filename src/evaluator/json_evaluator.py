"""
JSON评估器 - 评估JSON输出的字段匹配情况
"""
import re
import json
from typing import Dict, Any, List, Optional, Set
from collections import defaultdict

from .base import BaseEvaluator, EvalResult
from ..utils.logger import get_logger

logger = get_logger(__name__)


class JSONEvaluator(BaseEvaluator):
    def __init__(self):
        self._results: List[EvalResult] = []
        self._type_field_sets: Dict[str, Set[str]] = defaultdict(set)
    
    def clean_json_output(self, text: str) -> str:
        if not text:
            return ""
        
        match = re.search(r'(\{.*\}|\[.*\])', text.strip(), re.DOTALL)
        if match:
            text = match.group(1)
        
        return re.sub(r'^```json\s*|```\s*|\s*```$', '', text.strip())
    
    def parse_json(self, text: str) -> Optional[Dict]:
        if not text:
            return None
        
        text = self.clean_json_output(text)
        
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass
        
        try:
            import json5
            return json5.loads(text)
        except:
            pass
        
        try:
            fixed = re.sub(r',\s*([}\]])', r'\1', text)
            return json.loads(fixed)
        except:
            pass
        
        return None
    
    def normalize_value(self, v) -> str:
        if v is None:
            return ""
        s = str(v).strip()
        if s.lower() in ["", "null", "none", "n/a", "nan", "undefined"]:
            return ""
        return s
    
    def flatten_data(self, data: Any, type_key: str, prefix: str = "") -> Dict[str, str]:
        flat = {}
        
        if type_key == "产品-控制点":
            if isinstance(data, dict):
                points = data.get("静态曲线", [])
                for i, p in enumerate(points):
                    if isinstance(p, dict):
                        for k, v in p.items():
                            flat[f"静态曲线_点{i+1}_{k}"] = self.normalize_value(v)
        elif isinstance(data, list):
            for i, item in enumerate(data):
                if isinstance(item, dict):
                    for k, v in item.items():
                        flat[k] = self.normalize_value(v)
        elif isinstance(data, dict):
            for k, v in data.items():
                flat[k] = self.normalize_value(v)
        
        return flat
    
    def extract_inner_data(self, json_data: Dict, type_key: str) -> Dict:
        if not json_data:
            return {}
        
        if type_key in json_data:
            return json_data[type_key]
        
        return json_data
    
    def evaluate(self, gt: str, pred: str, type_key: str) -> EvalResult:
        gt_json = self.parse_json(gt)
        pred_json = self.parse_json(pred) if pred else None
        
        gt_inner = self.extract_inner_data(gt_json, type_key) if gt_json else {}
        pred_inner = self.extract_inner_data(pred_json, type_key) if pred_json else {}
        
        gt_flat = self.flatten_data(gt_inner, type_key)
        pred_flat = self.flatten_data(pred_inner, type_key)
        
        all_fields = set(gt_flat.keys()) | set(pred_flat.keys())
        self._type_field_sets[type_key].update(all_fields)
        
        field_results = {}
        matched = 0
        total = len(all_fields)
        
        for field in all_fields:
            gt_val = gt_flat.get(field, "")
            pred_val = pred_flat.get(field, "")
            
            is_match = gt_val == pred_val
            if is_match:
                matched += 1
            
            field_results[field] = {
                "gt": gt_val,
                "pred": pred_val,
                "match": is_match
            }
        
        match_rate = matched / total * 100 if total > 0 else 0
        
        success = pred_json is not None
        
        result = EvalResult(
            item_id=0,
            type_key=type_key,
            gt_data=gt_json or {},
            pred_data=pred_json or {},
            metrics={
                "match_rate": f"{match_rate:.1f}%",
                "matched_fields": matched,
                "total_fields": total,
                "json_parse_success": pred_json is not None
            },
            field_results=field_results,
            success=success,
            error=None if success else "JSON解析失败"
        )
        
        self._results.append(result)
        return result
    
    def batch_evaluate(
        self,
        items: List[Dict[str, Any]]
    ) -> List[EvalResult]:
        results = []
        
        for idx, item in enumerate(items):
            gt = item.get('gt_json_str', '')
            pred = item.get('model_output', '')
            type_key = item.get('type_key', 'unknown')
            
            result = self.evaluate(gt, pred, type_key)
            result.item_id = item.get('item_id', idx)
            results.append(result)
        
        logger.info(f"批量评估完成: {len(results)} 条")
        return results
    
    def get_metrics(self) -> Dict[str, Any]:
        if not self._results:
            return {}
        
        total = len(self._results)
        success = sum(1 for r in self._results if r.success)
        json_success = sum(1 for r in self._results if r.metrics.get('json_parse_success'))
        
        total_matched = sum(r.metrics.get('matched_fields', 0) for r in self._results)
        total_fields = sum(r.metrics.get('total_fields', 0) for r in self._results)
        
        type_stats = defaultdict(lambda: {'total': 0, 'success': 0, 'matched': 0, 'fields': 0})
        for r in self._results:
            type_stats[r.type_key]['total'] += 1
            if r.success:
                type_stats[r.type_key]['success'] += 1
            type_stats[r.type_key]['matched'] += r.metrics.get('matched_fields', 0)
            type_stats[r.type_key]['fields'] += r.metrics.get('total_fields', 0)
        
        field_stats = defaultdict(lambda: {'total': 0, 'matched': 0})
        for r in self._results:
            for field, info in r.field_results.items():
                full_field = f"{r.type_key}.{field}"
                field_stats[full_field]['total'] += 1
                if info['match']:
                    field_stats[full_field]['matched'] += 1
        
        return {
            "total_items": total,
            "inference_success": success,
            "inference_success_rate": f"{success/total*100:.2f}%" if total > 0 else "0%",
            "json_parse_success": json_success,
            "json_parse_success_rate": f"{json_success/total*100:.2f}%" if total > 0 else "0%",
            "field_match_rate": f"{total_matched/total_fields*100:.2f}%" if total_fields > 0 else "0%",
            "total_matched_fields": total_matched,
            "total_fields": total_fields,
            "type_statistics": dict(type_stats),
            "field_statistics": dict(field_stats)
        }
    
    def reset(self) -> None:
        self._results.clear()
        self._type_field_sets.clear()
    
    def get_expected_fields(self, type_key: str) -> List[str]:
        return sorted(list(self._type_field_sets.get(type_key, set())))
