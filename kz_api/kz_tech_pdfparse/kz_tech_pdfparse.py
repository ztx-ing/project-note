# kz_tech_pdfparse.py
import base64
import json
import os
import re
import traceback
import html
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
    mineru_key,mineru_server_url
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
                # "backend": "vlm-vllm-async-engine",
                "backend": "vlm-http-client",
                "server_url": mineru_server_url,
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
            header = {}
            if mineru_key and mineru_key.strip():
                header["Authorization"] = f"Bearer {mineru_key}"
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


def is_likely_header_footer(item: dict, all_items: List[dict], page_height: int = 1000) -> bool:
    """
    基于物理位置和类型判断是否为页眉页脚

    :param item: 当前待判断的内容块
    :param all_items: 所有内容块列表（用于推算页面高度）
    :param page_height: 页面高度（默认1000，会自动从bbox推算）
    :return: True表示疑似页眉页脚
    """
    bbox = item.get("bbox", [])
    if len(bbox) != 4:
        return False

    x1, y1, x2, y2 = bbox
    page_idx = item.get("page_idx", 0)
    item_type = item.get("type", "")


    page_max_y = 0
    for other_item in all_items:
        if other_item.get("page_idx") == page_idx:
            other_bbox = other_item.get("bbox", [])
            if len(other_bbox) == 4:
                page_max_y = max(page_max_y, other_bbox[3])

    if page_max_y == 0:
        page_max_y = page_height

    if item_type == "table":
        HEADER_RATIO = 0.15
        FOOTER_RATIO = 0.88
    elif item_type == "text":
        HEADER_RATIO = 0.05
        FOOTER_RATIO = 0.95
    else:
        # 其他类型
        HEADER_RATIO = 0.08
        FOOTER_RATIO = 0.92

    header_threshold = page_max_y * HEADER_RATIO
    footer_threshold = page_max_y * FOOTER_RATIO

    is_in_header_area = y2 < header_threshold
    is_in_footer_area = y1 > footer_threshold


    if not (is_in_header_area or is_in_footer_area):
        return False

  
    if item_type == "table":
        # 提取表格内容
        table_body = item.get("table_body", "")
        table_text = re.sub(r'<[^>]+>', ' ', table_body).strip()

        # 内容较长的表格可能是正文表格，不删除
        if len(table_text) > 200:
            # logger.info(f"保护长内容表格（{len(table_text)}字符），不判定为页眉页脚")
            return False

        # 表格标题包含编号格式，可能是正文表格
        table_caption = item.get("table_caption", [])
        caption_text = " ".join(table_caption) if isinstance(table_caption, list) else str(table_caption)
        if re.match(r'^\s*\d+(\.\d+)*\s+', caption_text):
            # logger.info(f"保护带编号标题的表格: {caption_text[:50]}")
            return False

        # 表格包含多行数据（超过3行），可能是正文表格
        row_count = table_body.count('<tr')
        if row_count > 3:
            # logger.info(f"保护多行表格（{row_count}行），不判定为页眉页脚")
            return False


    elif item_type == "text":
        text_content = item.get("text", "")
        if isinstance(text_content, list):
            text_content = " ".join(str(x) for x in text_content)

        if re.match(r'^\s*\d+(\.\d+)*\s+\S', text_content):
            logger.info(f"保护编号标题: {text_content[:50]}")
            return False

        if re.search(r'第[一二三四五六七八九十百0-9]+章', text_content):
            logger.info(f"保护章节标题: {text_content[:50]}")
            return False

    return True


def extract_text_from_item(item: dict) -> str:
    """
    从不同类型的item中提取文本内容
    """
    t = item.get("type", "")

    if t == "text":
        text = item.get("text", "")
        if isinstance(text, list):
            return "\n".join(str(x) for x in text if x)
        return str(text)

    elif t == "table":
        # 从table_body的HTML中提取纯文本
        table_html = item.get("table_body", "")
        # 简单去除HTML标签
        import re
        text = re.sub(r'<[^>]+>', ' ', table_html)
        return text.strip()

    elif t == "list":
        list_items = item.get("list_items", [])
        if isinstance(list_items, list):
            return "\n".join(str(x) for x in list_items if x)
        return str(list_items)

    return ""


