"""
Prompt管理器 - 加载和管理不同类型的prompt模板
"""
from pathlib import Path
from typing import Dict, Optional, List
from dataclasses import dataclass

from ..utils.logger import get_logger

logger = get_logger(__name__)


@dataclass
class PromptTemplate:
    type_key: str
    content: str
    file_path: str
    
    def format(self, **kwargs) -> str:
        return self.content.format(**kwargs)


class PromptManager:
    DEFAULT_PROMPT_FILES = {
        "产品-横剖图": "产品-横剖图.md",
        "产品-竖剖图": "产品-竖剖图.md",
        "产品-控制点": "产品-控制点.md",
        "产品-工装图": "产品-工装图.md",
        "产品-刻字信息": "产品-刻字信息.md",
    }
    
    def __init__(self, prompt_dir: str, prompt_files: Optional[Dict[str, str]] = None):
        self.prompt_dir = Path(prompt_dir)
        self.prompt_files = prompt_files or self.DEFAULT_PROMPT_FILES
        self._prompts: Dict[str, PromptTemplate] = {}
        self._load_all()
    
    def _load_all(self) -> None:
        if not self.prompt_dir.exists():
            logger.warning(f"Prompt目录不存在: {self.prompt_dir}")
            return
        
        for type_key, filename in self.prompt_files.items():
            filepath = self.prompt_dir / filename
            if filepath.exists():
                with open(filepath, 'r', encoding='utf-8') as f:
                    content = f.read()
                self._prompts[type_key] = PromptTemplate(
                    type_key=type_key,
                    content=content,
                    file_path=str(filepath)
                )
                logger.debug(f"加载prompt: {type_key} <- {filename}")
            else:
                logger.warning(f"Prompt文件不存在: {filepath}")
    
    def get(self, type_key: str) -> Optional[PromptTemplate]:
        return self._prompts.get(type_key)
    
    def get_content(self, type_key: str) -> str:
        prompt = self.get(type_key)
        return prompt.content if prompt else ""
    
    def list_types(self) -> List[str]:
        return list(self._prompts.keys())
    
    def reload(self) -> None:
        self._prompts.clear()
        self._load_all()
        logger.info("Prompts已重新加载")
    
    def add_prompt(self, type_key: str, content: str, file_path: Optional[str] = None) -> None:
        self._prompts[type_key] = PromptTemplate(
            type_key=type_key,
            content=content,
            file_path=file_path or ""
        )
        logger.info(f"添加prompt: {type_key}")
    
    def validate(self, required_types: List[str]) -> List[str]:
        missing = []
        for type_key in required_types:
            if type_key not in self._prompts:
                missing.append(type_key)
        return missing
