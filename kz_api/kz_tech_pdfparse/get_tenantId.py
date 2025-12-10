# get_tenantId.py
from config import iam_url, iam_token_analyze, iam_app_token
import requests
import json
import logging

logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger(__name__)


def get_tenantId_zhuxuan(token):
    """
    用用户 token 调 IAM 解析 tenantId
    """
    if not token:
        logger.error("token 为空，无法解析 tenantId")
        return None


    url = iam_url + iam_token_analyze
    headers = {
        'digi-middleware-auth-app': iam_app_token,
        'digi-middleware-auth-user': token,
        'Content-Type': 'application/json'
    }


    response = requests.post(url, headers=headers)


    tenantId = json.loads(response.text).get('tenantId')

    if tenantId:
        logger.info(f"成功解析 tenantId: {tenantId}")
    else:
        logger.warning("IAM 返回无 tenantId，请检查 token 是否有效")

    return tenantId


def get_tenantId_from_request(request):

    token = request.headers.get("token")

    if not token:
        logger.error("请求头里没有 token")
        return None


    tenantId = get_tenantId_zhuxuan(token)
    return tenantId
