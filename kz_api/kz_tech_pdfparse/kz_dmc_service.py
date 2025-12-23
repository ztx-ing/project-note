#kz_dmc_service.py
# ! -*- coding: utf-8 -*-
import json
import requests
from config import dmc_login, dmc_url, dmc_info, dmc_upload, dmc_download, dmc_username, dmc_pwdhash
import os
from datetime import datetime, timedelta
import threading
import logging

logger = logging.getLogger(__name__)

class DmcUtil:
    _instance = None
    _lock = threading.Lock()
    
    def __new__(cls):
        """单例模式，确保全局只有一个实例"""
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialized = False
        return cls._instance
    
    def __init__(self):
        if self._initialized:
            return
        self.user = dmc_username
        self.pwd = dmc_pwdhash
        self._token = None
        self._token_time = None
        self._token_lock = threading.Lock()
        self._initialized = True

    @property
    def token(self):
        """获取 token，如果过期则自动刷新"""
        with self._token_lock:
            if self._need_refresh_token():
                self._refresh_token()
            return self._token
    
    def _need_refresh_token(self):
        """判断是否需要刷新 token"""
        if self._token is None or self._token_time is None:
            return True
        # Token 有效期24小时，提前2小时刷新
        expire_threshold = timedelta(hours=22)
        return datetime.now() - self._token_time > expire_threshold
    
    def _refresh_token(self):
        try:
            url = dmc_url + dmc_login
            params = {"pwdhash": self.pwd, "username": self.user}
            headers = {"Content-Type": "application/json"}
            response = requests.post(url, data=json.dumps(params), headers=headers, timeout=10)
            
            if response.status_code == 200:
                self._token = json.loads(response.text).get("userToken")
                self._token_time = datetime.now()
                logger.info(f"DMC Token 刷新成功，时间: {self._token_time}")
            else:
                logger.error(f"DMC Token 刷新失败，状态码: {response.status_code}")
        except Exception as e:
            logger.error(f"DMC Token 刷新异常: {e}")
    
    def force_refresh_token(self):
        """强制刷新 token"""
        with self._token_lock:
            self._token = None
            self._token_time = None
            self._refresh_token()
        return self._token

    def get_user_token(self):
        """获取用户 token"""
        return self.token

    def get_file_info(self, user_token, dmc_id, dmc_bucket):
        url = dmc_url + dmc_info
        url = url.format(bucket=dmc_bucket, fileId=dmc_id)
        headers = {
            "Content-Type": "application/json",
            "digi-middleware-auth-user": user_token,
        }
        response = requests.get(url, headers=headers)
        return response

    def get_file_stream(self, user_token, dmc_id, dmc_bucket):
        url = dmc_url + dmc_download
        url = url.format(bucket=dmc_bucket, fileId=dmc_id)
        headers = {'Content-Type': 'application/octet-stream', 'digi-middleware-auth-user': user_token}
        response = requests.get(url, headers=headers)
        return response

    def upload_file(self, dmc_bucket, file_name, file_path, tenantId=""):
        url = dmc_url + dmc_upload
        url = url.format(bucket=dmc_bucket)
        try:
            file_info = {"tenantId": tenantId, "expireDate": (datetime.now() + timedelta(days=7)).strftime("%Y-%m-%d 00:00:00")}
            if isinstance(file_path, (str, bytes, os.PathLike)):
                file_tuple = (file_name, open(file_path, 'rb'))
            else:
                file_tuple = (file_name, file_path, 'image/png')
            files = {
                'file': file_tuple,
                'fileInfo': (None, json.dumps(file_info), 'application/json')
            }
            headers = {'digi-middleware-auth-user': self.token}  # 使用 property 自动获取有效 token
            response = requests.post(url, headers=headers, files=files)
            
            # 处理 token 过期的情况
            if response.status_code == 401:
                logger.warning("DMC Token 已过期，尝试刷新...")
                self.force_refresh_token()
                headers = {'digi-middleware-auth-user': self.token}
                response = requests.post(url, headers=headers, files=files)
            
            dmc_id = json.loads(response.text).get('data').get("id")
            return dmc_id
        except Exception as e:
            logger.error(f"上传文件失败: {e}")
            return None
