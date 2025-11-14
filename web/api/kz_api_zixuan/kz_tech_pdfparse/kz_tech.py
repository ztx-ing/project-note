import json
import os
import threading
import uuid
import time
from flask import Blueprint, Flask, Response, request
from web.api.kz_api_zixuan.kz_tech_pdfparse.kz_dmc_service import DmcUtil
from web.api.kz_api_zixuan.kz_tech_pdfparse.kz_tech_pdfparse import process_pdf
from util.log_setting.log_setting import setup_logging
from web.api.kz_api_zixuan.kz_tech_pdfparse.chunk_divide import chunk_divide
from config import (
    kz_folder_name as folder_name,
    kz_batch_switch as batch_switch,
    kz_file_limit_size as file_limit_size,
    kz_heartbeat_interval as heartbeat_interval,
    kz_batch_stream_size as batch_stream_size,
    kz_output_dir as output_dir
)

log = setup_logging()

dmc_util = DmcUtil()
# 包装接口
kz_tech = Blueprint("kz_tech", __name__)


def generate_uuid() -> str:
    """生成唯一标识符"""
    return uuid.uuid1().hex


@kz_tech.route("/technical/protocol", methods=["post"])
def kz_tech_pdfparse():
    # 关键优化：在请求上下文活跃时提前获取所有需要的请求数据
    raw_data = request.get_data()
    data = json.loads(raw_data)
    dmc_id = data.get("dmc_id")
    bucket = data.get("bucket")

    def generate_events():
        try:
            # 最多尝试3次获取文件大小
            max_retries = 3
            file_size = -1

            for retry in range(max_retries):
                try:
                    response_fileinfo = dmc_util.get_file_info(
                        dmc_util.get_user_token(), dmc_id, bucket
                    )
                    response_fileinfo = response_fileinfo.json()
                    if response_fileinfo.get("code") == 200:
                        file_size = response_fileinfo.get("data", {}).get("size", -1)
                        if file_size != -1:
                            break  # 成功获取到有效size，跳出循环

                except Exception as e:
                    print(f"第{retry + 1}次调用API出错: {str(e)}")

            # 判断文件大小检查结果
            if file_size == -1:
                # response_data = {
                #     "id": generate_uuid(),
                #     "event": "failed",
                #     "data": {"failed_info": "服务端繁忙，多次调用无法获取文件大小"},
                # }
                fail_data = {"failed_info": "服务端繁忙，多次调用无法获取文件大小"}
                yield f"id:{generate_uuid()}\n"
                yield f"event:failed\n"
                yield f"data: {json.dumps(fail_data, ensure_ascii=False)}\n\n"
                return
            elif file_size > file_limit_size:
                # response_data = {
                #     "id": generate_uuid(),
                #     "event": "failed",
                #     "data": {"failed_info": "文件过大无法解析"},
                # }
                fail_data = {"failed_info": "文件过大无法解析"}
                yield f"id:{generate_uuid()}\n"
                yield f"event:failed\n"
                yield f"data: {json.dumps(fail_data, ensure_ascii=False)}\n\n"
                return

            # 大小检查通过，下载文件
            file_path = download_file(dmc_id, bucket)

            # 线程通信变量
            process_complete = threading.Event()
            results = []
            error_msg = None

            # 定义子线程执行的PDF处理函数（完全脱离Flask上下文）
            def process_pdf_wrapper():
                nonlocal results, error_msg
                try:
                    # 子线程使用独立日志器，避免依赖Flask上下文
                    log.info(f"开始处理PDF文件: {file_path}")
                    # 执行PDF处理（此时操作不依赖任何Flask上下文）
                    results = process_pdf(file_path, bucket, output_dir=output_dir)
                    log.info(f"PDF文件处理完成: {file_path}")

                except Exception as e:
                    error_msg = str(e)
                    log.info(f"PDF处理失败: {str(e)}")
                finally:
                    process_complete.set()  # 标记处理完成

            # 启动子线程（设置为守护线程，避免阻塞主线程退出）
            processing_thread = threading.Thread(
                target=process_pdf_wrapper, daemon=True
            )
            processing_thread.start()

            # 发送心跳直到处理完成（每10秒一次）
            while not process_complete.is_set():
                # heartbeat_data = {
                #     "id": generate_uuid(),
                #     "event": "heartbeat",
                #     "data": {},
                # }
                heartbeat_data = {}
                yield f"id:{generate_uuid()}\n"
                yield f"event:heartbeat\n"
                yield f"data: {json.dumps(heartbeat_data, ensure_ascii=False)}\n\n"
                # 等待10秒，同时监听处理完成信号
                process_complete.wait(heartbeat_interval)

            # 检查子线程是否发生错误
            if error_msg:
                raise Exception(error_msg)

            # 等待子线程完全结束
            processing_thread.join()
            if batch_switch:
                # 分批次流式返回结果（每10个一批）
                total = len(results)

                for i in range(0, total, batch_stream_size):
                    batch = results[i: i + batch_stream_size]
                    # batch_data = {
                    #     "id": generate_uuid(),
                    #     "event": "message",
                    #     "data": {"technical_protocol_data": batch},
                    # }
                    batch_data = {"technical_protocol_data": batch}
                    yield f"id:{generate_uuid()}\n"
                    yield f"event:message\n"
                    yield f"data: {json.dumps(batch_data, ensure_ascii=False)}\n\n"

                    if i + batch_stream_size < total:
                        time.sleep(0.1)
            else:
                # res_data = {
                #     "id": generate_uuid(),
                #     "event": "message",
                #     "data": {"technical_protocol_data": results},
                # }
                res_data_ = {"technical_protocol_data": results}
                chunk_data = chunk_divide(res_data_)
                res_data = {"technical_protocol_data": chunk_data}
                yield f"id:{generate_uuid()}\n"
                yield f"event:message\n"
                yield f"data: {json.dumps(res_data, ensure_ascii=False)}\n\n"
            # # 发送最终完成事件
            # complete_data = {
            #     "id": generate_uuid(),
            #     "event": "SUCCESS",
            #     "data": "所有解析结果已发送完成",
            # }
            # yield f"data: {json.dumps(complete_data, ensure_ascii=False)}\n\n"

        except Exception as e:
            # 捕获整个流程中的异常并返回
            error_data = {"failed_info": str(e)}

            yield f"id:{generate_uuid()}\n"
            yield f"event:failed\n"
            yield f"data: {json.dumps(error_data, ensure_ascii=False)}\n\n"

    # 返回SSE响应，设置正确的MIME类型和头部
    return Response(
        generate_events(),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",  # 禁止缓存，确保实时性
            "Connection": "keep-alive",  # 保持长连接
        },
    )


def download_file(dmcId, bucket):
    """下载pdf至本地
    Returns:
        str: 本地路径.
    """
    file_name = dmcId + "." + "pdf"
    user_token = dmc_util.get_user_token()
    response = dmc_util.get_file_stream(user_token, dmcId, bucket)

    if not os.path.exists(folder_name):
        os.makedirs(folder_name)
    file_path = os.path.join(folder_name, file_name)
    with open(file_path, "wb") as f:
        f.write(response.content)
    return file_path


app = Flask(__name__)
app.register_blueprint(kz_tech, url_prefix="/kz_tech")

if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0")
