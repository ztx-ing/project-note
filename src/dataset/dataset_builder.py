"""
数据集构建器 - 构建推理数据集
"""
import json
from pathlib import Path
from typing import Dict, List, Optional, Iterator
from dataclasses import dataclass, asdict

from .xlsx_extractor import XLSXExtractor, SheetData
from .prompt_manager import PromptManager
from ..utils.logger import get_logger

logger = get_logger(__name__)


@dataclass
class InferenceItem:
    item_id: int
    image_path: str
    image_filename: str
    prompt: str
    gt_json_str: str
    type_key: str
    sheet_name: str
    drawing_name: str
    row_idx: int
    
    def to_dict(self) -> Dict:
        return asdict(self)
    
    def to_jsonl(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False)
    
    def to_vllm_format(self) -> Dict:
        return {
            "conversations": [
                {
                    "role": "user",
                    "content": [
                        {"type": "image", "image": self.image_filename},
                        {"type": "text", "text": self.prompt}
                    ]
                },
                {
                    "role": "assistant",
                    "content": [
                        {"type": "text", "text": self.gt_json_str}
                    ]
                }
            ],
            "metadata": {
                "sheet_name": self.sheet_name,
                "type_key": self.type_key,
                "drawing_name": self.drawing_name,
                "row_idx": self.row_idx
            }
        }


class DatasetBuilder:
    def __init__(
        self,
        xlsx_path: str,
        output_dir: str,
        prompt_dir: str,
        image_dir: Optional[str] = None,
        sample_rate: int = 1,
        target_types: Optional[List[str]] = None
    ):
        self.xlsx_path = xlsx_path
        self.output_dir = Path(output_dir)
        self.image_dir = image_dir
        self.sample_rate = sample_rate
        self.target_types = target_types
        
        self.extractor = XLSXExtractor(
            xlsx_path=xlsx_path,
            output_dir=output_dir,
            image_dir=image_dir,
            sample_rate=sample_rate
        )
        self.prompt_manager = PromptManager(prompt_dir)
        
        self._items: List[InferenceItem] = []
    
    def build(self) -> List[InferenceItem]:
        logger.info("开始构建数据集...")
        
        sheet_data_list = self.extractor.extract()
        
        missing_prompts = self.prompt_manager.validate(list(set(d.type_key for d in sheet_data_list)))
        if missing_prompts:
            logger.warning(f"缺少prompt模板: {missing_prompts}")
        
        self._items = []
        for idx, sheet_data in enumerate(sheet_data_list):
            if self.target_types and sheet_data.type_key not in self.target_types:
                continue
            
            prompt = self.prompt_manager.get_content(sheet_data.type_key)
            if not prompt:
                logger.warning(f"未找到prompt: {sheet_data.type_key}, 跳过")
                continue
            
            item = InferenceItem(
                item_id=idx,
                image_path=sheet_data.image_path,
                image_filename=sheet_data.image_filename,
                prompt=prompt,
                gt_json_str=sheet_data.gt_json_str,
                type_key=sheet_data.type_key,
                sheet_name=sheet_data.sheet_name,
                drawing_name=sheet_data.drawing_name,
                row_idx=sheet_data.row_idx
            )
            self._items.append(item)
        
        logger.info(f"数据集构建完成: {len(self._items)} 条")
        return self._items
    
    def save_jsonl(self, output_path: Optional[str] = None) -> str:
        if not self._items:
            raise ValueError("数据集为空，请先调用build()")
        
        if output_path is None:
            output_path = str(self.output_dir / "dataset.jsonl")
        
        with open(output_path, 'w', encoding='utf-8') as f:
            for item in self._items:
                f.write(item.to_jsonl() + '\n')
        
        logger.info(f"数据集已保存: {output_path}")
        return output_path
    
    def save_vllm_format(self, output_path: Optional[str] = None) -> str:
        if not self._items:
            raise ValueError("数据集为空，请先调用build()")
        
        if output_path is None:
            output_path = str(self.output_dir / "dataset_vllm.jsonl")
        
        with open(output_path, 'w', encoding='utf-8') as f:
            for item in self._items:
                f.write(json.dumps(item.to_vllm_format(), ensure_ascii=False) + '\n')
        
        logger.info(f"vLLM格式数据集已保存: {output_path}")
        return output_path
    
    def __len__(self) -> int:
        return len(self._items)
    
    def __iter__(self) -> Iterator[InferenceItem]:
        return iter(self._items)
    
    def __getitem__(self, index: int) -> InferenceItem:
        return self._items[index]
    
    def filter_by_type(self, type_key: str) -> List[InferenceItem]:
        return [item for item in self._items if item.type_key == type_key]
    
    def get_type_statistics(self) -> Dict[str, int]:
        stats = {}
        for item in self._items:
            stats[item.type_key] = stats.get(item.type_key, 0) + 1
        return stats
