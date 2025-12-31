import requests
import json
import logging
from config import kz_vl_model
from web.util.authorization_utils import AuthorizationUtils

logger = logging.getLogger(__name__)


class VLChatManager:
    def __init__(self):
        self.base_url = kz_vl_model

        # === 新增初始化 ===
        self.auth_tool = AuthorizationUtils()
        self.app_id = "kcf"  # 你的 AppID

        logger.info(f"VLChatManager初始化，API地址: {self.base_url}")
        print(f"VLChatManager初始化，使用requests直接调用API: {self.base_url}")

    def get_response(self, sys, prompt, pic_url, model_type="openchat"):
        """直接使用requests调用API，完全绕过OpenAI客户端"""

        url = f"{self.base_url}/chat/completions"
        logger.info(f"调用API: {url}, 模型: {model_type}")
        print(f"[VLChatManager] 调用模型: {model_type}")

        # 构建消息
        messages = []
        if sys:
            messages.append({"role": "system", "content": sys})

        messages.append({
            "role": "user",
            "content": [
                {"type": "text", "text": prompt},
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:image/png;base64,{pic_url}"}
                }
            ]
        })

        # 请求payload
        payload = {
            "model": model_type,
            "messages": messages,
            "temperature": 0.0,
            "max_tokens": 5000,
            "top_p": 0.95
        }

        # === 新增：生成 Token ===
        token = self.auth_tool.create_authorization(app_id=self.app_id)


        headers = {
            "Content-Type": "application/json",
            "Authorization": token  
        }

        # 发送请求
        try:
            print(f"[VLChatManager] 发送请求到: {url}")
            response = requests.post(
                url,
                headers=headers,
                json=payload,
                timeout=600
            )

            print(f"[VLChatManager] 响应状态码: {response.status_code}")

            if response.status_code == 200:
                data = response.json()
                content = data["choices"][0]["message"]["content"]
                logger.info(f"API调用成功，响应长度: {len(content)}")
                print(f"[VLChatManager] ✓ API调用成功")
                return content
            else:
                error_msg = f"API返回错误: {response.status_code} - {response.text}"
                logger.error(error_msg)
                print(f"[VLChatManager] ✗ {error_msg}")
                raise Exception(error_msg)

        except requests.exceptions.Timeout:
            error_msg = "API调用超时(600秒)"
            logger.error(error_msg)
            print(f"[VLChatManager] ✗ {error_msg}")
            raise Exception(error_msg)
        except requests.exceptions.ConnectionError as e:
            error_msg = f"无法连接到API: {e}"
            logger.error(error_msg)
            print(f"[VLChatManager] ✗ {error_msg}")
            raise Exception(error_msg)
        except KeyError as e:
            error_msg = f"API响应格式错误: {e}, 响应内容: {response.text[:500]}"
            logger.error(error_msg)
            print(f"[VLChatManager] ✗ {error_msg}")
            raise Exception(error_msg)
        except Exception as e:
            error_msg = f"API调用失败: {e}"
            logger.error(error_msg)
            print(f"[VLChatManager] ✗ {error_msg}")
            raise


print("=" * 80)
print("kz_service.py 加载完成 (使用requests直接调用)")
print("=" * 80)