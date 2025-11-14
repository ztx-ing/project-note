import logging
import sys
import threading

import flask
from flask import request, Flask, make_response, jsonify
from flask_cors import CORS

from web.api.test.r_test import r_test
from web.api.kz_tools_api import kz
from web.request.TenantTokenUtil import getToken, getRealAuthApp
from web.request.iam_verify_service import VerifyIam
from web.util.message import get_message
# kz接口
from web.api.kz_api_zixuan.kz_tech_pdfparse.kz_tech import kz_tech

app = Flask(__name__)
app.logger.setLevel(logging.INFO)
CORS(app)
app.register_blueprint(r_test, url_prefix='/api')
app.register_blueprint(kz_tech, url_prefix='/isv/v1/recognition')
app.register_blueprint(kz, url_prefix='/isv/v1/recognition')

@app.before_request
def before():
    """
    针对app实例定义全局拦截器
    """
    if request.path in ['/health', "/", "/favicon.ico", "/api/v1/test"]:
        pass
    else:
        if request.method == "OPTIONS":
            pass
        else:
            a = VerifyIam()
            token = getToken()
            resp = make_response(get_message('token_error'))
            if not a.analyse_token(token=token, auth_app=getRealAuthApp()):
                resp.status = "500"
                return resp
            else:
                pass


@app.errorhandler(500)
def internal_error(error):
    exc_type, exc_value, exc_traceback = sys.exc_info()
    error_dict = {
        'success': False,
        'code': exc_type.code,
        'message': error.description,
        'data': None
    }
    return jsonify(error_dict), 500


# 测试socketio用
# @app.route('/test')
# def hello_world():  # put application's code here
#     print(get_message('token_error'))
#     return render_template('index.html')


@app.route('/health', methods=['get'])
def health_check():
    # 获取通过url请求传参的数据
    return flask.jsonify(
        {"result": "success"})


@app.route('/', methods=['get'])
def info():
    # 获取通过url请求传参的数据
    return flask.jsonify(
        {"info": "server started"})


if __name__ == '__main__':
    consumer_thread = threading.Thread(daemon=True)
    consumer_thread.start()
    app.run(host='0.0.0.0', port=8087)
