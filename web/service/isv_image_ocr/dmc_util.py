"""
DMC工具类
"""

import json
import requests
import logging
from config import dmc_url, dmc_upload, dmc_login, dmc_bucket, dmc_info
from web.service.headers import requestsUtil
from flask import request

logger = logging.getLogger(__name__)

class DmcUtil:
    def __init__(self, user, pwd):
        """
        初始化DMC工具
        
        Args:
            user: 用户名
            pwd: 密码哈希
        """
        self.user = user
        self.pwd = pwd
        self.token = self.get_user_token()

    def get_user_token(self):
        """
        获取用户令牌
        
        Returns:
            用户令牌
        """
        url = dmc_url + dmc_login
        params = {
            "pwdhash": self.pwd,
            "username": self.user
        }
        headers = {'Content-Type': 'application/json'}
        
        logger.info(f"准备获取用户令牌，URL: {url}")
        logger.info(f"请求参数: {params}")
        
        response = requestsUtil.post(url, request.headers, data=json.dumps(params), headers=headers)
        user_token = json.loads(response.text)['userToken']
        return user_token

    def get_file_info(self, user_token, dmc_id, dmc_bucket):
        """
        获取文件信息
        
        Args:
            user_token: 用户令牌
            dmc_id: 文件ID
            dmc_bucket: 存储桶
            
        Returns:
            文件信息响应
        """
        url = dmc_url + dmc_info
        url = url.format(bucket=dmc_bucket, fileId=dmc_id)
        headers = {
            "Content-Type": "application/json",
            "digi-middleware-auth-user": user_token,
        }
        
        logger.info(f"准备获取文件信息，URL: {url}")
        logger.info(f"请求头: {headers}")
        
        response = requestsUtil.get(url, request.headers, headers=headers)
        return response

    def get_file_stream(self, url):
        """
        获取文件流
        
        Args:
            url: 文件URL
            
        Returns:
            文件流响应
        """
        headers = {'Content-Type': 'application/octet-stream', 'digi-middleware-auth-user': self.token}
        response = requestsUtil.get(url, request.headers, headers=headers)
        return response

    def upload_file(self, file_name, file_path):
        """
        上传文件到DMC
        
        Args:
            file_name: 文件名
            file_path: 本地文件路径
            
        Returns:
            上传结果
        """
        url = dmc_url + dmc_upload
        url = url.format(bucket=dmc_bucket)
        headers = {
            'digi-middleware-auth-user': self.token,
        }
        files = {
            'file': (file_name, open(file_path, 'rb'), 'text/plain')
        }
        
        response = requestsUtil.post(url, request.headers, headers=headers, files=files)
        dmc_id = json.loads(response.text).get('data').get("id")
        url_final = url.replace('upload', 'download/') + dmc_id
        return url_final
