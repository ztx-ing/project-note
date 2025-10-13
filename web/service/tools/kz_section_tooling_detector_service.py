# web/service/tools/kz_section_tooling_detector_service.py
import datetime
import os
import uuid
import logging
import threading
import requests
import numpy as np
from PIL import Image
import fitz
from flask import jsonify, Response
from pathlib import Path
import io
import json
import re  # [新增]
from rapidfuzz import fuzz  # [新增：更靠谱的模糊匹配]
# from paddleocr import PaddleOCR  # [新增：OCR]
from web.service.tools.PaddleOCR.paddleocr import PaddleOCR
from web.util.dmc_util import DmcUtil

from web.util.font_util import FontLoader
from web.util.image_util import draw_detections
# 从项目根目录导入配置
from config import dmc_username, dmc_pwdhash, dmc_url, yolo_url, kz_file_limit_size, kz_heartbeat_interval


# 从项目导入所需的模块和配置
from web.service.isv_image_ocr.gpt4o_pics import is_url
from web.util.log_setting import setup_logging

logger = setup_logging()

CONFIG = {
    "margin_ratio": 0.05,  # 边界扩展比例
    "output_dir": "temp/results",
    "max_pages": 5,
    "default_bucket": "KSC",
    "font_path": "arial.ttf",
    "font_size": 24,
    "class_names": {
        0: "section",
        1: "tooling",
        2: "table",
        3: "text",
        4: "kezi",
        5: "keziw",
        6: "quxian",
        7: "tuyou",
        8: "other_zhuangzhi",
        9: "unknown",
        10: "inside",
        11: "hengpou",
        12:"strength",
        13:"quxian_s",
    },
    "box_colors" : {
        "section": "#FF0000",         # red
        "tooling": "#0000FF",         # blue
        "table": "#008000",           # green
        "text": "#FFFF00",            # yellow
        "kezi": "#00FFFF",            # cyan
        "keziw": "#FF00FF",           # magenta
        "quxian": "#A52A2A",          # brown
        "tuyou": "#FFC0CB",           # pink
        "other_zhuangzhi": "#808080", # gray
        "unknown": "#FFA500",         # orange
        "inside": "#800080",          # purple
        "hengpou": "#008080",
        "strength": "FFC0CB",        # 待换新
        "quxian_s": "FFA500"        # 待换新
    },
    "category_map": {
        "section": "poumian",
        "tooling": "gongzhuang",
        "table": "table",
        "text": "text",
        "kezi": "kezi",
        "keziw": "keziw",
        "quxian": "quxian",
        "tuyou": "tuyou",
        "other_zhuangzhi": "other_zhuangzhi",
        "unknown": "unknown",
        "inside": "inside",
        "hengpou": "hengpou",
        "strength":"strength",
        "quxian_s":"quxian_s"
    },
    "class_thresholds": {
        "section": 0.6,
        "tooling": 0.6,
        "table": 0.25,
        "text": 0.25,
        "kezi": 0.25,
        "keziw": 0.25,
        "quxian": 0.25,
        "tuyou": 0.25,
        "other_zhuangzhi": 0.25,
        'unknown': 0.25,
        'inside': 0.25,
        'hengpou':0.25,
        "strength":0.25,
        "quxian_s":0.25,
    },
    "conf_threshold":0.25,
    "save_intermediate_results": False,
    "use_onnx_model": False,
    "torch_model_path":"app/llm/tools/torch_yolo/best.pt",
    "onnx_model_path": "app/llm/tools/onnx_yolo/best.onnx",

    # ---------------- [新增] OCR 与控制点表格配置 ----------------
    "ocr": {
        "use_gpu": False,
        "lang": "ch",
        "min_conf": 0.30,
        # 可选：限制 OCR 输入长边，降低内存占用
        "max_long_side": 2200
    },
    "control_table": {
        "category_name": "control_table",
        "stop_after_first": True,
        "title_keywords": [
            "控制点", "TEST POINTS", "CONTROL POINT", "CONTRAL POINT",
            "STATIC TEST DATA", "STATIC LOADS", "LOAD/DEFLECTION",
            "LOAD DEFLECTION POINTS", "静刚度特性检测点", "静态标准点",
            "静特性曲线要求", "FORCE DISPLACEMENT CURVE"
        ],
        "group_a": [
            "HEIGHT", "DISPLACEMENT", "DEFLECTION", "H",
            "位移", "高度", "压缩量", "剩余高", "残高", "残余高度", "压缩至", "变形量", "变行量"
        ],
        "group_b": [
            "FORCE", "LOAD", "F",
            "载荷", "力", "力值", "负荷", "设计值", "设计至", "结果"
        ],
        "german_pairs": [["PRUEFKRAFT", "FEDERWEG"]],
        "common_corrections": {
            "DEFECTION": "DEFLECTION",
            "DEFELETION": "DEFLECTION",
            "CONTRAL": "CONTROL",
            "STATICT": "STATIC",
            "HEIGTH": "HEIGHT",
            "LODE": "LOAD",
            "FORCR": "FORCE",
            "PRÜFKRAFT": "PRUEFKRAFT",
            "PRUFKRAFT": "PRUEFKRAFT"
        },
        # 忽略"纯尺寸/数值/符号"token，避免噪声
        "ignore_patterns": [
        "^[0-9]\\-+.,/()```math```{}°± ≤≥=ØøΦφ×\\\\s]*$",
        "^[0-9 ]{4,}$"
        ],
        # 明确表头模式（提升 F(N)/H(mm) 的命中稳定性）
        "header_regex": [
            r"\bF\s*KATEX_INLINE_OPEN\s*N\s*KATEX_INLINE_CLOSE", r"\bH\s*KATEX_INLINE_OPEN\s*MM\s*KATEX_INLINE_CLOSE"
        ]
    }
}

