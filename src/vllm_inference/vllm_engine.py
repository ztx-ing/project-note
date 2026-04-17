"""
vLLM推理引擎实现
"""
import os
import time
import base64
from io import BytesIO
from pathlib import Path
from typing import Dict, Any, Optional, List

from PIL import Image

from .engine import BaseInferenceEngine, InferenceResult
from ..utils.logger import get_logger
from ..utils.config import ModelConfig, InferenceConfig, GPUConfig

logger = get_logger(__name__)


class VLLMEngine(BaseInferenceEngine):
    def __init__(
        self,
        model_config: ModelConfig,
        inference_config: InferenceConfig,
        gpu_config: GPUConfig,
        use_lora: bool = False
    ):
        self.model_config = model_config
        self.inference_config = inference_config
        self.gpu_config = gpu_config
        self.use_lora = use_lora
        
        self._llm = None
        self._lora_request = None
        self._is_loaded = False
        
        os.environ["CUDA_VISIBLE_DEVICES"] = ",".join(map(str, gpu_config.ids))
    
    @property
    def model_name(self) -> str:
        return self.model_config.name
    
    @property
    def is_loaded(self) -> bool:
        return self._is_loaded
    
    def load_model(self) -> None:
        if self._is_loaded:
            logger.warning("模型已加载，跳过")
            return
        
        logger.info(f"正在加载模型: {self.model_config.name}")
        logger.info(f"模型路径: {self.model_config.path}")
        logger.info(f"是否启用LoRA: {self.use_lora}")
        
        from vllm import LLM, SamplingParams
        from vllm.lora.request import LoRARequest
        
        self._llm = LLM(
            model=self.model_config.path,
            trust_remote_code=self.model_config.trust_remote_code,
            tensor_parallel_size=self.gpu_config.tensor_parallel_size,
            gpu_memory_utilization=self.model_config.gpu_memory_utilization,
            max_model_len=self.model_config.max_model_len,
            enable_lora=self.use_lora,
            max_loras=1 if self.use_lora else 0,
            max_lora_rank=32 if self.use_lora else 0,
        )
        
        if self.use_lora and self.model_config.lora_path:
            logger.info(f"加载LoRA适配器: {self.model_config.lora_path}")
            self._lora_request = LoRARequest(
                f"lora_{self.model_config.name}",
                1,
                self.model_config.lora_path,
            )
        
        self._is_loaded = True
        logger.info("模型加载完成!")
    
    def unload_model(self) -> None:
        if self._llm is not None:
            del self._llm
            self._llm = None
            self._lora_request = None
            self._is_loaded = False
            
            import gc
            import torch
            gc.collect()
            torch.cuda.empty_cache()
            logger.info("模型已卸载")
    
    def _image_to_base64(self, image_path: str) -> Optional[str]:
        try:
            with Image.open(image_path) as img:
                if img.mode != 'RGB':
                    img = img.convert('RGB')
                buffered = BytesIO()
                img.save(buffered, format="JPEG")
                return base64.b64encode(buffered.getvalue()).decode('utf-8')
        except Exception as e:
            logger.error(f"图片加载失败 {image_path}: {e}")
            return None
    
    def inference(self, prompt: str, image_path: str, **kwargs) -> str:
        if not self._is_loaded:
            raise RuntimeError("模型未加载，请先调用load_model()")
        
        if not Path(image_path).exists():
            return f"图片文件不存在: {image_path}"
        
        b64_image = self._image_to_base64(image_path)
        if not b64_image:
            return "图片编码失败"
        
        full_prompt = prompt + "\n\n请直接输出JSON格式的结果，不要输出任何推理过程。"
        
        from vllm import SamplingParams
        
        temperature = kwargs.get('temperature', self.inference_config.temperature)
        top_p = kwargs.get('top_p', self.inference_config.top_p)
        max_tokens = kwargs.get('max_tokens', self.inference_config.max_tokens)
        
        sampling_params = SamplingParams(
            temperature=temperature,
            top_p=top_p,
            max_tokens=max_tokens,
        )
        
        try:
            messages = [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": full_prompt},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/jpeg;base64,{b64_image}"}
                        }
                    ]
                }
            ]
            
            outputs = self._llm.chat(
                messages,
                sampling_params=sampling_params,
                lora_request=self._lora_request,
                chat_template_kwargs={"enable_thinking": self.inference_config.enable_thinking},
            )
            
            if outputs and len(outputs) > 0:
                return outputs[0].outputs[0].text
            return "模型无输出"
        except Exception as e:
            logger.error(f"推理错误: {e}")
            return f"推理错误: {str(e)}"
    
    def batch_inference(
        self,
        items: List[Dict[str, Any]],
        **kwargs
    ) -> List[InferenceResult]:
        results = []
        total = len(items)
        
        for idx, item in enumerate(items):
            item_id = item.get('item_id', idx)
            prompt = item.get('prompt', '')
            image_path = item.get('image_path', '')
            
            start_time = time.time()
            output = self.inference(prompt, image_path, **kwargs)
            latency_ms = (time.time() - start_time) * 1000
            
            success = not output.startswith(("图片", "推理错误", "模型无输出"))
            
            results.append(InferenceResult(
                item_id=item_id,
                success=success,
                output=output,
                error=None if success else output,
                latency_ms=latency_ms,
                metadata=item
            ))
            
            if (idx + 1) % 10 == 0:
                logger.info(f"推理进度: {idx + 1}/{total}")
        
        return results
