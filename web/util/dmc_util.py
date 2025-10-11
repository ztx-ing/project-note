"""
DMC工具实现
"""

import json
import requests
from web.util.config import dmc_url, dmc_upload, dmc_login, dmc_bucket, dmc_info

class DmcUtil:
    def __init__(self, user=None, pwd=None):
        """
        初始化DMC工具
        
        Args:
            user: 用户名
            pwd: 密码哈希
        """
        # 如果没有提供用户信息，则使用默认配置
        if user is None or pwd is None:
            from web.util.config import dmc_username, dmc_pwdhash
            user = dmc_username
            pwd = dmc_pwdhash
            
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
        response = requests.post(url, data=json.dumps(params), headers=headers)
        user_token = json.loads(response.text)['userToken']
        return user_token
        
    def get_file_info(self, user_token, file_id, bucket):
        """
        获取文件信息
        
        Args:
            user_token: 用户令牌
            file_id: 文件ID
            bucket: 存储桶
            
        Returns:
            文件信息响应
        """
        url = dmc_url + dmc_info
        url = url.format(bucket=bucket, fileId=file_id)
        headers = {
            "Content-Type": "application/json",
            "digi-middleware-auth-user": user_token,
        }
        response = requests.get(url, headers=headers)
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
        # 使用requestsUtil而不是直接使用requests
        from web.service.headers import requestsUtil
        from flask import request
        response = requestsUtil.get(url, request.headers, headers=headers)
        return response

    def upload_file(self, bucket, file_name, file_buffer):
        """
        上传文件
        
        Args:
            bucket: 存储桶
            file_name: 文件名
            file_buffer: 文件缓冲区
            
        Returns:
            上传结果URL
        """
        from web.util.config import dmc_url, dmc_upload
        url = dmc_url + dmc_upload
        url = url.format(bucket=bucket)
        headers = {
            'digi-middleware-auth-user': self.token,
        }
        
        # 重置缓冲区位置
        file_buffer.seek(0)
        
        files = {
            'file': (file_name, file_buffer, 'text/plain')
        }
        # 使用requestsUtil而不是直接使用requests
        from web.service.headers import requestsUtil
        from flask import request
        response = requestsUtil.post(url, request.headers, headers=headers, files=files)
        # 解析响应以获取DMC ID并构建最终URL
        dmc_id = json.loads(response.text).get('data').get("id")
        url_final = url.replace('upload', 'download/') + dmc_id
        return url_final