def clean_latex_to_text(text: str) -> str:
    """
    将误识别为 LaTeX 公式的文本还原为普通文本
    处理常见的数学符号：~、±、℃、°、希腊字母等
    :param text: 可能包含 LaTeX 命令的文本
    :return: 清理后的文本
    """
    if not text or not isinstance(text, str):
        return text

    # ========== 第一步：检测是否为数学片段 ==========
    has_math_delimiters = '$' in text
    has_latex_commands = bool(
        re.search(r'\\(sim|pm|circ|mathrm|degree|times|cdot|left|right|theta|text|min|max)', text))

    if not (has_math_delimiters or has_latex_commands):
        return text  # 不是数学片段，直接返回

    # ========== 第二步：移除 $ 符号 ==========
    cleaned = text.replace('$', '')

    # ========== 第三步：归一化反斜杠 ==========
    cleaned = re.sub(r'\\\\+', r'\\', cleaned)

    # ========== 第四步：处理括号命令 ==========
    # \left( 和 \right) → 普通括号
    cleaned = cleaned.replace(r'\left(', '(')
    cleaned = cleaned.replace(r'\right)', ')')
    cleaned = cleaned.replace(r'\left[', '[')
    cleaned = cleaned.replace(r'\right]', ']')
    cleaned = cleaned.replace(r'\left\{', '{')
    cleaned = cleaned.replace(r'\right\}', '}')

    # ========== 第五步：处理希腊字母 ==========
    greek_letters = {
        r'\theta': 'θ',
        r'\alpha': 'α',
        r'\beta': 'β',
        r'\gamma': 'γ',
        r'\delta': 'δ',
        r'\epsilon': 'ε',
        r'\lambda': 'λ',
        r'\mu': 'μ',
        r'\pi': 'π',
        r'\sigma': 'σ',
        r'\tau': 'τ',
        r'\phi': 'φ',
        r'\omega': 'ω',
        r'\Delta': 'Δ',
        r'\Omega': 'Ω',
    }

    for latex_symbol, unicode_char in greek_letters.items():
        cleaned = cleaned.replace(latex_symbol, unicode_char)

    # ========== 第六步：处理温度符号（完整表达式，优先级最高） ==========
    cleaned = re.sub(r'\^\{?\\circ\}?\s*\\mathrm\{C\}', '℃', cleaned)
    cleaned = re.sub(r'\^\{?\\circ\}?\s*C', '℃', cleaned)
    cleaned = re.sub(r'\\degree\s*\\mathrm\{C\}', '℃', cleaned)
    cleaned = re.sub(r'\\degree\s*C', '℃', cleaned)

    # ========== 第七步：处理剩余的度数符号 ==========
    cleaned = re.sub(r'\^\{?\\circ\}?', '°', cleaned)
    cleaned = re.sub(r'\\circ', '°', cleaned)
    cleaned = re.sub(r'\\degree', '°', cleaned)

    # ========== 第八步：处理其他数学符号 ==========
    replacements = {
        r'\\sim': '~',
        r'\\pm': '±',
        r'\\times': 'X',
        r'\\cdot': '·',
        r'\\div': '÷',
        r'\\leqslant': '≤',
        r'\\geqslant': '≥',
        r'\\leq': '≤',
        r'\\geq': '≥',
        r'\\approx': '≈',
        r'\\neq': '≠',

        # 数学运算符
        r'\\min': 'min',
        r'\\max': 'max',
        r'\\sum': 'Σ',
        r'\\prod': 'Π',
        r'\\int': '∫',

        # 文本命令
        r'\\mathrm\{([^}]+)\}': r'\1',
        r'\\text\{([^}]+)\}': r'\1',
        r'\\mathbf\{([^}]+)\}': r'\1',

        # 空格命令
        r'\\,': ' ',
        r'\\;': ' ',
        r'\\quad': ' ',
        r'\\qquad': '  ',
        r'\\ ': ' ',
    }

    for pattern, replacement in replacements.items():
        cleaned = re.sub(pattern, replacement, cleaned)

    # ========== 第九步：处理上下标符号 ==========
    cleaned = re.sub(r'\^(?![0-9a-zA-Z])', '', cleaned)
    cleaned = re.sub(r'_(?![0-9a-zA-Z])', '', cleaned)
    cleaned = re.sub(r'\^\{([0-9]+)\}', r'^\1', cleaned)
    cleaned = re.sub(r'_\{([0-9]+)\}', r'_\1', cleaned)

    # ========== 第十步：移除多余的花括号 ==========
    cleaned = re.sub(r'\{\}', '', cleaned)
    for _ in range(3):
        cleaned = re.sub(r'\{([^{}])\}', r'\1', cleaned)

    # ========== 第十一步：清理多余空格 ==========
    cleaned = re.sub(r'\s+', ' ', cleaned).strip()

    # ========== 第十二步：最终清理孤立符号 ==========
    cleaned = re.sub(r'[\^_]', '', cleaned)

    return cleaned


