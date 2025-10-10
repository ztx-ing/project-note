from flask import Blueprint, current_app, abort
from loguru import logger
from web.request.common_request_util import response

# 定义一个蓝图对象，蓝图对象可以理解为是一个url的路由前缀，可以理解为一个容器，用来装不同url地址的路由处理函数
r_test = Blueprint('test', __name__)


@r_test.route('/v1/test', methods=["GET"])
def test():
    try:
        logger.info("doc_recognition test start")
        return response("test success")
    except Exception as e:
        logger.error("doc_recognition test error:{}", e)
        abort(500, e.args[0])
