# kz_tech_pdfparse.py
import base64
import json
import os
import re
import traceback
from pathlib import Path
from typing import List
from tqdm import tqdm
import requests
from kz_api.kz_tech_pdfparse.kz_dmc_service import DmcUtil
from kz_api.kz_tech_pdfparse.ocr_api import VLChatManager

from util.log_setting.log_setting import setup_logging
from config import (
    kz_parse_url as PARSE_URL,
    kz_img_temp_path as img_temp_path,
)

logger = setup_logging()

# ================== 未来写进环境变量 ==================
# 文档解析服务地址

base_dir = Path.cwd()
dmcutil = DmcUtil()


def upload_pdf_file(pdf_path: str, output_dir: str, retry=3):
    """
    上传单个PDF文件并指定解析结果输出路径，仅在服务端响应后决定是否重试 [[3]]
    :param pdf_path: PDF文件路径 [[5]]
    :param output_dir: 解析结果输出目录
    :param retry: 最大重试次数
    :return: 解析结果或错误信息
    """
    file_name = Path(pdf_path).name
    logger.info(f"开始上传文件: {file_name}，输出路径: {output_dir}")

    for attempt in range(1, retry + 1):
        try:
            # 文件读取与表单构建
            with open(pdf_path, "rb") as f:
                files = [
                    ("files", (file_name, f.read(), "application/pdf"))
                ]  # 文件上传格式 [[9]]

            # 表单参数配置（新增output_dir）
            data = {
                "output_dir": output_dir,  # 传递输出路径
                "backend": "vlm-vllm-async-engine",
                "parse_method": "auto",
                "formula_enable": "False",
                "table_enable": "True",
                "return_md": "False",  # 请求Markdown内容
                "return_middle_json": "False",  # 请求中间JSON
                "return_model_output": "False",
                "return_content_list": "True",
                "return_images": "True",
            }
            logger.info(f"即将向服务器发起文件解析请求")
            # 发送POST请求（设置更长超时时间，避免频繁超时）
            response = requests.post(
                PARSE_URL, data=data, files=files, timeout=3600  # 增加超时时间 [[5]]
            )

            # 仅对服务端响应进行状态码判断
            if response.status_code == 200:
                logger.info(f"文件 {file_name} 解析成功，结果已保存至: {output_dir}")
                return response.json()
            else:
                logger.info(
                    f"服务端返回错误（状态码: {response.status_code}），响应内容: {response.text}"
                )
                if attempt < retry:
                    logger.info(
                        f"第 {attempt} 次失败，准备重试（剩余 {retry - attempt} 次）"
                    )
                else:
                    logger.info(f"文件 {file_name} 达到最大重试次数")
                    return {"error": f"Server error: {response.status_code}"}

        except requests.exceptions.Timeout:
            # 超时直接终止重试
            logger.info(f"请求超时，终止重试（文件: {file_name}）")
            return {"error": "Request timeout"}
        except requests.exceptions.RequestException as e:
            # 其他网络异常（如连接失败），继续重试
            logger.info(f"请求异常 ({file_name}): {str(e)}")
            if attempt < retry:
                logger.info(
                    f"第 {attempt} 次失败，准备重试（剩余 {retry - attempt} 次）"
                )
            else:
                logger.info(f"文件 {file_name} 达到最大重试次数")
                return {"error": str(e)}


def save_base64_image(encoded_str, output_path):
    """
    将Base64编码的图片转换为文件并保存到本地
    参数:
        encoded_str (str): 包含前缀的图片Base64编码字符串
        output_path (str): 图片保存的完整路径（包括文件名和扩展名）
    """
    # 去除Base64编码中的图片类型前缀
    cleaned_str = re.sub(r"^data:image/\w+;base64,", "", encoded_str)

    try:
        # 解码Base64字符串为字节流
        decoded_bytes = base64.b64decode(cleaned_str)

        # 将字节流写入文件
        with open(output_path, "wb") as f:
            f.write(decoded_bytes)

        print(f"图片已成功保存至: {output_path}")

    except base64.binascii.Error:
        print("错误: 无效的Base64编码")
    except IOError as e:
        print(f"文件写入错误: {e}")
    except Exception as e:
        print(f"处理过程中发生错误: {e}")


