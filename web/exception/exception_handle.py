from web.exception.exception_service import APIException
from web.util.message import get_message

class TokenError(APIException):
    """
    token过期
    """
    code = 400
    error_code = 401

    def __init__(self, message=None):
        if message is None:
            message = get_message('token_expired')
        super().__init__(message=message)

class TokenEmptyError(APIException):
    """
    参数为null
    """
    code = 400
    error_code = 402

    def __init__(self, message=None):
        if message is None:
            message = get_message('token_empty')
        super().__init__(message=message)

class AuthAppEmptyError(APIException):
    """
    参数为null
    """
    code = 400
    error_code = 403

    def __init__(self, message=None):
        if message is None:
            message = get_message('auth_app_empty')
        super().__init__(message=message)