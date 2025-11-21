from openai import OpenAI
from config import kz_vl_model
import os
# 清理可能导致OpenAI客户端问题的代理环境变量
proxy_vars = ['http_proxy', 'https_proxy', 'HTTP_PROXY', 'HTTPS_PROXY',
              'all_proxy', 'ALL_PROXY', 'no_proxy', 'NO_PROXY']
for var in proxy_vars:
    os.environ.pop(var, None)


class VLChatManager:
    def __init__(self):
        self.clients = {}

    def get_client(self, api_base, api_key, api_version):
        key = (api_base, api_key, api_version)
        if key not in self.clients:
            self.clients[key] = OpenAI(api_key="EMPTY", base_url=kz_vl_model)
        return self.clients[key]

    def get_response(self, sys, prompt, pic_url,model_type="openchat"):
        client = self.get_client("EMPTY", "EMPTY", "EMPTY")
        response = client.chat.completions.create(
            timeout=600,
            model=model_type,
            temperature=0.0,
            max_tokens=5000,
            top_p=0.95,
            messages=[
                {"role": "system", "content": sys},
                {"role": "user", "content": [
                    {
                        "type": "text",
                        "text": prompt
                    },
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:image/png;base64,{pic_url}"
                        }
                    }
                ]}
            ]
        )
        message = response.choices[0].message
        return message.content