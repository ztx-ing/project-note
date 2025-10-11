import logging
import sys
import os

import flask
from flask import request, Flask, make_response, jsonify
from flask_cors import CORS

from web.api.test.r_test import r_test
from web.api.kz_tools_api import kz
from web.request.TenantTokenUtil import getToken, getRealAuthApp
from web.request.iam_verify_service import VerifyIam
from web.util.message import get_message
from web.exception.exception_service import APIException

os.environ['NLS_LANG'] = 'SIMPLIFIED CHINESE_CHINA.UTF8'

def create_app():
    app = Flask(__name__)
    app.logger.setLevel(logging.INFO)
    CORS(app, supports_credentials=True)
    
    @app.before_request
    def before():
        """
        针对app实例定义全局拦截器
        """
        # 添加对/isv/v1/recognition/drawing路径的豁免
        if request.path in ['/health', "/", "/favicon.ico", "/api/v1/test", '/isv/v1/recognition/drawing']:
            pass
        else:
            if request.method == "OPTIONS":
                pass
            else:
                token = request.headers.get('Authorization')
                security_token = request.headers.get('security-token')
                if token is None:
                    token = request.headers.get('token')

                a = VerifyIam()
                resp = make_response(get_message('token_error'))
                # print("header:", request.headers)
                if security_token is None or "" == security_token:
                    try:
                        if not a.analyse_token(token=token, auth_app=getRealAuthApp()):
                            resp.status = "500"
                            return resp
                        else:
                            pass
                    except Exception as e:
                        resp.status = "500"
                        return resp
                else:
                    try:
                        if not a.analyse_security_token(security_token=security_token, token=token):
                            resp.status = "500"
                            return resp
                        else:
                            pass
                    except Exception as e:
                        resp.status = "500"
                        return resp
    
    app.register_blueprint(r_test, url_prefix='/api')
    app.register_blueprint(kz, url_prefix='/isv/v1/recognition')
    
    @app.errorhandler(500)
    def internal_error(error):
        error_dict = {
            'success': False,
            'code': 500,
            'message': str(error),
            'data': None
        }
        return jsonify(error_dict), 500
        
    @app.errorhandler(APIException)
    def api_exception(error):
        error_dict = {
            'success': False,
            'code': error.code,
            'message': error.message,
            'data': None,
            'error_code': error.error_code
        }
        return jsonify(error_dict), error.code

    @app.route('/health', methods=['get'])
    def health_check():
        # 获取通过url请求传参的数据
        return flask.jsonify(
            {"result": "success"})

    return app

if __name__ == '__main__':
    app = create_app()
    app.run(host='0.0.0.0', port=8087)