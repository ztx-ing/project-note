from flask import request

from config import app_token, app_secret


def getToken():
    token = request.headers.get('Authorization')
    if token is None:
        token = request.headers.get('token')
    return token


def getLanguage():
    language = request.headers.get('Accept-Language')
    if language is None:
        language = 'en_US'
    return language


def getAuthApp():
    auth_app = request.headers.get('digi-middleware-auth-app')
    if auth_app is None:
        auth_app = app_token
    return auth_app


def getAppSecret():
    secret = request.headers.get('digi-middleware-auth-app-secret')
    if secret is None:
        secret = app_secret
    return secret


def getRealAuthApp():
    return request.headers.get('digi-middleware-auth-app')