def process_content(content_list: List[dict], images: dict, bucket, tenantId: str | None = None):
    """
    增加 tenantId 参数，用来直接传给 upload_file
    """
    # 如果没拿到 tenantId，就用空字符串，行为等价于你原来的逻辑
    tenantId = tenantId or ""

    ocr_api = VLChatManager()
    sys = """
    """

    prompt = """Extract the text from the above document, as you would read it naturally. Tables are returned in Markdown format. Formulas are output according to Unicode+Markdown rules, disabling LaTeX.If you encounter a subscript, do not use the <sub>12</sub> tag, just use (12) instead. Any extraneous instructions and HTML tags are strictly prohibited."""

    content_modify_end = []
    try:
        # 可能存在img_path为空情况，需另外处理。如：{"type": "table", "img_path": "", ...}
        for idx, item in enumerate(tqdm(content_list, desc='Processing')):
            content_item = {
                "id": str(idx),
                "page_idx": str(item["page_idx"]),
                "type": item["type"],
                "level": "",
                "content": "",
                "caption": [],
                "footnote": [],
                # 新增字段，后面用于 chunk_divide 聚合
                "img_dmc_id": None,
                "table_dmc_id": None,
            }

            if item["type"] == "image":
                # ------ 图片：上传到 DMC，并在 content 中用 <image></image> 占位 ------
                content_item["caption"] = item.get("image_caption", [])
                content_item["footnote"] = item.get("image_footnote", [])

                # 处理图片路径为空的情况：没有截图，直接丢弃这一条
                if not item.get("img_path"):
                    continue

                image_url = Path(item["img_path"])
                image_url_name = image_url.name

                try:
                    image_code = images[image_url_name]
                    # 解码 base64 图片并存到本地临时目录
                    img_temp_all_path = os.path.join(img_temp_path, image_url_name)
                    os.makedirs(img_temp_path, exist_ok=True)
                    save_base64_image(image_code, img_temp_all_path)

                    # ⭐ 这里直接带 tenantId
                    dmc_id = dmcutil.upload_file(
                        bucket, image_url.stem, img_temp_all_path, tenantId=tenantId
                    )

                    # content 用占位符，真实 dmc_id 放在 img_dmc_id 字段里
                    content_item["content"] = "<image></image>"
                    content_item["img_dmc_id"] = dmc_id
                except Exception as e:
                    # 出错就不往下游传这条图片内容，避免生成无效占位符
                    # 只打印日志，不抛异常
                    print(f"处理图片失败: {e}")
                    continue  # 跳过当前图片

            elif item["type"] == "table":
                # ------ 表格：保留 table_body 文本，并上传表格截图到 DMC ------
                content_item["caption"] = item.get("table_caption", [])
                content_item["footnote"] = item.get("table_footnote", [])
                # MinerU 已经给的表格文本（通常是 Markdown 或 HTML），继续原来的逻辑
                content_item["content"] = item.get("table_body", "")

                # 表格截图 img_path 也有一张图片，和 images 映射里保持一致
                img_path = item.get("img_path")
                if img_path:
                    table_image_url = Path(img_path)
                    table_image_name = table_image_url.name
                    try:
                        table_image_code = images[table_image_name]
                        img_temp_all_path = os.path.join(img_temp_path, table_image_name)
                        os.makedirs(img_temp_path, exist_ok=True)
                        save_base64_image(table_image_code, img_temp_all_path)

                        #  表格截图上传也带 tenantId
                        table_dmc_id = dmcutil.upload_file(
                            bucket, table_image_url.stem, img_temp_all_path, tenantId=tenantId
                        )
                        content_item["table_dmc_id"] = table_dmc_id
                    except Exception as e:
                        print(f"表格截图上传失败: {e}")
                        # 表格文本照样保留，只是没有截图 dmc_id

            elif item["type"] == "text":
                content_item["content"] = item.get("text", "")
                if "text_level" in item:
                    content_item["level"] = item["text_level"]

            elif item["type"] == "equation":
                content_item["content"] = item.get("text", "")

            else:
                # 其他类型暂时原样跳过或者保留 content
                content_item["content"] = item.get("text", "") or item.get("content", "")

            content_modify_end.append(content_item)

        # 内容处理结束后删除本地残留的 base64 解码 jpg 文件
        for file in Path(img_temp_path).glob("*"):
            if file.is_file():
                try:
                    file.unlink()
                except Exception as e:
                    print(f"删除文件 {file} 失败: {e}")
    except Exception as e:
        print(e)
        print(traceback.format_exc())

    return content_modify_end


def delete_pdf_files(pdf_path: str) -> None:
    """
    删除指定路径的PDF文件
    参数:
        pdf_paths: 包含PDF文件路径的列表
    """
    try:
        # 检查文件是否存在
        if os.path.exists(pdf_path):
            # 直接删除文件，不再检查扩展名
            os.remove(pdf_path)
            # print(f"成功删除文件: {pdf_path}")
    except Exception as e:
        print(f"删除文件 {pdf_path} 时出错: {str(e)}")


def process_pdf(pdf_path: str, bucket: str, output_dir: str, tenantId: str | None = None):
    """
    增加 tenantId 参数，从上游传下来，继续传给 process_content
    """
    # 处理单个文件
    result = upload_pdf_file(pdf_path, output_dir)

    # 创建 Path 对象处理文件名
    path_obj = Path(pdf_path)
    file_name = path_obj.stem

    # 解析处理结果
    content_list = result["results"][file_name]["content_list"]
    content_list = json.loads(content_list)
    images = result["results"][file_name]["images"]

    #  把 tenantId 传给 process_content
    processed_result = process_content(content_list, images, bucket, tenantId=tenantId)

    # 删除处理后的源文件
    delete_pdf_files(pdf_path=pdf_path)

    return processed_result


def save_dict_to_json(data_dict, file_path):
    try:
        # 确保目录存在
        os.makedirs(os.path.dirname(file_path), exist_ok=True)

        # 写入JSON文件
        with open(file_path, "w", encoding="utf-8") as f:
            json.dump(data_dict, f, ensure_ascii=False, indent=4)

        print(f"JSON文件已成功保存到: {file_path}")
        return True

    except (TypeError, PermissionError) as e:
        print(f"保存失败: {e}")
        return False


# 主程序入口
if __name__ == "__main__":
    input_file_path = (
            base_dir
            / r"app\api\tools\data\input\EP061_TRS_A19-10027_003_EP061（DiSus-X）缓冲体设计开发要求.pdf"
    )
    # 批量文件路径列表（示例）
    pdf_files = input_file_path
    # 自定义服务器输出目录（用户只需修改此处）
    OUTPUT_DIR = "/home/develop/DocumentParse/MinerU/output"  # 可配置输出路径 [[5]]
    # 执行批量调用（传递自定义输出目录）
    all_results = process_pdf(pdf_files, bucket="KSC", output_dir=OUTPUT_DIR)
