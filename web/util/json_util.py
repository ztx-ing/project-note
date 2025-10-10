import json
import re


# 判断是否是json内容
def is_json_content(text):
    # 首先检查是否为字符串
    if isinstance(text, str):
        try:
            json.loads(text)
            return True
        except json.JSONDecodeError:
            return False
    else:
        return False


# 按照模式提取文本
def extract(pattern, text):
    match = re.search(pattern, text)
    return match.group(1) if match else ''


if __name__ == '__main__':
    json_str = '{"message": "Hello,\nWorld!", "details": "This is a\nmulti-line\ndescription."}'
    parsed_json = json.loads(json_str)
