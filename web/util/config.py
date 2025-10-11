"""
配置文件
"""

import os
import logging
from dotenv import load_dotenv, find_dotenv

# 日志配置
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler()  # 输出到控制台
    ]
)

# 创建一个logger
logger = logging.getLogger(__name__)

load_dotenv(find_dotenv(), verbose=True)

# IAM配置
iam_url = os.getenv('iam_url')
iam_token_analyze = '/api/iam/v2/identity/token/analyze'
iam_app_token = os.getenv('iam_app_token')

# DMC配置
dmc_username = os.getenv('dmc_username', 'default_user')
dmc_pwdhash = os.getenv('dmc_pwdhash', 'default_hash')
dmc_url = os.getenv('dmc_url', 'https://default-dmc-url.com')
dmc_upload = "/api/dmc/v2/file/{bucket}/upload"
dmc_login = "/api/dmc/v2/user/login/pwd"
dmc_info = "/api/dmc/v2/file/{bucket}/info/{fileId}"
dmc_bucket = "KSC"
yolo_url = os.getenv('yolo_url', 'https://default-yolo-url.com')

# KZ配置
kz_file_limit_size = 10 * 1024 * 1024  # 10MB
kz_heartbeat_interval = 10  # 10 seconds
kz_vl_model = "http://localhost:8000/v1"

# API密钥
api_key = os.getenv('api_key', 'default_api_key')