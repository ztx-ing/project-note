import requests
from flask import current_app, request

from config import iam_url, iam_token_analyze, app_token
from web.exception.exception_handle import TokenError, TokenEmptyError, AuthAppEmptyError
from web.util.security_token.dw_security_util import generate_security_token


class VerifyIam(object):
    def __init__(self):
        """
        es-查询
        :param param
        """
        super(VerifyIam, self).__init__()

    def analyse_token(self, token, auth_app):
        if iam_url is None or "" == iam_url:
            return True
        if token is None or "" == token:
            raise TokenEmptyError()
        if auth_app is None or "" == auth_app:
            raise AuthAppEmptyError()

        url = iam_url + iam_token_analyze
        headers = {'digi-middleware-auth-app': app_token, 'digi-middleware-auth-user': token,
                   'Content-Type': 'application/json'}
        response = requests.post(url, headers=headers)
        print(response.text)
        current_app.logger.info("response是%s", response.text)
        if response is not None and 200 == response.status_code:
            responseJson = response.json()
            security_token = generate_security_token(tenant_name=responseJson['tenantName'],
                                                     tenant_id=responseJson['tenantId'],
                                                     tenant_sid=str(responseJson['tenantSid']),
                                                     user_id=responseJson['id'],
                                                     user_name=responseJson['name'], user_sid=str(responseJson['sid']),
                                                     app_token=app_token, user_token=token)
            current_app.logger.info("security_token是%s", security_token)
            request.environ['security_token'] = security_token
            return True
        elif 401 == response.status_code:
            raise TokenError()
        else:
            return False
