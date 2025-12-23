# get_tenantId.py
from config import iam_url, iam_token_analyze, iam_app_token
import requests
import json
import logging

logging.basicConfig(
    level=logging.INFO,  # 设置为 INFO 级别
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def get_tenantId_zhuxuan(token):
    """
    用户 token 调 IAM 解析 tenantId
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

    try:
        response = requests.post(url, headers=headers, timeout=10)
        
        # 检查响应状态码
        if response.status_code == 401:
            logger.error(f"Token 已过期或无效，状态码: {response.status_code}")
            return None
        elif response.status_code != 200:
            logger.error(f"IAM 请求失败，状态码: {response.status_code}, 响应: {response.text}")
            return None
            
        response_data = response.json()
        tenantId = response_data.get('tenantId')

        if tenantId:
            logger.info(f"成功解析 tenantId: {tenantId}")
        else:
            logger.warning(f"IAM 返回无 tenantId，完整响应: {response_data}")

        return tenantId
        
    except requests.exceptions.Timeout:
        logger.error("IAM 请求超时")
        return None
    except requests.exceptions.RequestException as e:
        logger.error(f"IAM 请求异常: {e}")
        return None
    except json.JSONDecodeError as e:
        logger.error(f"IAM 响应解析失败: {e}, 响应内容: {response.text}")
        return None


def get_tenantId_from_request(request):

    token = request.headers.get("token")

    if not token:
        logger.error("请求头里没有 token")
        return None


    tenantId = get_tenantId_zhuxuan(token)
    return tenantId
