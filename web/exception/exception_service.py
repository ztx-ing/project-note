from flask import request, json
from werkzeug.exceptions import HTTPException


class APIException(HTTPException):
    """
    自定义异常处理
    """
    code = 500  # http status code
    error_code = 10999  # 项目内部使用的接口状态码
    message = 'Server Internal Error'

    def __init__(self, code=None, message=None, error_code=None):
        if code is not None:
            self.code = code
        if message is not None:
            self.message = message
        if error_code is not None:
            self.error_code = error_code

        super(APIException, self).__init__(message, None)

    def get_body(self, environ=None, scope=None):
        body = dict(
            code=self.error_code,
            message=self.message,
            data=None,
            request=request.method + ' ' + self.get_url_without_param())
        return json.dumps(body)

    # def get_headers(self, environ=None):
    #     return [('Content-Type', 'application/json')]

    @staticmethod
    def get_url_without_param():
        full_url = str(request.full_path)
        return full_url.split('?')[0]
