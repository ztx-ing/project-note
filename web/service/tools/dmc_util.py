import json
import requests
from config import dmc_url, dmc_upload, dmc_login, dmc_bucket

from app.service.headers import requestsUtil
from flask import request


class DmcUtil:
    def __init__(self, user, pwd):
        self.user = user
        self.pwd = pwd
        self.token = self.get_user_token()

    def get_user_token(self):
        url = dmc_url + dmc_login
        params = {
            "pwdhash": self.pwd,
            "username": self.user}
        headers = {'Content-Type': 'application/json'}
        response = requestsUtil.post(url, request.headers, data=json.dumps(params), headers=headers)
        # response = requestsUtil.post(url, json=params, headers=headers)
        user_token = json.loads(response.text)['userToken']
        return user_token

    def get_file_stream(self, url):
        headers = {'Content-Type': 'application/octet-stream', 'digi-middleware-auth-user': self.token}
        # response = requests.get(url, headers=headers)
        response = requestsUtil.get(url, request.headers, headers=headers)
        return response

    def upload_file(self, file_name, file_path):
        url = dmc_url + dmc_upload
        url = url.format(bucket=dmc_bucket)
        headers = {
            'digi-middleware-auth-user': self.token,
        }
        files = {
            'file': (file_name, open(file_path, 'rb'), 'text/plain')
        }
        # response = requests.post(url, headers=headers, files=files)
        response = requestsUtil.post(url, request.headers, headers=headers, files=files)
        dmc_id = json.loads(response.text).get('data').get("id")
        url_final = url.replace('upload', 'download/') + dmc_id
        return url_final


if __name__ == '__main__':
    from config import dmc_username, dmc_pwdhash

    dmcutil = DmcUtil(dmc_username, dmc_pwdhash)

