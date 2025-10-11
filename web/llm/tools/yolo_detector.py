"""
YOLODetector implementation for doc_recognition project
"""

import numpy as np
import os
from PIL import Image

class YOLODetector:
    def __init__(self, model_path, class_names, conf_threshold=0.5, input_size=1024, use_onnx=False):
        self.use_onnx = use_onnx
        if use_onnx:
            self.model = self._load_onnx_model(model_path)
        else:
            self.model = self._load_model(model_path)
        self.class_names = class_names
        self.conf_threshold = conf_threshold
        self.input_size = input_size

    def _load_model(self, model_path):
        if not os.path.exists(model_path):
            raise FileNotFoundError(f"模型文件不存在: {model_path}")
        from ultralytics import YOLO
        return YOLO(model_path)

    def _load_onnx_model(self, model_path):
        if not os.path.exists(model_path):
            raise FileNotFoundError(f"模型文件不存在: {model_path}")
        import onnxruntime as ort
        # 配置ONNX Runtime会话以优化性能
        providers = ['CPUExecutionProvider']  # 默认使用CPU
        # 如果有GPU支持，可以启用CUDA
        # providers = ['CUDAExecutionProvider', 'CPUExecutionProvider']
        return ort.InferenceSession(model_path, providers=providers)

    def detect(self, image):
        if self.use_onnx:
            return self._detect_onnx(image)
        else:
            # 原有PyTorch检测方式
            results = self.model.predict(
                source=np.array(image),
                conf=self.conf_threshold,
                imgsz=self.input_size,
                verbose=False
            )
            return results[0].boxes

    def _detect_onnx(self, image):
        # 注意：这个实现需要根据实际的ONNX模型输入输出格式进行调整
        # 当前实现仅作示例
        
        # 预处理图像
        # 调整图像大小
        image_resized = image.resize((self.input_size, self.input_size))
        # 转换为numpy数组并归一化
        image_array = np.array(image_resized).astype(np.float32) / 255.0
        # 转换为CHW格式
        image_array = np.transpose(image_array, (2, 0, 1))
        # 添加批次维度
        image_array = np.expand_dims(image_array, axis=0)
        
        # 运行推理
        input_name = self.model.get_inputs()[0].name
        outputs = self.model.run(None, {input_name: image_array})
        
        # 后处理输出（这里需要根据具体模型输出格式调整）
        # 这是一个简化的示例，实际实现需要根据模型输出格式进行调整
        # 返回None表示需要在detect_all_components中特殊处理
        return outputs