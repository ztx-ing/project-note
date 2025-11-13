# 从项目根目录导入配置
from config import api_key
import requests
from flask import request, current_app
import logging

log = logging.getLogger(__name__)

#def post(url, json=None, headers=None, files=None):
def post(url, req_headers, headers=None, **kwargs):
    print("check input", url, headers)
    log.info("debug headers：%s", str(headers))
    headers0 = {'digi-middleware-auth-app': req_headers.get("digi-middleware-auth-app"),
                'token': req_headers.get("token"),
                'accept-language': req_headers.get("accept-language"),
                'kai-api-key': api_key,
                'security-token': req_headers.get("security-token")}

    log.info("debug headers0：%s", str(headers0))
    if headers:
        log.info("debug if")
        headers0.update(headers)
        log.info("debug headers if：%s", str(headers0))

    response = requests.post(url,  headers=headers0, **kwargs)
    return response


def get(url, req_headers, headers=None, stream=False):
    headers0 = {'digi-middleware-auth-app': req_headers.get("digi-middleware-auth-app"),
                'token': req_headers.get("token"),
                'accept-language': req_headers.get("accept-language"),
                'kai-api-key': api_key,
                'security-token': req_headers.get("security-token")}
    if headers:
        headers0.update(headers)

    response = requests.get(url, headers=headers0, stream=stream)

    return response