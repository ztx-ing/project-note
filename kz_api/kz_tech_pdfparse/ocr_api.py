import base64
import re
from openai import OpenAI
from config import kz_tech_model
from app.util.log_setting.log_setting import setup_logging
def encode_image(image_path):
    with open(image_path, "rb") as image_file:
        return base64.b64encode(image_file.read()).decode("utf-8")


class VLChatManager:
    def __init__(self):
        self.clients = {}

    def get_client(self, api_base, api_key, api_version):
        # 使用参数组合作为键来检索或创建客户端实例
        key = (api_base, api_key, api_version)
        if key not in self.clients:
            self.clients[key] = OpenAI(
                api_key="EMPTY", base_url=kz_tech_model
            )
        return self.clients[key]

    def get_response(self, sys, prompt, pic_url):
        client = self.get_client("EMPTY", "EMPTY", "EMPTY")
        log = setup_logging()
        log.info("kz_vlmodel进来了")
        # chat_completion
        response = client.chat.completions.create(
            timeout=600,
            model="openchat",
            temperature=0,
            # frequency_penalty=0.1,
            max_tokens=2000,
            top_p=0.95,
            messages=[
                {"role": "system", "content": sys},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {"url": pic_url},
                        },
                    ],
                },
            ],
        )
        message = response.choices[0].message
        try:
            repl_dict = {"<sub>": "(", "</sub>": ")"}
            pattern = r"<sub>|</sub>"
            result = re.sub(pattern, lambda m: repl_dict[m.group(0)],message.content )
        except Exception as e:
            result = message.content
        log.info("kz_vlmodel结束")
        return result


if __name__ == "__main__":
    sys = """
    """
    # You are a table OCR recognition master.No extra explanations and any HTML tags are strictly prohibited.
    prompt = """Extract the text from the above document, as you would read it naturally. Tables are returned in Markdown format. Formulas are output according to Unicode+Markdown rules, disabling LaTeX. Any extraneous instructions and HTML tags are strictly prohibited."""
    ocr_api = VLChatManager()
    img_path = r"D:\my_projects\kai_wis_ai_backend\app\api\tools\kz_tech_pdfparse\14.png"
    img_code = encode_image(image_path=img_path)
    response = ocr_api.get_response(
        sys=sys, prompt=prompt, pic_url=f"data:image/png;base64,{img_code}"
    )
    print(response)
