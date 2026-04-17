"""
配置管理模块 - 支持YAML配置、环境变量覆盖、配置验证
"""
import os
from pathlib import Path
from typing import Any, Dict, Optional, Union
from dataclasses import dataclass, field
import yaml
from dotenv import load_dotenv

from .logger import get_logger

logger = get_logger(__name__)


@dataclass
class GPUConfig:
    ids: list[int] = field(default_factory=lambda: [0])
    tensor_parallel_size: int = 1
    memory_utilization: float = 0.9


@dataclass
class ModelConfig:
    name: str = ""
    path: str = ""
    lora_path: Optional[str] = None
    max_model_len: int = 8192
    gpu_memory_utilization: float = 0.9
    trust_remote_code: bool = True


@dataclass
class InferenceConfig:
    temperature: float = 0.2
    top_p: float = 0.9
    max_tokens: int = 2048
    enable_thinking: bool = False


@dataclass
class DatasetConfig:
    input_xlsx: str = ""
    output_dir: str = ""
    image_dir: str = ""
    prompt_dir: str = ""
    sample_rate: int = 1
    target_types: list[str] = field(default_factory=list)


@dataclass
class EvalConfig:
    output_excel: str = ""
    metrics: list[str] = field(default_factory=lambda: ["field_match", "json_parse"])
    generate_report: bool = True


class ConfigManager:
    def __init__(self, config_dir: Optional[str] = None):
        self.config_dir = Path(config_dir) if config_dir else Path(__file__).parent.parent.parent / "config"
        self._raw_config: Dict[str, Any] = {}
        self._models: Dict[str, ModelConfig] = {}
        
        load_dotenv()
    
    def load(self, config_name: str = "default") -> Dict[str, Any]:
        config_path = self.config_dir / f"{config_name}.yaml"
        
        if not config_path.exists():
            config_path = self.config_dir / f"{config_name}.yml"
        
        if not config_path.exists():
            raise FileNotFoundError(f"Config file not found: {config_path}")
        
        with open(config_path, "r", encoding="utf-8") as f:
            self._raw_config = yaml.safe_load(f) or {}
        
        self._resolve_env_vars(self._raw_config)
        self._parse_models()
        
        logger.info(f"Loaded config from: {config_path}")
        return self._raw_config
    
    def _resolve_env_vars(self, config: Dict) -> None:
        for key, value in config.items():
            if isinstance(value, str) and value.startswith("${") and value.endswith("}"):
                env_var = value[2:-1]
                config[key] = os.getenv(env_var, value)
            elif isinstance(value, dict):
                self._resolve_env_vars(value)
            elif isinstance(value, list):
                for i, item in enumerate(value):
                    if isinstance(item, dict):
                        self._resolve_env_vars(item)
    
    def _parse_models(self) -> None:
        models_config = self._raw_config.get("models", {})
        for name, model_dict in models_config.items():
            self._models[name] = ModelConfig(
                name=name,
                **{k: v for k, v in model_dict.items() if k in ModelConfig.__dataclass_fields__}
            )
    
    @property
    def gpu(self) -> GPUConfig:
        gpu_dict = self._raw_config.get("gpu", {})
        return GPUConfig(**{k: v for k, v in gpu_dict.items() if k in GPUConfig.__dataclass_fields__})
    
    @property
    def inference(self) -> InferenceConfig:
        inf_dict = self._raw_config.get("inference", {})
        return InferenceConfig(**{k: v for k, v in inf_dict.items() if k in InferenceConfig.__dataclass_fields__})
    
    @property
    def dataset(self) -> DatasetConfig:
        ds_dict = self._raw_config.get("dataset", {})
        return DatasetConfig(**{k: v for k, v in ds_dict.items() if k in DatasetConfig.__dataclass_fields__})
    
    @property
    def eval(self) -> EvalConfig:
        eval_dict = self._raw_config.get("eval", {})
        return EvalConfig(**{k: v for k, v in eval_dict.items() if k in EvalConfig.__dataclass_fields__})
    
    def get_model(self, name: str) -> Optional[ModelConfig]:
        return self._models.get(name)
    
    def list_models(self) -> list[str]:
        return list(self._models.keys())
    
    @property
    def current_model(self) -> str:
        return self._raw_config.get("current_model", "")
    
    @property
    def use_lora(self) -> bool:
        return self._raw_config.get("use_lora", False)
    
    def get(self, key: str, default: Any = None) -> Any:
        keys = key.split(".")
        value = self._raw_config
        for k in keys:
            if isinstance(value, dict):
                value = value.get(k)
            else:
                return default
            if value is None:
                return default
        return value


def load_config(config_name: str = "default", config_dir: Optional[str] = None) -> ConfigManager:
    manager = ConfigManager(config_dir)
    manager.load(config_name)
    return manager
