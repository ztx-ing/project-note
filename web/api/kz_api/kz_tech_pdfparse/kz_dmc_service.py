# ! -*- coding: utf-8 -*-
import json
import requests
from config import dmc_login, dmc_url, dmc_info, dmc_upload, dmc_download, dmc_username, dmc_pwdhash
import os
from datetime import datetime, timedelta

class DmcUtil:
    def __init__(self):
        self.user = dmc_username
        self.pwd = dmc_pwdhash
        self.token = self.get_user_token()

    def get_user_token(self):
        url = dmc_url + dmc_login
        params = {"pwdhash": self.pwd, "username": self.user}
        headers = {"Content-Type": "application/json"}
        # response = requests.post(url, data=json.dumps(params), headers=headers)
        # user_token = json.loads(response.text)["userToken"]
        # return user_token
        pass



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

    def upload_file(self, dmc_bucket, file_name, file_path,tenantId=""):
        url = dmc_url + dmc_upload
        url = url.format(bucket=dmc_bucket)
        try:
            file_info = {"tenantId":tenantId,"expireDate": (datetime.now() + timedelta(days=7)).strftime("%Y-%m-%d 00:00:00")}
            if isinstance(file_path, (str, bytes, os.PathLike)):
                # 老用法：磁盘文件
                file_tuple = (file_name, open(file_path, 'rb'))
            else:
                # 新用法：BytesIO 等文件句柄
                file_tuple = (file_name, file_path, 'image/png')
            files = {
                'file': file_tuple,
                'fileInfo': (None, json.dumps(file_info), 'application/json')
            }
            headers = {'digi-middleware-auth-user': self.token}
            from web.util.log_setting import setup_logging
            logger = setup_logging()

            response = requests.post(url, headers=headers, files=files)

            logger.info(f"url:{url},response:{response}")
            dmc_id = json.loads(response.text).get('data').get("id")
            return dmc_id
        except Exception as e:
            print(e)
            result = {
                "success": False,
                "message": "上传文件错误",
                "data": str(e)
            }
            return result
            # return None