# 如果配置了保存中间结果，确保目录存在
if CONFIG['save_intermediate_results']:
    os.makedirs(CONFIG['output_dir'], exist_ok=True)
    logger.info(f"结果目录: {CONFIG['output_dir']}")

class KZSectionToolingService:
    def __init__(self):
        self.config = CONFIG
        # 检查是否使用ONNX模型
        # if self.config.get("use_onnx_model", False):
        #     logger.info("使用ONNX模型进行推理")
        #     self.model = YOLODetector(
        #         model_path=Path(self.config["onnx_model_path"]),
        #         class_names=self.config["class_names"],
        #         conf_threshold=0.25,
        #         input_size=1024,
        #         use_onnx=True
        #     )

        # 字体
        self.font_loader = FontLoader(
            font_path=self.config["font_path"],
            font_size=self.config["font_size"]
        )
        self.font = self.font_loader.font
        # 如果保存中间结果，创建输出目录
        if self.config["save_intermediate_results"]:
            self.output_dir = Path("output/results")
            os.makedirs(self.output_dir, exist_ok=True)

        # ---------------- [新增] 初始化 OCR ----------------
        self.ocr = PaddleOCR(
            use_angle_cls=True,
            lang=self.config["ocr"].get("lang", "ch"),
            use_gpu=self.config["ocr"].get("use_gpu", False),
            det=True, rec=True, show_log=False
        )
        # 预编译忽略规则
        self._ignore_regexes = [re.compile(p) for p in self.config["control_table"]["ignore_patterns"]]

    # ---------------- [新增] OCR辅助方法 ----------------
    @staticmethod
    def _to_half_width(s: str) -> str:
        res = []
        for ch in s:
            code = ord(ch)
            if code == 0x3000: code = 0x20
            elif 0xFF01 <= code <= 0xFF5E: code -= 0xFEE0
            res.append(chr(code))
        return "".join(res)

    def _normalize(self, s: str) -> str:
        s = s.strip()
        s = self._to_half_width(s)
        s = s.replace("，", ",").replace("／", "/").replace("：", ":").replace("；", ";")
        s = s.replace("|", "/").replace("\\", "/")
        s = s.upper()
        # 常见OCR纠正
        for a, b in self.config["control_table"]["common_corrections"].items():
            if a in s:
                s = s.replace(a, b)
        s = " ".join(s.split())
        return s

    def _should_ignore(self, token_norm: str) -> bool:
        for rgx in self._ignore_regexes:
            if rgx.fullmatch(token_norm):
                return True
        # 没有字母且没有中文就忽略
        if not re.search(r"[A-Z]", token_norm) and not re.search(r"[\u4e00-\u9fff]", token_norm):
            return True
        return False

    def _ocr_image(self, pil_img: Image.Image):
        # 尺寸约束，避免超大图带来内存暴涨
        max_long = self.config["ocr"].get("max_long_side", 2200)
        w, h = pil_img.size
        scale = 1.0
        if max(w, h) > max_long:
            scale = max_long / float(max(w, h))
            pil_img = pil_img.resize((int(w*scale), int(h*scale)), Image.BICUBIC)

        img_np = np.array(pil_img)
        res = self.ocr.ocr(img_np, cls=True)
        items = res[0] if (res and res[0]) else []
        lines = [(self._normalize(it[1][0]), it[1][1]) for it in items]
        # 过滤低置信和无效token
        lines = [(t, c) for t, c in lines if c >= self.config["ocr"]["min_conf"] and not self._should_ignore(t)]
        return lines

    def _text_contains_any(self, text: str, candidates: list, thr=80) -> bool:
        # 使用模糊匹配容忍小错
        for c in candidates:
            if fuzz.partial_ratio(text, self._normalize(c)) >= thr:
                return True
        return False

    def _is_control_table_by_rules(self, lines: list) -> bool:
        """
        lines: list of (token_norm, conf)
        规则：
        1) 命中标题关键字
        2) 或 A/B 组同图共现
        3) 或德文对共现
        4) 或表头正则 F(N)/H(mm) 共现
        """
        cfg = self.config["control_table"]

        # 拼整段文本
        full_text = " ".join([t for t, _ in lines])

        # 规则1：标题
        if self._text_contains_any(full_text, cfg["title_keywords"], thr=82):
            return True

        # 规则4：表头正则
        header_hits = []
        for pattern in cfg["header_regex"]:
            if re.search(pattern, full_text):
                header_hits.append(pattern)
        if len(header_hits) >= 2:  # F(N) 与 H(mm) 都命中
            return True

        # 规则2：A/B 组共现
        a_hit = self._text_contains_any(full_text, cfg["group_a"], thr=78)
        b_hit = self._text_contains_any(full_text, cfg["group_b"], thr=78)
        if a_hit and b_hit:
            return True

        # 规则3：德文对
        for a, b in cfg["german_pairs"]:
            if re.search(a, full_text) and re.search(b, full_text):
                return True

        return False

    def find_control_point_table(self, table_images: list):
        """
        在 table 裁剪图列表中查找第一个"控制点表格"
        :return: 命中的 PIL.Image 或 None
        """
        for idx, img in enumerate(table_images):
            try:
                lines = self._ocr_image(img)
                if not lines:
                    continue
                if self._is_control_table_by_rules(lines):
                    logger.info(f"控制点表格命中：第 {idx+1} 个 table")
                    return img
            except Exception as e:
                logger.warning(f"OCR 失败（跳过本图）：{e}")
        return None

    # ---------------- 原有流程 ----------------
    def download_dmc_file(self, dmc_id, session_id, bucket=None):
        if bucket is None:
            bucket = self.config["default_bucket"]
        if is_url(dmc_id):
            download_url = dmc_id
            logger.info(f"检测到完整URL，直接使用: {download_url}")
        else:
            download_url = f"{dmc_url}/api/dmc/v2/file/{bucket}/preview/{dmc_id}"
            logger.info(f"构建下载URL: {download_url}")

        try:
            response = requests.get(download_url)
            if response.status_code == 200:
                pdf_content = response.content
                logger.info(f"文件下载成功, 大小: {len(pdf_content)} 字节")
                return pdf_content
            else:
                logger.error(f"文件下载失败, 状态码: {response.status_code}")
                return None
        except Exception as e:
            logger.error(f"下载文件时出错: {str(e)}")
            return None

    # def pdf_to_images(self, pdf_bytes, max_pages=5):
    #     try:
    #         info = pdfinfo_from_bytes(pdf_bytes)
    #         total_pages = info["Pages"]
    #         pages_to_convert = min(max_pages, total_pages)
    #         logger.info(f"PDF总页数: {total_pages}, 转换前 {pages_to_convert} 页")
    #         images = convert_from_bytes(
    #             pdf_bytes, dpi=300, first_page=1, last_page=pages_to_convert,
    #             fmt='jpeg', thread_count=2
    #         )
    #         logger.info(f"成功转换 {len(images)} 页")
    #         return images
    #     except Exception as e:
    #         logger.error(f"PDF转换失败: {str(e)}", exc_info=True)
    #         return []


    def pdf_to_images(self, pdf_bytes: bytes, max_pages: int = 5, dpi: int = 300):
        try:
            # 从内存字节打开 PDF
            doc = fitz.open(stream=pdf_bytes, filetype="pdf")
            total_pages = doc.page_count
            pages_to_convert = min(max_pages, total_pages)
            logger.info(f"PDF总页数: {total_pages}, 转换前 {pages_to_convert} 页")

            # DPI -> 缩放系数（PDF 坐标基于 72 DPI）
            scale = dpi / 72.0
            matrix = fitz.Matrix(scale, scale)

            images = []
            for i in range(pages_to_convert):
                page = doc.load_page(i)
                # 渲染为位图（alpha=False 得到 RGB）
                pix = page.get_pixmap(matrix=matrix, alpha=False)

                # 转成 PIL.Image（用 PNG 字节更通用，避免手动处理通道数）
                img_bytes = pix.tobytes("png")
                im = Image.open(io.BytesIO(img_bytes))
                im.load()  # 确保完全读入内存，释放底层句柄
                images.append(im)

            doc.close()
            logger.info(f"成功转换 {len(images)} 页")
            return images
        except Exception as e:
            logger.error(f"PDF转换失败: {str(e)}", exc_info=True)
            return []

    def detect_all_components(self, images, session_id):
        session_dir = None
        if self.config["save_intermediate_results"]:
            session_dir = os.path.join(self.config['output_dir'], session_id)
            os.makedirs(session_dir, exist_ok=True)

        all_detections = []
        page_visualizations = []

        for page_idx, image in enumerate(images, start=1):
            logger.info(f"处理第 {page_idx}/{len(images)} 页...")
            page_detections = []

            try:
                buf = io.BytesIO()
                image.save(buf, format='JPEG')
                buf.seek(0)
                files = {'file': ('image.jpg', buf, 'image/jpeg')}
                # 使用从配置中导入的 yolo_url 而不是硬编码的 URL
                res = requests.post(yolo_url, files=files)
                results = json.loads(res.content.decode('utf-8'))
                # 添加调试信息
                logger.info(f"YOLO服务返回结果: {results}")
                # results = self.model.detect(image)
                class_names = self.config["class_names"]  # [修改]

                # 检查YOLO服务是否返回错误
                if 'detail' in results and results['detail'] == 'Not Found':
                    logger.error(f"YOLO服务未找到: {yolo_url}")
                    raise Exception(f"YOLO服务未找到: {yolo_url}")
                
                # 检查YOLO服务是否返回正确的格式
                if not isinstance(results, dict) or 'cls' not in results or 'conf' not in results or 'xyxy' not in results:
                    logger.error(f"YOLO服务返回格式不正确: {results}")
                    raise Exception(f"YOLO服务返回格式不正确: {results}")

                if results is not None:
                    # [修改] 加上 enumerate，避免未定义 i
                    for i, (cls_, conf, xyxy) in enumerate(zip(results['cls'], results['conf'], results['xyxy'])):
                    # for i, det in enumerate(results[0].boxes):
                        class_id = int(cls_)
                        class_name = class_names.get(class_id, f"unknown_{class_id}")
                        # conf = float(det.conf)
                        # class_id = int(det.cls)
                        # class_name = self.config['class_names'].get(class_id, f"unknown_{class_id}")

                        # 获取类别特定的置信度阈值
                        class_threshold = self.config["class_thresholds"].get(class_name, self.config["conf_threshold"])

                        # 跳过低于类别阈值的检测
                        if conf < class_threshold:
                            logger.debug(f"跳过 {class_name} (置信度 {conf:.4f} < 阈值 {class_threshold})")
                            continue

                        x1, y1, x2, y2 = int(xyxy[0]), int(xyxy[1]), int(xyxy[2]), int(xyxy[3])
                        # x1, y1, x2, y2 = det.xyxy[0].cpu().numpy().astype(int)

                        img_width, img_height = image.size

                        width = x2 - x1
                        height = y2 - y1
                        margin_x = int(width * self.config['margin_ratio'])
                        margin_y = int(height * self.config['margin_ratio'])

                        x1 = max(0, x1 - margin_x)
                        y1 = max(0, y1 - margin_y)
                        x2 = min(img_width, x2 + margin_x)
                        y2 = min(img_height, y2 + margin_y)

                        cropped_img = image.crop((x1, y1, x2, y2))

                        image_url = None
                        if self.config["save_intermediate_results"]:
                            filename = f"page_{page_idx}_{class_name}_{i}.png"
                            file_path = os.path.join(session_dir, filename)
                            cropped_img.save(file_path)
                            logger.info(f"保存裁剪图像: {file_path}")
                            image_url = f"/results/{session_id}/{filename}"

                        detection = {
                            "class_name": class_name,
                            "confidence": conf,
                            "page": page_idx,
                            "bbox": [int(x1), int(y1), int(x2), int(y2)],
                            "image_url": image_url,
                            "cropped_image": cropped_img
                        }
                        all_detections.append(detection)
                        page_detections.append(detection)
                        logger.info(f"第 {page_idx} 页检测到 {class_name}, 置信度: {conf:.4f}")
                else:
                    logger.info(f"第 {page_idx} 页未检测到任何目标")

                # 创建可视化图像
                if page_detections:
                    # 绘制检测框
                    vis_image = image.copy()
                    vis_image = draw_detections(
                        image=vis_image,
                        detections=page_detections,
                        box_colors=self.config["box_colors"],
                        font=self.font
                    )
                    vis_image_url = None
                    # 如果保存中间结果，保存可视化图像
                    if self.config["save_intermediate_results"]:
                        vis_filename = f"page_{page_idx}_visualization.png"
                        vis_path = os.path.join(session_dir, vis_filename)
                        vis_image.save(vis_path)
                        vis_image_url = f"/results/{session_id}/{vis_filename}"

                    page_visualizations.append({"page": page_idx, "image_url": vis_image_url})
                else:
                    vis_image_url = None
                    if self.config["save_intermediate_results"]:
                        vis_filename = f"page_{page_idx}.png"
                        vis_path = os.path.join(session_dir, vis_filename)
                        image.save(vis_path)
                        vis_image_url = f"/results/{session_id}/{vis_filename}"

                    page_visualizations.append({"page": page_idx, "image_url": vis_image_url})

            except Exception as e:
                logger.error(f"处理第 {page_idx} 页时出错: {str(e)}", exc_info=True)
                vis_image_url = None
                if self.config["save_intermediate_results"]:
                    vis_filename = f"page_{page_idx}.png"
                    vis_path = os.path.join(session_dir, vis_filename)
                    image.save(vis_path)
                    vis_image_url = f"/results/{session_id}/{vis_filename}"

                page_visualizations.append({"page": page_idx, "image_url": vis_image_url})
                continue

        return all_detections, page_visualizations

    def group_images_by_category(self, detections):
        """
        根据检测结果将图像按类别分组
        :param detections: 检测结果列表
        :return: 按类别分组的图像字典
        """
        grouped_images = {}
        category_map = self.config["category_map"]

        # 初始化所有类别
        for category in category_map.values():
            grouped_images[category] = []

        # Find the "inside" bounding box
        inside_bboxes = [det["bbox"] for det in detections if det["class_name"] == "inside"]

        # Process all detections
        for det in detections:
            class_name = det["class_name"]
            # 获取裁剪的图像对象
            cropped_image = det["cropped_image"]

            # 映射到下游类别
            downstream_category = category_map.get(class_name)
            if downstream_category:
                grouped_images[downstream_category].append(cropped_image)
                logger.info(f"将 {class_name} 图像添加到 {downstream_category} 类别")
            else:
                logger.warning(f"未知类别: {class_name}, 无法映射到下游类别")

        # Create outside category if inside bbox exists
        if inside_bboxes:
            grouped_images["outside"] = []
            # Use the first inside bbox for simplicity, or you can merge all inside bboxes
            inside_bbox = inside_bboxes[0]  # [x1, y1, x2, y2]

            for det in detections:
                class_name = det["class_name"]
                cropped_image = det["cropped_image"]
                bbox = det["bbox"]  # [x1, y1, x2, y2]

                # Skip inside category itself
                if class_name == "inside":
                    continue

                # Check if the detection is outside the inside bbox
                # A detection is outside if it doesn't overlap with the inside bbox
                det_x1, det_y1, det_x2, det_y2 = bbox
                inside_x1, inside_y1, inside_x2, inside_y2 = inside_bbox

                # Check if boxes overlap
                overlap = not (det_x2 < inside_x1 or det_x1 > inside_x2 or
                              det_y2 < inside_y1 or det_y1 > inside_y2)

                # If there's no overlap, it's outside
                if not overlap:
                    # Map to appropriate category
                    downstream_category = category_map.get(class_name, class_name)
                    grouped_images["outside"].append({"image": cropped_image, "category": downstream_category})
                    logger.info(f"将 {class_name} 图像添加到 outside 类别，映射为 {downstream_category}")

        return grouped_images

    # ---------------- [新增] 在分组后标注"控制点表格" ----------------
    def attach_control_table_category(self, grouped_images: dict):
        control_cfg = self.config["control_table"]
        cat_name = control_cfg["category_name"]

        # 先确保 key 存在
        if cat_name not in grouped_images:
            grouped_images[cat_name] = []

        tables = grouped_images.get("table", [])
        if not tables:
            return grouped_images  # 没有 table 不处理

        hit_img = self.find_control_point_table(tables)
        if hit_img is not None:
            grouped_images[cat_name].append(hit_img)
            logger.info("找到控制点表格，已加入分组 control_table")
            if control_cfg.get("stop_after_first", True):
                # 只要找到一个就停止（这里不再继续搜）
                return grouped_images
        return grouped_images

    def call_kz_recognize(self, grouped_images, bucket, token):
        """
        调用下游接口 kz_recognize
        :param grouped_images: 按类别分组的图像字典（值为PIL.Image对象列表）
        :return: 下游接口的响应
        """
        try:
            summary = {}
            for category, images in grouped_images.items():
                if category == "outside":
                    outside_summary = {}
                    for item in images:
                        sub_category = item.get("category", "unknown")
                        outside_summary[sub_category] = outside_summary.get(sub_category, 0) + 1
                    summary["outside"] = outside_summary
                else:
                    summary[category] = len(images)

            logger.info(f"调用下游接口 kz_recognize, 图像数量: {summary}")

            from web.api.kz_tools_api import kz_recognize
            result = kz_recognize(grouped_images, bucket, token)
            logger.info("下游接口调用成功")
            return result
        except Exception as e:
            logger.error(f"调用下游接口失败: {str(e)}", exc_info=True)
            return {"error": f"调用下游接口失败: {str(e)}"}

    def process_detection_request(self, request):
        session_id = f"{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
        logger.info(f"开始处理请求: {session_id}")
        request_data = request.get_json()
        dmc_id = request_data.get("dmc_id")
        bucket = request_data.get("bucket", self.config["default_bucket"])
        token = request.headers.get("token")
        def generate_events():
            try:
                dmcutil = DmcUtil(dmc_username, dmc_pwdhash)
                max_retries = 3
                file_size = -1
                for retry in range(max_retries):
                    try:
                        response_fileinfo = dmcutil.get_file_info(
                            dmcutil.get_user_token(), dmc_id, bucket
                        )
                        response_fileinfo = response_fileinfo.json()
                        if response_fileinfo.get("code") == 200:
                            file_size = response_fileinfo.get("data", {}).get("size", -1)
                            if file_size != -1:
                                break
                    except Exception as e:
                        print(f"第{retry + 1}次调用API出错: {str(e)}")

                if file_size == -1:

                    yield f"id: {session_id}\n"
                    yield "event: failed\n"
                    yield "data: {\"failed_info\": \"服务端繁忙，多次调用无法获取文件大小\"}\n\n"
                    return
                elif file_size > kz_file_limit_size:
                    yield f"id: {session_id}\n"
                    yield "event: failed\n"
                    yield "data: {\"failed_info\": \"文件过大无法解析\"}\n\n"
                    return

                process_complete = threading.Event()
                results = []
                error_msg = None

                def process_pic_wrapper():
                    nonlocal results, error_msg
                    try:
                        # 子线程使用独立日志器，避免依赖Flask上下文
                        logger.info(f"开始进行图纸内容识别")
                        # 执行图纸内容识别（此时操作不依赖任何Flask上下文）
                        results = KZSectionToolingService().post_process(session_id, dmc_id, bucket,token)
                        logger.info(f"图纸内容识别完成")
                    except Exception as e:
                        error_msg = str(e)
                        logger.info(f"图纸内容识别失败: {str(e)}")
                    finally:
                        process_complete.set()

                processing_thread = threading.Thread(target=process_pic_wrapper, daemon=True)
                processing_thread.start()

                # 发送心跳直到处理完成（每10秒一次）
                while not process_complete.is_set():
                    yield f"id: {session_id}\n"
                    yield "event: heartbeat\n"
                    yield "data: {}\n\n"
                    # 等待10秒，同时监听处理完成信号
                    process_complete.wait(kz_heartbeat_interval)

                if error_msg:
                    raise Exception(error_msg)

                processing_thread.join()
                yield f"id: {session_id}\n"
                yield "event: message\n"
                yield f"data: {json.dumps(results, ensure_ascii=False)}\n\n"
                # 发送最终完成事件
                yield f"id: {session_id}\n"
                yield "event: SUCCESS\n"
                yield "data: 所有解析结果已发送完成\n\n"

            except Exception as e:
                yield f"id: {session_id}\n"
                yield "event: failed\n"
                yield f"data: {str(e)}\n\n"

        return Response(
            generate_events(), mimetype="text/event-stream",
            headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
        )


    def post_process(self, session_id, dmc_id, bucket, token):
        pdf_content = self.download_dmc_file(dmc_id, session_id, bucket)
        if not pdf_content:
            return {"success": False, "message": "文件下载失败","data": ""}

        images = self.pdf_to_images(pdf_content, self.config['max_pages'])

        if not images:
            return {"success": False, "message": "PDF转换图像失败","data": ""}

        detections, page_visualizations = self.detect_all_components(images, session_id)
        if not detections:
            return {"success": False, "message": "未检测到任何组件","data": ""}

        grouped_images = self.group_images_by_category(detections)

        # ---------------- [新增] 从 table 中识别控制点表格，并加入新的类别 ----------------
        grouped_images = self.attach_control_table_category(grouped_images)

        kz_response = self.call_kz_recognize(grouped_images, bucket, token)
        kz_response["session_id"] = session_id
        return kz_response