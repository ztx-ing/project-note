from openai import OpenAI
from config import kz_vl_model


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