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

        try:
            response = requests.post(url, data=json.dumps(params), headers=headers)
            response.raise_for_status()  # 如果状态码不是200，会抛出异常

            response_data = response.json()
            user_token = response_data.get("userToken")

            if not user_token:
                raise ValueError("响应中没有找到userToken字段")

            return user_token
        except requests.exceptions.RequestException as e:
            print(f"请求DMC登录API失败: {e}")
            return None
        except KeyError as e:
            print(f"解析DMC登录响应失败，缺少字段: {e}")
            return None
        except Exception as e:
            print(f"获取用户token时发生未知错误: {e}")
            return None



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
            file_info = {"tenantId": tenantId,
                         "expireDate": (datetime.now() + timedelta(days=7)).strftime("%Y-%m-%d 00:00:00")}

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
            logger.info(f"准备上传文件到: {url}")

            response = requests.post(url, headers=headers, files=files)
            logger.info(f"响应状态码: {response.status_code}")
            logger.info(f"响应内容: {response.text}")

            # 检查响应状态码
            if response.status_code != 200:
                result = {
                    "success": False,
                    "message": "上传文件错误",
                    "data": f"API返回状态码: {response.status_code}, 响应: {response.text}"
                }
                return result

            # 解析响应
            response_data = json.loads(response.text)

            # 检查 data 字段是否存在且不为 None
            if 'data' not in response_data or response_data['data'] is None:
                result = {
                    "success": False,
                    "message": "上传文件错误",
                    "data": f"API响应中缺少data字段或data为null, 完整响应: {response.text}"
                }
                return result

            # 检查 id 字段
            if 'id' not in response_data['data'] or response_data['data']['id'] is None:
                result = {
                    "success": False,
                    "message": "上传文件错误",
                    "data": f"API响应中缺少id字段或id为null, data内容: {response_data['data']}"
                }
                return result

            dmc_id = response_data['data']['id']
            logger.info(f"成功获取文件ID: {dmc_id}")
            return dmc_id

        except json.JSONDecodeError as e:
            result = {
                "success": False,
                "message": "上传文件错误",
                "data": f"响应不是有效的JSON格式: {str(e)}, 响应内容: {response.text if 'response' in locals() else '无响应'}"
            }
            return result
        except Exception as e:
            result = {
                "success": False,
                "message": "上传文件错误",
                "data": str(e)
            }
            return result
        finally:
            # 确保文件被关闭
            if isinstance(file_path, (str, bytes, os.PathLike)) and 'file_tuple' in locals():
                file_tuple[1].close()
