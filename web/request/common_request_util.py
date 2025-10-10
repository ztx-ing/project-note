from flask import request

from config import app_secret, app_token, api_key
from web.request.TenantTokenUtil import getToken, getLanguage, getAppSecret


def get_headers() -> dict:
    return {'digi-middleware-auth-app': app_token, 'token': getToken(),
            'digi-middleware-auth-app-secret': app_secret,
            'digi-kai-api-key': api_key,
            'Content-Type': 'application/json'}


def get_app_headers() -> dict:
    return {'digi-middleware-auth-app': app_token, 'token': getToken(),
            'digi-middleware-auth-app-secret': getAppSecret(),
            'security-token': request.environ.get('security_token'),
            'digi-kai-api-key': api_key,
            'Content-Type': 'application/json'}


def get_security_headers() -> dict:
    return {'digi-middleware-auth-app': app_token, 'token': getToken(),
            'Content-Type': 'application/json', 'accept-language': getLanguage(),
            'digi-kai-api-key': api_key,
            'security-token': request.environ.get('security_token')}


def get_pagination(page=1, page_size=10) -> dict:
    if page is None:
        page = 1
    if page_size is None:
        page_size = 10
    return {'page': page, 'page_size': page_size}


def response(data):
    return {
        'success': True,
        'code': 200,
        'message': "",
        'data': data
    }
