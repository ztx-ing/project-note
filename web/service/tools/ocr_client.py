# web/service/tools/ocr_client.py
import requests
import base64
import io
import logging
from PIL import Image
from typing import List, Tuple, Optional
from web.util.authorization_utils import AuthorizationUtils

logger = logging.getLogger(__name__)


class OCRClient:
    """OCR服务客户端"""

    def __init__(self, service_url: str = "http://localhost:5001", timeout: int = 120, max_retries: int = 3):
        """
        初始化OCR客户端

        Args:
            service_url: OCR服务地址
            timeout: 请求超时时间（秒）
            max_retries: 最大重试次数
        """
        self.service_url = service_url.rstrip('/')
        self.timeout = timeout
        self.max_retries = max_retries

        # === 新增初始化 ===
        self.auth_tool = AuthorizationUtils()
        self.app_id = "kcf"  

        logger.info(f"OCR客户端初始化，服务地址: {self.service_url}")

    def ocr_image(
            self,
            pil_img: Image.Image,
            max_long_side: int = 2200,
            apply_filter: bool = True,
            preserve_case: bool = True
    ) -> List[Tuple[str, float]]:
        """
        对单张图像进行OCR识别

        Args:
            pil_img: PIL图像对象
            max_long_side: 图像最大边长限制
            apply_filter: 是否应用过滤规则
            preserve_case: 是否保留大小写（用于编号识别）

        Returns:
            [(text, confidence), ...]
        """
        for retry in range(self.max_retries):
            try:
                buffered = io.BytesIO()
                pil_img.save(buffered, format="PNG")
                img_base64 = base64.b64encode(buffered.getvalue()).decode('utf-8')

                # === 新增：生成 Token ===
                token = self.auth_tool.create_authorization(app_id=self.app_id)
                headers = {"Authorization": token}

                response = requests.post(
                    f"{self.service_url}/ocr",
                    json={
                        'image': img_base64,
                        'max_long_side': max_long_side,
                        'apply_filter': apply_filter,
                        'preserve_case': preserve_case  # 这里会将 True/False 发送给 Server
                    },
                    headers=headers,  # === 修改：添加 headers ===
                    timeout=self.timeout
                )

                if response.status_code == 200:
                    result = response.json()
                    if result.get('success'):
                        lines = [(item['text'], item['confidence'])
                                 for item in result['data']]
                        logger.debug(f"OCR成功: 识别到{len(lines)}行文本")
                        return lines
                    else:
                        logger.error(f"OCR失败: {result.get('error')}")
                else:
                    logger.error(f"OCR服务响应错误: {response.status_code}")

            except requests.exceptions.Timeout:
                logger.warning(f"OCR请求超时，重试 {retry + 1}/{self.max_retries}")
                if retry < self.max_retries - 1:
                    import time
                    time.sleep(1)

            except Exception as e:
                logger.error(f"OCR请求异常: {e}")
                if retry < self.max_retries - 1:
                    import time
                    time.sleep(1)
                else:
                    raise

        logger.error("OCR识别失败，已达最大重试次数")
        return []

    # ========== 新增方法：返回坐标 ==========
    def ocr_image_with_bbox(
            self,
            pil_img: Image.Image,
            max_long_side: int = 2200,
            apply_filter: bool = True,
            preserve_case: bool = True
    ) -> List[Tuple[str, float, Optional[List[int]]]]:
        """
        对单张图像进行OCR识别（返回坐标）

        Args:
            pil_img: PIL图像对象
            max_long_side: 图像最大边长限制
            apply_filter: 是否应用过滤规则
            preserve_case: 是否保留大小写

        Returns:
            [(text, confidence, [x1, y1, x2, y2]), ...]
            如果无坐标则bbox为None
        """
        for retry in range(self.max_retries):
            try:
                buffered = io.BytesIO()
                pil_img.save(buffered, format="PNG")
                img_base64 = base64.b64encode(buffered.getvalue()).decode('utf-8')

                # === 新增：生成 Token ===
                token = self.auth_tool.create_authorization(app_id=self.app_id)
                headers = {"Authorization": token}

                response = requests.post(
                    f"{self.service_url}/ocr",
                    json={
                        'image': img_base64,
                        'max_long_side': max_long_side,
                        'apply_filter': apply_filter,
                        'preserve_case': preserve_case,
                        'return_bbox': True
                    },
                    headers=headers,  # === 修改：添加 headers ===
                    timeout=self.timeout
                )

                if response.status_code == 200:
                    result = response.json()
                    if result.get('success'):
                        lines = []
                        for item in result['data']:
                            text = item['text']
                            conf = item['confidence']
                            bbox = item.get('bbox_polygon', item.get('bbox'))  # 兼容字段名
                            lines.append((text, conf, bbox))

                        logger.debug(f"OCR成功: 识别到{len(lines)}行文本（含坐标）")
                        return lines
                    else:
                        logger.error(f"OCR失败: {result.get('error')}")
                else:
                    logger.error(f"OCR服务响应错误: {response.status_code}")

            except requests.exceptions.Timeout:
                logger.warning(f"OCR请求超时，重试 {retry + 1}/{self.max_retries}")
                if retry < self.max_retries - 1:
                    import time
                    time.sleep(1)

            except Exception as e:
                logger.error(f"OCR请求异常: {e}")
                if retry < self.max_retries - 1:
                    import time
                    time.sleep(1)
                else:
                    raise

        logger.error("OCR识别失败（含坐标），已达最大重试次数")
        return []