def process_content(content_list: List[dict], images: dict, bucket, tenantId: str | None = None):
    """
    处理 MinerU 的 content_list，彻底过滤页眉页脚内容（包括误分类的）
    """
    tenantId = tenantId or ""

    # ========== 第一步：收集页眉页脚文本（包括误分类的） ==========
    header_footer_texts = set()

    # 1. 收集显式标注为header/footer的
    for item in content_list:
        t = item.get("type", "")
        if t in ["header", "footer"]:
            text = extract_text_from_item(item)
            if text:
                header_footer_texts.add(text.strip())

    # 2. 检测被误分类的页眉页脚（table、text等）
    for item in content_list:
        t = item.get("type", "")
        if t in ["header", "footer"]:
            continue  # 已处理

        if is_likely_header_footer(item, content_list):
            text = extract_text_from_item(item)
            if text:
                header_footer_texts.add(text.strip())
                # logger.info(f"检测到误分类的页眉页脚（类型：{t}）: {text[:50]}...")

    # logger.info(f"识别到 {len(header_footer_texts)} 条页眉页脚文本")

    # ========== 第二步：处理内容并过滤页眉页脚 ==========
    content_modify_end = []
    try:
        for idx, item in enumerate(tqdm(content_list, desc='Processing')):
            t = item.get("type", "")

            # 跳过显式标注的页眉页脚
            if t in ["header", "footer"]:
                continue

            # 跳过被检测为页眉页脚的误分类块
            if is_likely_header_footer(item, content_list):
                # logger.info(f"过滤误分类的页眉页脚块（类型：{t}）")
                continue

            page_idx = item.get("page_idx", 0)

            content_item = {
                "id": str(idx),
                "page_idx": str(page_idx),
                "type": t,
                "level": "",
                "content": "",
                "caption": [],
                "footnote": [],
                "img_dmc_id": None,
                "table_dmc_id": None,
            }

            # ========== 图片处理 ==========
            if t == "image":
                content_item["caption"] = item.get("image_caption", [])
                content_item["footnote"] = item.get("image_footnote", [])

                if not item.get("img_path"):
                    continue

                image_url = Path(item["img_path"])
                image_url_name = image_url.name

                try:
                    image_code = images.get(image_url_name)
                    if image_code is None:
                        logger.error(f"images字典中没有找到图片: {image_url_name}")
                        continue
                    img_temp_all_path = os.path.join(img_temp_path, image_url_name)
                    os.makedirs(img_temp_path, exist_ok=True)
                    save_base64_image(image_code, img_temp_all_path)

                    image_filename = image_url.name
                    dmc_id = dmcutil.upload_file(
                        bucket,
                        image_filename,
                        img_temp_all_path,
                        tenantId=tenantId
                    )
                    if dmc_id is None:
                        logger.error(f"DMC上传返回None, 文件: {image_filename}")
                        continue

                    content_item["content"] = "<image></image>"
                    content_item["img_dmc_id"] = dmc_id
                except Exception as e:
                    logger.error(f"处理图片失败: {e}")
                    continue

            # ========== 表格处理 ==========
            elif t == "table":
                content_item["caption"] = item.get("table_caption", [])
                content_item["footnote"] = item.get("table_footnote", [])

                table_body = item.get("table_body", "")
                # 添加HTML解码，还原转义字符
                table_body = html.unescape(table_body)

                # ========== 将 caption 和 footnote 合并到 content 中 ==========
                caption_text = "\n".join(item.get("table_caption", []))
                footnote_text = "\n".join(item.get("table_footnote", []))

                # 组合完整的表格内容
                full_content = []
                if caption_text:
                    full_content.append(f"{caption_text}")
                full_content.append(table_body)
                if footnote_text:
                    full_content.append(f"{footnote_text}")

                content_item["content"] = "\n\n".join(full_content)

                img_path = item.get("img_path")
                if img_path:
                    table_image_url = Path(img_path)
                    table_image_name = table_image_url.name
                    try:
                        table_image_code = images.get(table_image_name)
                        if table_image_code is None:
                            logger.error(f"images字典中没有找到表格图片: {table_image_name}")
                            continue
                        img_temp_all_path = os.path.join(img_temp_path, table_image_name)
                        os.makedirs(img_temp_path, exist_ok=True)
                        save_base64_image(table_image_code, img_temp_all_path)

                        table_image_filename = table_image_url.name  # xxx.jpg

                        table_dmc_id = dmcutil.upload_file(
                            bucket,
                            table_image_filename,
                            img_temp_all_path,
                            tenantId=tenantId
                        )

                        content_item["table_dmc_id"] = table_dmc_id
                    except Exception as e:
                        logger.error(f"表格截图上传失败: {e}")

            # ========== 文本处理 ==========
            elif t == "text":
                text_content = item.get("text", "")
                
                # 清理 LaTeX 公式
                text_content = clean_latex_to_text(text_content)
                
                # 过滤页眉页脚
                if text_content.strip() in header_footer_texts:
                    continue
                
                content_modify_end.append({
                    "id": str(len(content_modify_end)),
                    "page_idx": str(page_idx),
                    "type": "text",
                    # "level": str(item.get("text_level", "")),  # 可能已有，确认一下
                    "text_level": item.get("text_level"),  
                    "content": text_content,
                    "caption": [],
                    "footnote": [],
                    "img_dmc_id": None,
                    "table_dmc_id": None,
                })

            # ========== 列表处理（拆分成独立的文本块） ==========
            elif t == "list":
                list_items = item.get("list_items", [])

                if isinstance(list_items, list):
                    # 过滤页眉页脚
                    filtered_items = [
                        str(li).strip()
                        for li in list_items
                        if li and str(li).strip() not in header_footer_texts
                    ]

                    # 检测列表项是否包含编号格式（如 4.6.1.1、1.2.3等）
                    # 正则 ^(\d+(\.\d+)+) 确保只匹配至少包含一个点的编号（即多级编号），加上 "1 文本" 这种单级编号
                    def is_title_format(text):
                        text = text.strip()
                        # 多级编号（如 1.2、10.1.2）
                        if re.match(r"^(\d+(?:\.\d+)+)", text):
                            return True
                        # 单级编号 + 空格 + 文本（如 "10 标准"）
                        if re.match(r"^(\d+)\s+[\u4e00-\u9fa5a-zA-Z]", text):
                            return True
                        # # 单级编号 + 直接跟中文（如 "10标准"） 看后续文档结构选择开放
                        # if re.match(r"^(\d+)[\u4e00-\u9fa5]", text):
                        #     return True
                        return False
                    
                    has_numbered_items = any(
                        is_title_format(item_text)
                        for item_text in filtered_items
                    )

                    if has_numbered_items:
                        # 如果列表项包含编号，拆分成独立的 text 类型块
                        # 改为聚合模式：只有遇到新的多级编号才分段，普通项（如 "1 文本"）合并到上一段
                        current_chunk_text = []
                        current_level = ""

                        for list_item_text in filtered_items:
                            list_item_text = list_item_text.strip()
                            if not list_item_text:
                                continue

                            # 清理 LaTeX 公式
                            list_item_text = clean_latex_to_text(list_item_text)

                            # 提取编号层级（如 4.6.1.1 → 层级为4）
                            # 仅当匹配到多级编号时，才视为新段落的开始
                            multi_level_match = re.match(r"^(\d+(?:\.\d+)+)", list_item_text)
                            single_level_match = re.match(r"^(\d+)(?:\s+|(?=[\u4e00-\u9fa5]))", list_item_text)
                            
                            if multi_level_match:
                                # 多级编号（如 10.1、4.6.1.1）：作为新段落
                                if current_chunk_text:
                                    content_modify_end.append({
                                        "id": str(len(content_modify_end)),
                                        "page_idx": str(page_idx),
                                        "type": "text",
                                        "text_level": current_level if current_level else None,
                                        "content": "\n".join(current_chunk_text),
                                        "caption": [],
                                        "footnote": [],
                                        "img_dmc_id": None,
                                        "table_dmc_id": None,
                                    })
                                    current_chunk_text = []
                                
                                # 开始新的一段
                                current_chunk_text.append(list_item_text)
                                current_level = str(len(multi_level_match.group(1).split('.')))
                            elif single_level_match:
                                # 单级编号（如 "10 标准" 或 "10标准"）：作为新段落
                                # 检查编号后面是否有实际内容
                                num_end = single_level_match.end()
                                remaining = list_item_text[num_end:].strip() if num_end < len(list_item_text) else ""
                                
                                # 如果编号后面直接跟中文，remaining 可能为空，需要特殊处理
                                if not remaining:
                                    # 检查是否是 "10中文" 格式
                                    full_match = re.match(r"^(\d+)([\u4e00-\u9fa5].*)$", list_item_text)
                                    if full_match:
                                        remaining = full_match.group(2)
                                
                                if remaining:
                                    # 有实际内容，作为标题处理
                                    if current_chunk_text:
                                        content_modify_end.append({
                                            "id": str(len(content_modify_end)),
                                            "page_idx": str(page_idx),
                                            "type": "text",
                                            "text_level": current_level if current_level else None,
                                            "content": "\n".join(current_chunk_text),
                                            "caption": [],
                                            "footnote": [],
                                            "img_dmc_id": None,
                                            "table_dmc_id": None,
                                        })
                                        current_chunk_text = []
                                    
                                    current_chunk_text.append(list_item_text)
                                    current_level = "1"  # 单级编号，层级为1
                                else:
                                    # 只有编号没有内容，合并到当前段落
                                    current_chunk_text.append(list_item_text)
                            else:
                                # 不是编号格式（纯文本），合并到当前段落
                                current_chunk_text.append(list_item_text)

                        # 保存最后一段
                        if current_chunk_text:
                            content_modify_end.append({
                                "id": str(len(content_modify_end)),
                                "page_idx": str(page_idx),
                                "type": "text",
                                "level": current_level,
                                "content": "\n".join(current_chunk_text),
                                "caption": [],
                                "footnote": [],
                                "img_dmc_id": None,
                                "table_dmc_id": None,
                            })
                        
                        continue  # 跳过后续的 content_modify_end.append
                    else:
                        # 如果列表项不包含编号，按原逻辑合并
                        # 清理每个列表项中的 LaTeX 公式
                        filtered_items = [clean_latex_to_text(item) for item in filtered_items]
                        list_content = "\n".join(filtered_items)
                        content_item["content"] = list_content.strip()
                else:
                    content_item["content"] = clean_latex_to_text(str(list_items))

                if "sub_type" in item:
                    content_item["level"] = str(item["sub_type"])

            # ========== 公式处理（还原为普通文本） ==========
            elif t == "equation":
                equation_text = str(item.get("text", "")).strip()
                # 将公式还原为普通文本
                cleaned_text = clean_latex_to_text(equation_text)

                # 如果还原后的文本与原文本差异很大，说明是真正的数学公式，保留原样
                # 否则，说明是误识别的普通文本，使用还原后的文本
                if len(cleaned_text) > 0:
                    content_item["content"] = cleaned_text
                    content_item["type"] = "text"  # 改为 text 类型
                    logger.info(f"公式还原为文本: {equation_text} → {cleaned_text}")
                else:
                    content_item["content"] = equation_text

            # ========== 其他类型 ==========
            else:
                raw_content = item.get("text", "") or item.get("content", "")
                raw_content = clean_latex_to_text(str(raw_content).strip())
                content_item["content"] = raw_content

            # 只添加有效内容
            if (
                    content_item["content"]
                    or content_item["img_dmc_id"]
                    or content_item["table_dmc_id"]
            ):
                content_modify_end.append(content_item)

        # 清理临时图片
        for file in Path(img_temp_path).glob("*"):
            if file.is_file():
                try:
                    file.unlink()
                except Exception as e:
                    logger.error(f"删除临时文件 {file} 失败: {e}")

    except Exception as e:
        logger.error(f"内容处理异常: {e}")
        logger.error(traceback.format_exc())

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


# def save_mineru_complete_json(result: dict, output_file: str = "mineru_complete_result.json"):
#     """
#     保存 MinerU 返回的完整 JSON 结果
#     :param result: upload_pdf_file 返回的完整结果
#     :param output_file: 输出文件路径
#     """
#     try:
#         with open(output_file, "w", encoding="utf-8") as f:
#             json.dump(result, f, ensure_ascii=False, indent=2)
#
#         print(f"完整 JSON 已保存到: {os.path.abspath(output_file)}")
#         return output_file
#     except Exception as e:
#         print(f"保存完整 JSON 失败: {e}")
#         return None


def process_pdf(pdf_path: str, bucket: str, output_dir: str, tenantId: str | None = None):
    """
    增加 tenantId 参数，从上游传下来，继续传给 process_content
    """
    # 处理单个文件
    result = upload_pdf_file(pdf_path, output_dir)

    # 创建 Path 对象处理文件名
    path_obj = Path(pdf_path)
    file_name = path_obj.stem

    # # 调试解析使用   保存完整的 MinerU 返回结果
    # complete_json_file = f"mineru_complete_{file_name}.json"
    # save_mineru_complete_json(result, complete_json_file)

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