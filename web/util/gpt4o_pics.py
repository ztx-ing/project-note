import requests
from urllib.parse import urlparse

def is_url(string):
    result = urlparse(string)
    # 判断 URL 是否包含 scheme（协议）和 netloc（网络位置）
    return bool(result.scheme) and bool(result.netloc)