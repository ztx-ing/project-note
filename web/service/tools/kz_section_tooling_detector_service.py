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
import re
from rapidfuzz import fuzz

# 从项目导入所需的模块和配置
from web.service.tools.ocr_client import OCRClient
from web.util.font_util import FontLoader
# from web.util.image_util import draw_detections
from config import dmc_username, dmc_pwdhash, dmc_url, yolo_url, kz_file_limit_size, kz_heartbeat_interval
# from web.util.dmc_util import DmcUtil
from web.api.kz_api_zixuan.kz_tech_pdfparse.kz_dmc_service import DmcUtil
from web.util.gpt4o_pics import is_url
from web.util.log_setting import setup_logging

logger = setup_logging()

# 全局配置
# 全局配置 (精简优化版)
CONFIG = {
    # --- 基础设置 ---
    "output_dir": "temp/results",
    "max_pages": 5,             # PDF最大处理页数
    "default_bucket": "KSC",    # DMC默认存储桶
    "save_intermediate_results": False, # 是否保存中间过程图片(调试用)

    # --- 字体设置 (本地画图用) ---
    "font_path": "arial.ttf",
    "font_size": 24,            # (注: 新版画图代码已自动缩放字号，此基准值仍需保留)

    # ---  阈值设置 ---
    # 逻辑：只需定义与全局阈值(0.25)不同的类别。
    # 代码中已使用 .get(name, conf_threshold) 获取，未定义的会自动用 0.25
    "conf_threshold": 0.25,     # 全局默认阈值
    "class_thresholds": {
        "section": 0.6,         # 只有这两个需要高置信度
        "tooling": 0.6,
        # 其他所有类别 (table, text, inside...) 默认走 0.25，无需在此罗列
    },

    # --- 颜色定义 (用于画图) ---
    # 确保包含了你新训练的所有类别
    "box_colors": {
        "section": "#FF0000", "tooling": "#0000FF",
        "table": "#008000", "text": "#FFFF00",
        "inside": "#800080", "hengpou": "#008080", "quxian_s": "#FFA500", # 新类别
        "kezi": "#00FFFF", "keziw": "#FF00FF", "quxian": "#A52A2A",
        "tuyou": "#FFC0CB", "other_zhuangzhi": "#808080", "unknown": "#FFA500",
        "strength": "#FFC0CB"
    },

    # --- 下游接口映射 ---
    # 将 YOLO 的英文名映射为下游接口需要的字段名
    "category_map": {
        # 特殊映射
        "section": "poumian",
        "tooling": "gongzhuang",
        # 原样映射 (虽然 key=value，但留着作为“白名单”更安全)
        "table": "table", "text": "text",
        "inside": "inside", "hengpou": "hengpou", "quxian_s": "quxian_s",
        "kezi": "kezi", "keziw": "keziw", "quxian": "quxian",
        "tuyou": "tuyou", "strength": "strength",
        "other_zhuangzhi": "other_zhuangzhi", "unknown": "unknown"
    },

    # --- 可视化配置 ---
    "visualization_options": {
        "draw_all_detections": True,
        "draw_reading_order": True, # 如果设为 True，会调用优化后的画图逻辑
        # 定义不同区域的配色方案 (阅读顺序连线或标号颜色)
        "color_schemes": {
            "inside": {"text": "#0000FF", "table": "#00FFFF"},  # 蓝色系
            "outside": {"text": "#FF0000", "table": "#00FF00"}  # 红绿系
        }
    },

    # --- 控制点表格规则 (保持不变) ---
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
            "DEFECTION": "DEFLECTION", "DEFELETION": "DEFLECTION", "CONTRAL": "CONTROL",
            "STATICT": "STATIC", "HEIGTH": "HEIGHT", "LODE": "LOAD", "FORCR": "FORCE",
            "PRÜFKRAFT": "PRUEFKRAFT", "PRUFKRAFT": "PRUEFKRAFT"
        },
        "header_regex": [r"\bF\s*\(N\)", r"\bH\s*\(MM\)"]
    },

    # --- OCR服务配置 ---
    "ocr": { "max_long_side": 2200 },
    "ocr_service": {
        "url": os.environ.get('ocr_service_url', 'http://localhost:5001'),
        "timeout": int(os.environ.get('OCR_TIMEOUT', '30')),
        "max_retries": int(os.environ.get('OCR_MAX_RETRIES', '3')),
    },

    # ========== 文本分段配置 ==========
    "text_segmentation": {
        "method": "rules",  # 可选: "rules" | "llm" | "disabled"

        # 规则分段配置
        "rules": {
            "enabled": True,
            "exclude_sub_levels": True,  # 排除子级编号（如1.1、2.1）
        },

        # LLM分段配置
        "llm": {
            "enabled": False,  # 暂时禁用
            "use_coordinates": True,
            "fallback_to_rules": True,  # LLM失败时回退到规则
            "base_url": os.environ.get("LLM_BASE_URL", "http://localhost:8088/v1"),
            "model": os.environ.get("LLM_MODEL", "Qwen/Qwen3-8B-AWQ"),
            "temperature": 0,
        }
    },

}

if CONFIG['save_intermediate_results']:
    os.makedirs(CONFIG['output_dir'], exist_ok=True)
    logger.info(f"结果目录: {CONFIG['output_dir']}")


class ReadingOrderProcessor:
    """阅读顺序还原 - 纯基于位置排序，支持分栏"""

    def __init__(self, **kwargs):
        self.max_columns_to_test = kwargs.get('max_columns', 4)

    def process_detections(self, detections):
        text_detections = [d for d in detections if d['class_name'] in ['text', 'table']]
        if not text_detections:
            return {"has_inside": False, "all_blocks": [], "total_blocks": 0}

        inside_boxes = [d['bbox'] for d in detections if d['class_name'] == 'inside']
        if inside_boxes:
            inside_blocks, outside_blocks = [], []
            for block in text_detections:
                if self._is_inside_bbox(block['bbox'], inside_boxes[0]):
                    inside_blocks.append(block)
                else:
                    outside_blocks.append(block)

            ordered_inside = self._restore_reading_order(inside_blocks, "框内")
            ordered_outside = self._restore_reading_order(outside_blocks, "框外")
            all_ordered_blocks = ordered_inside + ordered_outside
        else:
            all_ordered_blocks = self._restore_reading_order(text_detections, "全部")

        return self._format_blocks_no_ocr(all_ordered_blocks)

    def _restore_reading_order(self, detections, group_name=""):
        from sklearn.cluster import KMeans
        from sklearn.metrics import silhouette_score

        if not detections:
            return []

        logger.info(f"\n======== 开始处理 {group_name} 组 ({len(detections)}个块) ========")
        x_centers = np.array([[(b['bbox'][0] + b['bbox'][2]) / 2] for b in detections])

        if len(detections) <= 2:
            logger.info("块数量少于等于2，按单栏处理")
            return sorted(detections, key=lambda b: (b['bbox'][1], b['bbox'][0]))

        best_k, best_score, best_kmeans = 1, -1, None
        max_k_to_try = min(self.max_columns_to_test, len(detections) - 1)

        logger.info("开始寻找最佳栏数...")
        for k in range(2, max_k_to_try + 1):
            try:
                kmeans = KMeans(n_clusters=k, random_state=0, n_init='auto').fit(x_centers)
                score = silhouette_score(x_centers, kmeans.labels_)
                logger.info(f"  测试 {k} 栏... 轮廓系数得分: {score:.4f}")
                if score > best_score:
                    best_score, best_k, best_kmeans = score, k, kmeans
            except Exception as e:
                logger.warning(f"  测试 {k} 栏失败: {e}")

        if best_score < 0.6:
            best_k = 1
        logger.info(f"==> 最终决定：最佳栏数为 {best_k} 栏")

        if best_k == 1:
            ordered = sorted(detections, key=lambda b: (b['bbox'][1], b['bbox'][0]))
        else:
            labels = best_kmeans.labels_
            sorted_cluster_indices = np.argsort(best_kmeans.cluster_centers_.flatten())
            from collections import defaultdict
            column_blocks = defaultdict(list)
            for i, label in enumerate(labels):
                column_blocks[label].append(detections[i])

            ordered = []
            for cluster_idx in sorted_cluster_indices:
                column_sorted = sorted(
                    column_blocks[cluster_idx],
                    key=lambda b: (round(b['bbox'][1] / 100) * 100, (b['bbox'][0] + b['bbox'][2]) / 2)
                )
                ordered.extend(column_sorted)

        logger.info(f"\n【{group_name} 组 - 最终排序】:")
        for i, det in enumerate(ordered):
            x1, y1, x2, y2 = det['bbox']
            logger.info(f"  顺序{i + 1}: {det['class_name']}, x={int((x1 + x2) / 2)}, y={int(y1)}")
        logger.info(f"======== {group_name} 组处理结束 ========\n")
        return ordered

    def _is_inside_bbox(self, block_bbox, inside_bbox):
        center_x = (block_bbox[0] + block_bbox[2]) / 2
        center_y = (block_bbox[1] + block_bbox[3]) / 2
        return (inside_bbox[0] <= center_x <= inside_bbox[2]) and \
            (inside_bbox[1] <= center_y <= inside_bbox[3])

    def _format_blocks_no_ocr(self, ordered_blocks):
        result_blocks = []
        for idx, block in enumerate(ordered_blocks, 1):
            result_blocks.append({
                'order': idx,
                'type': block['class_name'],
                'bbox': block['bbox'],
                'page': block.get('page', 1),
                'cropped_image': block['cropped_image'],
            })
        return {"all_blocks": result_blocks, "total_blocks": len(result_blocks)}


class KZSectionToolingService:
    def __init__(self):
        self.config = CONFIG
        self.font_loader = FontLoader(
            font_path=self.config["font_path"],
            font_size=self.config["font_size"]
        )
        self.font = self.font_loader.font
        if self.config["save_intermediate_results"]:
            os.makedirs(self.config['output_dir'], exist_ok=True)

        ocr_config = self.config.get("ocr_service", {})
        self.ocr_client = OCRClient(
            service_url=ocr_config.get("url", "http://localhost:5001"),
            timeout=ocr_config.get("timeout", 30),
            max_retries=ocr_config.get("max_retries", 3)
        )
        logger.info(f"OCR客户端初始化，服务地址: {self.ocr_client.service_url}")
        self._check_ocr_service_health()

        # ========== 修改：文本分段初始化 ==========
        seg_config = self.config.get("text_segmentation", {})
        self.segmentation_method = seg_config.get("method", "rules")

        logger.info(f"文本分段方法: {self.segmentation_method}")

        # 只在需要时初始化LLM
        llm_config = seg_config.get("llm", {})
        if self.segmentation_method == "llm" or llm_config.get("enabled", False):
            try:
                from web.service.tools.llm_segmenter import LLMSegmenter
                self.llm_segmenter = LLMSegmenter(
                    base_url=llm_config.get("base_url"),
                    model=llm_config.get("model")
                )
                logger.info("✓ LLM分段器已初始化")
            except Exception as e:
                logger.error(f"✗ LLM分段器初始化失败: {e}")
                self.llm_segmenter = None
                if self.segmentation_method == "llm":
                    logger.warning("→ LLM不可用，回退到规则分段")
                    self.segmentation_method = "rules"
        else:
            self.llm_segmenter = None
            logger.info("LLM分段功能已禁用")

    def _check_ocr_service_health(self):
        try:
            response = requests.get(f"{self.ocr_client.service_url}/health", timeout=5)
            if response.status_code == 200:
                logger.info(f"✓ OCR服务连接成功: {response.json()}")
            else:
                logger.warning(f"⚠️ OCR服务响应异常: {response.status_code}")
        except Exception as e:
            logger.error(f"✗ 无法连接OCR服务，主服务将继续运行但OCR功能可能不可用: {e}")

    @staticmethod
    def _normalize(s: str) -> str:
        res = []
        for ch in s:
            code = ord(ch)
            if code == 0x3000:
                code = 0x20
            elif 0xFF01 <= code <= 0xFF5E:
                code -= 0xFEE0
            res.append(chr(code))
        s = "".join(res).strip().upper()
        return " ".join(s.split())

    @staticmethod
    def _clean_ocr_text(text):
        """清洗OCR文本：只修复行首的序号格式，绝不误伤正文"""
        if not text: return ""

        # 1. 【安全优化】只修复行首的数字序号
        # 解释：
        # ^(\d+)   : 匹配行首的一串数字，并捕获为组1
        # [。．、] : 匹配错误的标点（句号、全角点、顿号）
        # \s*      : 匹配可能存在的空格
        # r'\1.'   : 替换为“原数字 + 半角点”
        text = re.sub(r'^(\d+)[。．、]\s*', r'\1.', text)

        # 2. 修复 "11" 误识为 "II" 或 "Ⅱ" (已有 startswith 保护，很安全)
        if text.startswith("II.") or text.startswith("Ⅱ.") or text.startswith("II。") or text.startswith("Ⅱ。"):
            # 只替换前两个字符
            text = "11" + text[2:]
            # 再次确保标点是半角点
            text = text.replace("。", ".").replace("．", ".")

        # 3. 修复罗马数字 I -> 1 (已有 startswith 保护)
        if text.startswith("I.") or text.startswith("Ⅰ."):
            text = "1" + text[1:]  # 只替换第一个字符
            text = text.replace("。", ".").replace("．", ".")

        return text



    def _call_ocr_service(self, pil_img: Image.Image, preserve_case: bool = False,
                          return_bbox: bool = False):
        """
        调用OCR服务识别图像

        Args:
            pil_img: PIL图像
            preserve_case: 是否保留大小写
            return_bbox: 是否返回坐标

        Returns:
            如果 return_bbox=True: [(text, confidence, bbox), ...]
            否则: [(text, confidence), ...]
        """
        try:
            if return_bbox:
                # 使用新方法获取坐标
                lines = self.ocr_client.ocr_image_with_bbox(
                    pil_img=pil_img,
                    max_long_side=self.config["ocr"].get("max_long_side", 2200),
                    apply_filter=True,
                    preserve_case=preserve_case
                )
            else:
                # 使用原方法（向后兼容）
                lines = self.ocr_client.ocr_image(
                    pil_img=pil_img,
                    max_long_side=self.config["ocr"].get("max_long_side", 2200),
                    apply_filter=True,
                    preserve_case=preserve_case
                )

            if not lines:
                logger.warning("OCR返回空结果")
            return lines
        except Exception as e:
            logger.error(f"OCR服务调用失败: {e}", exc_info=True)
            return []

    def _text_contains_any(self, text: str, candidates: list, thr=80) -> bool:
        for c in candidates:
            if fuzz.partial_ratio(text, self._normalize(c)) >= thr:
                return True
        return False

    def _is_control_table_by_rules(self, lines: list) -> bool:
        cfg = self.config["control_table"]
        full_text = " ".join([t for t, _ in lines])
        if self._text_contains_any(full_text, cfg["title_keywords"], thr=82): return True
        header_hits = [p for p in cfg["header_regex"] if re.search(p, full_text)]
        if len(header_hits) >= 2: return True
        if self._text_contains_any(full_text, cfg["group_a"], thr=78) and \
                self._text_contains_any(full_text, cfg["group_b"], thr=78): return True
        for a, b in cfg["german_pairs"]:
            if re.search(a, full_text) and re.search(b, full_text): return True
        return False

    def find_control_point_table(self, table_images: list):
        for idx, img in enumerate(table_images):
            try:
                lines = self._call_ocr_service(img)
                if lines and self._is_control_table_by_rules(lines):
                    logger.info(f"控制点表格命中：第 {idx + 1} 个 table")
                    return img
            except Exception as e:
                logger.warning(f"查找控制点表格时OCR失败（跳过本图）：{e}")
        return None

    def download_dmc_file(self, dmc_id, session_id, bucket=None):
        bucket = bucket or self.config["default_bucket"]
        download_url = dmc_id if is_url(dmc_id) else f"{dmc_url}/api/dmc/v2/file/{bucket}/preview/{dmc_id}"
        logger.info(f"下载URL: {download_url}")
        logger.info(f"使用bucket: {bucket}")  # 添加日志

        try:
            # 添加禁用代理
            response = requests.get(
                download_url,
                timeout=30
            )
            if response.status_code == 200:
                logger.info(f"文件下载成功, 大小: {len(response.content)} 字节")
                return response.content
            logger.error(f"文件下载失败, 状态码: {response.status_code}, 响应: {response.text}")
        except Exception as e:
            logger.error(f"下载文件时出错: {str(e)}")
        return None

    def pdf_to_images(self, pdf_bytes: bytes, max_pages: int = 5, dpi: int = 300):
        try:
            doc = fitz.open(stream=pdf_bytes, filetype="pdf")
            pages_to_convert = min(max_pages, doc.page_count)
            logger.info(f"PDF总页数: {doc.page_count}, 转换前 {pages_to_convert} 页")
            scale = dpi / 72.0
            matrix = fitz.Matrix(scale, scale)
            images = []
            for i in range(pages_to_convert):
                pix = doc.load_page(i).get_pixmap(matrix=matrix, alpha=False)
                im = Image.open(io.BytesIO(pix.tobytes("png")))
                im.load()
                images.append(im)
            doc.close()
            logger.info(f"成功转换 {len(images)} 页")
            return images
        except Exception as e:
            logger.error(f"PDF转换失败: {str(e)}", exc_info=True)
            return []

    def detect_all_components(self, images, session_id):
        """调用YOLO服务检测所有组件（解耦版：直接使用服务端返回的类别名称）"""
        all_detections = []
        MAX_INFERENCE_SIZE = 4096

        for page_idx, image in enumerate(images, start=1):
            logger.info(f"处理第 {page_idx}/{len(images)} 页...")

            # --- 图片预处理逻辑 (Resize) ---
            orig_w, orig_h = image.size
            scale_factor = 1.0
            img_to_send = image

            if max(orig_w, orig_h) > MAX_INFERENCE_SIZE:
                scale_factor = MAX_INFERENCE_SIZE / max(orig_w, orig_h)
                new_w = int(orig_w * scale_factor)
                new_h = int(orig_h * scale_factor)
                img_to_send = image.resize((new_w, new_h), Image.BICUBIC)
                logger.info(f"图片过大，自动缩小: {orig_w}x{orig_h} -> {new_w}x{new_h} (缩放: {scale_factor:.4f})")

            try:
                buf = io.BytesIO()
                img_to_send.save(buf, format='JPEG', quality=95)
                buf.seek(0)

                res = requests.post(yolo_url, files={'file': ('image.jpg', buf, 'image/jpeg')})
                results = res.json()
                # logger.debug(f"YOLO服务返回结果: {results}")

                if 'cls' in results:
                    # [解耦关键点] 获取类别名称列表
                    # 优先使用服务端返回的 'names'，如果没有则回退到 'cls' ID
                    names_list = results.get('names')
                    if not names_list:
                        logger.warning("服务端未返回 'names' 字段，将使用 ID 作为类别名！请更新服务端代码。")
                        names_list = [str(c) for c in results['cls']]

                    for cls_, conf, xyxy, class_name in zip(results['cls'], results['conf'], results['xyxy'],
                                                            names_list):

                        # [解耦关键点] 直接使用服务端给的名字
                        # class_name = cls_name_str (已经从 zip 中获取)

                        # 阈值过滤 (需要确保 config['class_thresholds'] 里有对应的 key)
                        # 如果没有配置特定阈值，使用默认阈值
                        threshold = self.config["class_thresholds"].get(class_name, self.config["conf_threshold"])
                        if conf < threshold:
                            continue

                        # --- 坐标还原逻辑 ---
                        raw_x1, raw_y1, raw_x2, raw_y2 = xyxy
                        if scale_factor != 1.0:
                            raw_x1 /= scale_factor
                            raw_y1 /= scale_factor
                            raw_x2 /= scale_factor
                            raw_y2 /= scale_factor

                        x1, y1, x2, y2 = int(raw_x1), int(raw_y1), int(raw_x2), int(raw_y2)


                        detection = {
                            "class_name": class_name,  # 这里存的是真正的名字 (例如 'inside')
                            "confidence": conf,
                            "page": page_idx,
                            "bbox": [x1, y1, x2, y2],
                            "cropped_image": image.crop((x1, y1, x2, y2))
                        }
                        all_detections.append(detection)
                        logger.info(f"第 {page_idx} 页检测到 {class_name}, 置信度: {conf:.4f}")

            except Exception as e:
                logger.error(f"处理第 {page_idx} 页时出错: {e}", exc_info=True)

        return all_detections

    def _is_inside_any_box(self, bbox, inside_boxes):
        x1, y1, x2, y2 = bbox
        center_x, center_y = (x1 + x2) / 2, (y1 + y2) / 2
        for ix1, iy1, ix2, iy2 in inside_boxes:
            if ix1 <= center_x <= ix2 and iy1 <= center_y <= iy2:
                return True
        return False

    def _process_pdf_common(self, pdf_content, session_id, bucket, token):
        # 在这里加个判断
        if pdf_content[:4] == b'%PDF':
            # PDF流程
            images = self.pdf_to_images(pdf_content, self.config['max_pages'])
        else:
            # 图片流程
            img = Image.open(io.BytesIO(pdf_content))
            if img.mode != 'RGB':
                img = img.convert('RGB')
            images = [img]
        # images = self.pdf_to_images(pdf_content, self.config['max_pages'])
        if not images: return {"success": False, "message": "PDF转换图像失败"}

        detections = self.detect_all_components(images, session_id)
        if not detections: return {"success": False, "message": "未检测到任何组件"}

        # 1. 识别inside和outside区域
        inside_boxes = [d['bbox'] for d in detections if d['class_name'] == 'inside']
        for det in detections:
            if det['class_name'] != 'inside':
                det['is_outside'] = bool(inside_boxes and not self._is_inside_any_box(det['bbox'], inside_boxes))
                if det['is_outside']:
                    det['original_category'] = det['class_name']
        logger.info(f"Inside/Outside区域识别完成")

        # 2. 阅读顺序还原
        reading_order_processor = ReadingOrderProcessor(max_columns=4)
        reading_order_result = self._enhanced_process_detections(reading_order_processor, detections)
        logger.info(f"阅读顺序处理完成，共 {reading_order_result['total_blocks']} 个块")

        # 3. 文字分段
        reading_order_result = self._apply_text_segmentation(reading_order_result)

        # 4. 按新格式组织图像
        grouped_images = self._group_images_with_reading_order(detections, reading_order_result)

        # 5. 识别控制点表格
        grouped_images = self.attach_control_table_category_with_order(grouped_images)

        # 6. 可视化阅读顺序
        page_visualizations = []
        # 获取可视化子选项
        vis_opts = self.config.get("visualization_options", {})
        # 只要开启了“画所有框”或者“画阅读顺序”其中之一，就应该执行画图逻辑
        should_visualize = vis_opts.get("draw_all_detections") or vis_opts.get("draw_reading_order")

        if should_visualize:
            logger.info("可视化选项已开启，准备生成结果图...")
            for idx, image in enumerate(images, start=1):
                vis_url = self.generate_visualization_image(image, detections, reading_order_result, session_id,
                                                            idx)
                if vis_url:
                    page_visualizations.append({
                        "page": idx,
                        "image_url": vis_url
                    })
                    logger.info(f"Page {idx} 可视化URL: {vis_url}")

        # 7. 调用下游接口
        kz_response = self.call_kz_recognize_with_order(grouped_images, bucket, token)
        kz_response["session_id"] = session_id
        kz_response["visualizations"] = page_visualizations
        return kz_response

    def _enhanced_process_detections(self, reading_order_processor, detections):
        inside_detections = [d for d in detections if d['class_name'] in ['text', 'table'] and not d.get('is_outside')]
        outside_detections = [d for d in detections if d['class_name'] in ['text', 'table'] and d.get('is_outside')]

        inside_result = reading_order_processor.process_detections(
            inside_detections + [d for d in detections if d['class_name'] == 'inside'])
        for idx, block in enumerate(inside_result['all_blocks'], 1):
            block['inside_order'] = idx

        outside_result = reading_order_processor.process_detections(outside_detections)
        for idx, block in enumerate(outside_result['all_blocks'], 1):
            block['outside_order'] = idx
            block['is_outside'] = True
            block['original_category'] = block['type']

        all_blocks = inside_result['all_blocks'] + outside_result['all_blocks']
        return {'has_inside': bool(inside_result['all_blocks']), 'inside_blocks': inside_result['all_blocks'],
                'outside_blocks': outside_result['all_blocks'], 'all_blocks': all_blocks,
                'total_blocks': len(all_blocks)}

    def _apply_text_segmentation(self, reading_order_result):
        """应用文字分段并重新编号 - inside和outside独立编号"""
        logger.info("开始文字分段...")

        # 分别处理inside区域的分段和重新编号
        inside_blocks = self._segment_and_renumber_blocks(
            reading_order_result['inside_blocks'], 'inside')

        # 分别处理outside区域的分段和重新编号
        outside_blocks = self._segment_and_renumber_blocks(
            reading_order_result['outside_blocks'], 'outside')

        # 合并（但不重新编号）
        all_blocks = inside_blocks + outside_blocks

        reading_order_result.update({
            'inside_blocks': inside_blocks,
            'outside_blocks': outside_blocks,
            'all_blocks': all_blocks,
            'total_blocks': len(all_blocks)
        })

        # 记录分段信息
        logger.info(f"分段完成:")
        logger.info(f"  Inside区域: {len(inside_blocks)}个块")
        for block in inside_blocks:
            logger.info(f"    顺序{block['final_order']}: {block['type']}")

        logger.info(f"  Outside区域: {len(outside_blocks)}个块")
        for block in outside_blocks:
            logger.info(f"    顺序{block['final_order']}: {block['type']}")

        return reading_order_result

    def _segment_and_renumber_blocks(self, blocks, region_type):
        """对块进行分段并在区域内重新编号"""
        expanded_blocks = []

        # 第一步：展开分段
        for block in blocks:
            if block['type'] == 'text':
                # 对文本块进行分段
                split_blocks = self._split_text_block_by_numbering(block)

                for idx, split_block in enumerate(split_blocks, 1):
                    # 保留原始信息
                    split_block['original_order'] = block.get('order', 0)
                    split_block['segment_index'] = idx
                    split_block['total_segments'] = len(split_blocks)
                    split_block['is_split'] = len(split_blocks) > 1

                    if region_type == 'outside':
                        split_block['is_outside'] = True
                        split_block['original_category'] = block.get('original_category')

                    expanded_blocks.append(split_block)
            else:
                # 非文本块保持不变
                block['original_order'] = block.get('order', 0)
                block['is_split'] = False

                if region_type == 'outside':
                    block['is_outside'] = True

                expanded_blocks.append(block)

        # 第二步：在区域内重新编号
        for idx, block in enumerate(expanded_blocks, 1):
            block['final_order'] = idx  # 区域内的最终顺序

            # 构建显示文本
            if block.get('is_split'):
                # 分段的文本：显示原顺序和段号
                block['order_display'] = f"{block['original_order']}-{block['segment_index']}"
            else:
                # 非分段：直接显示最终顺序
                block['order_display'] = str(idx)

        return expanded_blocks

    def _split_text_block_by_numbering(self, block):
        """按编号模式拆分文本块 - 配置化分段"""

        if 'cropped_image' not in block:
            logger.debug("文本块缺少cropped_image，跳过分段")
            block['ocr_text'] = ''
            block['is_split'] = False
            return [block]

        try:
            logger.info(f"========== 文本块分段开始 ==========")
            logger.info(f"分段方法: {self.segmentation_method}")

            # ========== 根据配置选择分段方法 ==========
            if self.segmentation_method == "disabled":
                return self._no_segmentation(block)
            elif self.segmentation_method == "llm":
                return self._llm_segmentation(block)
            else:  # "rules" 或其他默认都用规则
                return self._rule_segmentation(block)

        except Exception as e:
            logger.error(f"文本块拆分失败: {e}", exc_info=True)
            block['ocr_text'] = ''
            block['is_split'] = False
            return [block]

    def _no_segmentation(self, block):
        """不分段，直接返回原文"""
        ocr_result = self._call_ocr_service(
            block['cropped_image'],
            preserve_case=True,
            return_bbox=False
        )

        full_text = '\n'.join([text for text, _ in ocr_result]) if ocr_result else ''
        block['ocr_text'] = full_text
        block['is_split'] = False
        block['segmentation_method'] = 'none'
        logger.info("→ 分段已禁用")
        return [block]

    def _llm_segmentation(self, block):
        """LLM分段"""

        if not self.llm_segmenter:
            logger.warning("LLM分段器未初始化，回退到规则分段")
            return self._rule_segmentation(block)

        # 获取OCR结果（带坐标）
        seg_config = self.config.get("text_segmentation", {})
        llm_config = seg_config.get("llm", {})
        use_coords = llm_config.get("use_coordinates", True)

        ocr_result = self._call_ocr_service(
            block['cropped_image'],
            preserve_case=True,
            return_bbox=use_coords
        )

        if not ocr_result:
            block['ocr_text'] = ''
            block['is_split'] = False
            return [block]

        logger.info(f"OCR返回: {len(ocr_result)}行，使用坐标={use_coords}")

        try:
            logger.info("→ 使用LLM进行语义分段...")
            segmented_text = self.llm_segmenter.split_with_coords(ocr_result)
            segments = [s.strip() for s in segmented_text.split('\n\n') if s.strip()]

            logger.info(f"✓ LLM分段完成: {len(ocr_result)}行 → {len(segments)}段")

            if len(segments) <= 1:
                block['ocr_text'] = segments[0] if segments else segmented_text
                block['is_split'] = False
                block['segmentation_method'] = 'llm'
                return [block]
            else:
                return self._build_split_blocks_from_text(block, segments, 'llm')

        except Exception as e:
            logger.error(f"✗ LLM分段失败: {e}")

            if llm_config.get("fallback_to_rules", True):
                logger.info("→ 回退到规则分段...")
                return self._rule_segmentation(block)
            else:
                full_text = '\n'.join([item[0] for item in ocr_result])
                block['ocr_text'] = full_text
                block['is_split'] = False
                return [block]

    def _rule_segmentation(self, block):
        """规则分段：优先序号，其次行间距"""
        # 1. 获取带坐标的OCR结果 (preserve_case=True 保留格式)
        ocr_result = self.ocr_client.ocr_image_with_bbox(
            block['cropped_image'],
            max_long_side=self.config["ocr"].get("max_long_side", 2200),
            apply_filter=True,
            preserve_case=True
        )

        if not ocr_result:
            block['ocr_text'] = ''
            block['is_split'] = False
            return [block]

        logger.info(f"OCR返回: {len(ocr_result)}行 (含坐标)")

        # [关键修改]：在分段前，先清洗每一行的文本！
        # ocr_result 结构是 [(text, conf, bbox), ...]
        cleaned_ocr_result = []
        for item in ocr_result:
            original_text = item[0]
            # 调用清洗函数
            cleaned_text = self._clean_ocr_text(original_text)

            # 重新组装 (text, conf, bbox)，保留原始坐标和置信度
            # 注意：这里我们替换了 text，这会直接影响后续的正则匹配和最终输出
            new_item = (cleaned_text, item[1], item[2] if len(item) > 2 else None)
            cleaned_ocr_result.append(new_item)

            if original_text != cleaned_text:
                logger.info(f"清洗文本: '{original_text[:20]}...' -> '{cleaned_text[:20]}...'")

        # 使用清洗后的结果继续
        ocr_result = cleaned_ocr_result

        # 2. 策略一：序号正则分段
        segments = self._apply_numbering_rules(ocr_result)
        method_used = 'rules_regex'

        # 3. 策略二：行间距兜底 (如果正则没分出来且行数>1)
        if len(segments) <= 1 and len(ocr_result) > 1:
            logger.info("→ 正则未发现分段，尝试基于【行间距】分析...")
            coord_segments = self._apply_coordinate_rules(ocr_result)

            if len(coord_segments) > 1:
                segments = coord_segments
                method_used = 'rules_layout'
                logger.info(f"✓ 行间距分析生效: 拆分为 {len(segments)} 段")

        # 4. 构建结果
        if len(segments) <= 1:
            # 这里的 item[0] 写法是安全的
            full_text = '\n'.join([item[0] for item in ocr_result])
            block['ocr_text'] = full_text
            block['is_split'] = False
            block['segmentation_method'] = method_used
            return [block]
        else:
            # 调用修复后的构建函数
            return self._build_split_blocks_from_segments(block, segments, method_used)

    def _apply_coordinate_rules(self, ocr_lines):
        """基于行间距进行分段"""
        if not ocr_lines or len(ocr_lines) < 2:
            return [ocr_lines]

        # 过滤无效数据并排序
        valid_lines = [line for line in ocr_lines if line[2]]
        if not valid_lines: return [ocr_lines]
        sorted_lines = sorted(valid_lines, key=lambda x: x[2][0][1])

        # 计算平均行高
        heights = [abs(line[2][3][1] - line[2][0][1]) for line in sorted_lines]
        if not heights: return [ocr_lines]
        avg_height = sum(heights) / len(heights)

        # 阈值：间距 > 0.8倍行高
        split_threshold = avg_height * 0.8

        segments = []
        current_segment = [sorted_lines[0]]

        for i in range(1, len(sorted_lines)):
            prev = sorted_lines[i - 1]
            curr = sorted_lines[i]
            # 计算间距: 当前行顶 - 上一行底
            prev_bottom = (prev[2][3][1] + prev[2][2][1]) / 2
            curr_top = (curr[2][0][1] + curr[2][1][1]) / 2
            gap = curr_top - prev_bottom

            if gap > split_threshold:
                segments.append(current_segment)
                current_segment = []

            current_segment.append(curr)

        if current_segment:
            segments.append(current_segment)
        return segments

    def _apply_numbering_rules(self, text_lines):
        """应用编号规则进行分段（增强兼容性）"""

        # 获取配置是否排除子层级 (如 1.1, 2.1)
        exclude_sub = self.config.get("text_segmentation", {}).get("rules", {}).get("exclude_sub_levels", True)

        numbering_patterns = []

        # 1. 数字 + 点/顿号 (兼容全角点 ． 和空格)
        # 解释: ^\d+ 匹配数字
        # \s* 允许数字后有空格
        # [\.．、] 匹配半角点、全角点、顿号
        if exclude_sub:
            # (?!\d) 排除 1.1 这种情况，只匹配 1. 后面不是数字的情况
            numbering_patterns.append(r'^\d+\s*[\.．、]\s*(?!\d)')
        else:
            numbering_patterns.append(r'^\d+\s*[\.．、]')

        # 2. 中文数字 (一、二、...)
        numbering_patterns.append(r'^[一二三四五六七八九十]+\s*[、\.．]')

        # 3. 章节 (第一条、Section 1)
        numbering_patterns.append(r'^第[一二三四五六七八九十\d]+[条章节]')

        # 4. 特殊符号 (V1., (1))
        numbering_patterns.append(r'^V\d+\s*[\.．、]')
        numbering_patterns.append(r'^[①②③④⑤⑥⑦⑧⑨⑩]')

        # 5. 字母 (A., A、)
        numbering_patterns.append(r'^[A-Z]\s*[\.．](?!\d)')  # 避免匹配 A.1
        numbering_patterns.append(r'^[A-Z]\s*、')

        compiled_patterns = [re.compile(p) for p in numbering_patterns]

        segments = []
        current_segment = []

        for item in text_lines:
            line_text = item[0]
            # 去除首尾空白进行匹配，但内容保留原样
            line_stripped = line_text.strip()

            matched = False
            for p in compiled_patterns:
                if p.match(line_stripped):
                    matched = True
                    break

            if matched:
                logger.debug(f"✓ 匹配分段序号: '{line_stripped[:15]}...'")
                # 如果当前段落有内容，先保存
                if current_segment:
                    segments.append(current_segment)
                # 开启新段落
                current_segment = [item]
            else:
                # 续接当前段落
                current_segment.append(item)

        # 保存最后一段
        if current_segment:
            segments.append(current_segment)

        return segments


    def _build_split_blocks_from_segments(self, block, segments, method):
        """从segments构建split_blocks"""
        split_blocks = []
        for seg_idx, segment_lines in enumerate(segments, 1):
            segment_text = '\n'.join([str(item[0]) for item in segment_lines])

            new_block = block.copy()
            new_block.update({
                'ocr_text': segment_text,
                'segment_index': seg_idx,
                'is_split': True,
                'total_segments': len(segments),
                'original_bbox': block['bbox'],
                'segmentation_method': method
            })
            split_blocks.append(new_block)
        return split_blocks

    def _build_split_blocks_from_text(self, block, text_segments, method):
        """从文本列表构建split_blocks"""
        split_blocks = []
        for seg_idx, segment_text in enumerate(text_segments, 1):
            new_block = block.copy()
            new_block.update({
                'ocr_text': segment_text,
                'segment_index': seg_idx,
                'is_split': True,
                'total_segments': len(text_segments),
                'original_bbox': block['bbox'],
                'segmentation_method': method
            })
            split_blocks.append(new_block)
        return split_blocks

    def _group_images_with_reading_order(self, detections, reading_order_result):
        """按阅读顺序分组图像 - 支持所有检测类型（优化版）"""
        logger.info("开始按阅读顺序分组图像...")

        # 初始化所有类别
        grouped_images = {k: [] for k in self.config["category_map"].values()}
        grouped_images['outside'] = []

        # 构建bbox到块的映射
        blocks_by_bbox = {}
        for block in reading_order_result['all_blocks']:
            bbox = tuple(block.get('original_bbox', block['bbox']))
            if bbox not in blocks_by_bbox:
                blocks_by_bbox[bbox] = []
            blocks_by_bbox[bbox].append(block)

        # 一次遍历处理所有检测
        for det in detections:
            class_name = det['class_name']

            # 跳过inside框（不是实际内容）
            if class_name == 'inside':
                continue

            cropped_image = det['cropped_image']
            bbox_key = tuple(det['bbox'])
            downstream_category = self.config["category_map"].get(class_name, class_name)

            # 处理有阅读顺序的text和table
            if class_name in ['text', 'table'] and bbox_key in blocks_by_bbox:
                matched_blocks = blocks_by_bbox[bbox_key]
                final_order = matched_blocks[0].get('final_order', 0)
                order_display = matched_blocks[0].get('order_display', str(final_order))

                if det.get('is_outside'):
                    # outside区域
                    segment_info = self._build_segment_info(matched_blocks)
                    segment_info['original_category'] = det.get('original_category', class_name)
                    grouped_images['outside'].append((cropped_image, final_order, segment_info, order_display))
                else:
                    # inside区域
                    if class_name == 'text':
                        segment_info = self._build_segment_info(matched_blocks)
                        grouped_images['text'].append((cropped_image, final_order, segment_info, order_display))
                    elif class_name == 'table':
                        grouped_images['table'].append((cropped_image, final_order, order_display))

            # 处理没有阅读顺序的类型
            elif class_name in ['text', 'table']:
                # text/table未匹配到阅读顺序（罕见）
                if downstream_category in grouped_images:
                    grouped_images[downstream_category].append(cropped_image)
                    logger.warning(f"发现未匹配阅读顺序的{class_name}，直接加入")

            # 处理其他类型（poumian, gongzhuang等）
            else:
                if downstream_category in grouped_images:
                    grouped_images[downstream_category].append(cropped_image)
                    logger.debug(f"添加{class_name}到{downstream_category}类别")

        # 对需要排序的类别进行排序
        for category in ['text', 'table', 'outside']:
            if grouped_images[category]:
                grouped_images[category].sort(key=lambda x: x[1] if isinstance(x, tuple) and len(x) > 1 else 0)
                logger.info(f"{category}类别完成: {len(grouped_images[category])}个图像")

                # 输出排序信息（简化）
                for item in grouped_images[category]:
                    order_display = item[3] if isinstance(item, tuple) and len(item) > 3 else \
                        (item[2] if isinstance(item, tuple) and len(item) > 2 else "未知顺序")
                    logger.debug(f"  {order_display}")

        # 统计其他类别
        other_categories = ['poumian', 'gongzhuang', 'hengpou', 'kezi', 'keziw',
                            'quxian', 'quxian_s', 'tuyou', 'strength', 'other_zhuangzhi', 'unknown']

        for category in other_categories:
            if category in grouped_images and grouped_images[category]:
                logger.info(f"{category}类别: {len(grouped_images[category])}个图像")

        return grouped_images


    def _build_segment_info(self, blocks):
        """
        构建分段信息

        Args:
            blocks: 块列表

        Returns:
            包含分段信息的字典
        """
        segment_info = {
            'is_split': len(blocks) > 1,
            'total_segments': len(blocks),
            'segments': []
        }

        # 按segment_index排序（如果有）
        sorted_blocks = sorted(blocks, key=lambda b: b.get('segment_index', 1))

        for block in sorted_blocks:
            segment_info['segments'].append({
                'segment_index': block.get('segment_index', 1),
                'text': block.get('ocr_text', ''),
                'type': block.get('type', 'text'),
                'final_order': block.get('final_order'),
                'order_display': block.get('order_display', '')
            })

        return segment_info

    def generate_visualization_image(self, image, detections, reading_order_result, session_id, page_idx=1):
        """
        可视化完整结果 (优化版：纯本地绘制，支持半透明填充和自适应大小)
        """
        from PIL import ImageDraw, ImageFont, ImageColor

        vis_options = self.config.get("visualization_options", {})
        draw_all = vis_options.get("draw_all_detections", True)
        draw_order = vis_options.get("draw_reading_order", True)

        if not (draw_all or draw_order):
            return None

        # 1. 准备画布（创建一个用于绘制半透明层的图层）
        # 必须转换为 RGBA 才能做透明效果
        vis_image = image.convert("RGBA")
        overlay = Image.new("RGBA", vis_image.size, (255, 255, 255, 0))
        draw = ImageDraw.Draw(overlay)

        # 2. 动态计算视觉参数 (根据图片尺寸自适应)
        img_w, img_h = vis_image.size
        min_dim = min(img_w, img_h)
        # 基准：2000px宽的图，线宽5，字号40
        scale_ratio = max(1, min_dim / 2000)

        line_width = int(5 * scale_ratio)
        font_size = int(40 * scale_ratio)

        try:
            # 尝试加载支持中文的字体，否则回退
            font = ImageFont.truetype(self.config["font_path"], font_size)
        except:
            font = ImageFont.load_default()

        # 3. 绘制所有检测框 (Section, Tooling, Table 等)
        if draw_all:
            page_detections = [det for det in detections if det.get('page', 1) == page_idx]
            for det in page_detections:
                cls_name = det['class_name']
                # 跳过 inside/text/table，因为后面阅读顺序会画，避免重叠杂乱
                # 如果你想全都画，把这个 if 去掉即可
                if cls_name in ['inside', 'text', 'table']:
                    continue

                color = self.config['box_colors'].get(cls_name, '#00FF00')
                self._draw_box_with_label(
                    draw, det['bbox'], cls_name, color,
                    font, line_width, fill_opacity=30
                )

        # 4. 绘制阅读顺序 (Text/Table)
        if draw_order:
            color_schemes = vis_options.get("color_schemes", {})

            # 分别处理 Inside 和 Outside
            groups = [
                ('inside_blocks', 'IN', color_schemes.get('inside', {})),
                ('outside_blocks', 'OUT', color_schemes.get('outside', {}))
            ]

            for group_key, prefix, scheme in groups:
                blocks = reading_order_result.get(group_key, [])
                if not blocks: continue

                # 合并分段块 (避免一段话被画成好几个碎框)
                merged_blocks = self._merge_split_blocks(blocks)

                # 对合并后的块进行排序绘制
                # 这里我们需要重新拿回 final_order 来显示
                for bbox_tuple, block_list in merged_blocks.items():
                    first_block = block_list[0]
                    b_type = first_block['type']

                    # 确定颜色
                    color = scheme.get(b_type, '#FFFF00')
                    if b_type == 'table': color = '#008000'  # 表格给个特殊色

                    # 确定标签文本
                    # 优先显示 order_display (如 "1", "2-1")
                    label_text = first_block.get('order_display', '')
                    if not label_text:
                        # 回退逻辑
                        order_key = 'inside_order' if prefix == 'IN' else 'outside_order'
                        idx = first_block.get(order_key, '?')
                        label_text = f"{prefix}-{idx}"

                    # 绘制
                    self._draw_box_with_label(
                        draw, bbox_tuple, label_text, color,
                        font, line_width, fill_opacity=60  # 阅读顺序的框颜色深一点
                    )

        # 5. 合并图层
        vis_image = Image.alpha_composite(vis_image, overlay)
        vis_image = vis_image.convert("RGB")  # 转回 RGB 方便保存

        # 6. 保存结果
        try:
            temp_filename = f"vis_{session_id}_page{page_idx}.jpg"
            temp_path = os.path.join(self.config.get('output_dir', 'temp/results'), temp_filename)
            os.makedirs(os.path.dirname(temp_path), exist_ok=True)
            vis_image.save(temp_path, quality=85)
            logger.info(f"可视化图像已本地生成: {temp_path}")
            return temp_path
        except Exception as e:
            logger.error(f"保存可视化图像失败: {e}")
            return None

    def _draw_box_with_label(self, draw, bbox, text, color_hex, font, width, fill_opacity=40):
        """
        绘制带标签的半透明框 (增强版：自适应文字颜色 + 智能防出界)
        """
        from PIL import ImageColor

        # 1. 坐标与尺寸
        x1, y1, x2, y2 = map(int, bbox)
        try:
            img_w, img_h = draw.im.size
        except AttributeError:
            img_w, img_h = draw.im.getbbox()[2:]

        # 2. 颜色处理
        try:
            rgb = ImageColor.getrgb(color_hex)
        except:
            rgb = (255, 0, 0)  # 默认红

        # 计算亮度 (YIQ公式)，决定文字是用黑还是白
        # 亮度 > 128 则背景偏亮，字用黑色；否则字用白色
        brightness = (rgb[0] * 299 + rgb[1] * 587 + rgb[2] * 114) / 1000
        text_color = (0, 0, 0, 255) if brightness > 128 else (255, 255, 255, 255)

        fill_color = (*rgb, fill_opacity)  # 半透明填充
        outline_color = (*rgb, 255)  # 实线边框

        # 3. 绘制矩形（带填充）
        draw.rectangle([x1, y1, x2, y2], outline=outline_color, fill=fill_color, width=width)

        # 4. 绘制标签
        if text:
            text_str = str(text)
            # 计算文字大小
            left, top, right, bottom = draw.textbbox((0, 0), text_str, font=font)
            text_w = right - left
            text_h = bottom - top
            padding = int(width * 1.5)  # 内边距稍微大一点，好看

            # --- 智能计算标签位置 ---
            # 默认：放在框的左上角上方
            bg_x1 = x1
            bg_y1 = y1 - text_h - padding * 2

            # 检查上边界：如果上方空间不够，画在框内部
            if bg_y1 < 0:
                bg_y1 = y1

            # 检查右边界：如果标签太长超出了右边，让它向左移，靠右对齐
            bg_x2 = bg_x1 + text_w + padding * 2
            if bg_x2 > img_w:
                shift = bg_x2 - img_w
                bg_x1 -= shift
                bg_x2 -= shift

            # 检查左边界：如果向左移过头了，强制靠左 (虽然极少发生)
            if bg_x1 < 0:
                bg_x1 = 0
                bg_x2 = text_w + padding * 2

            bg_y2 = bg_y1 + text_h + padding * 2

            # 绘制标签背景（实心）
            draw.rectangle([bg_x1, bg_y1, bg_x2, bg_y2], fill=outline_color)

            # 绘制文字（使用计算好的反差色）
            draw.text((bg_x1 + padding, bg_y1 + padding), text_str, fill=text_color, font=font)

    def _merge_split_blocks(self, blocks):
        blocks_by_bbox = {}
        for block in blocks:
            bbox = tuple(block.get('original_bbox', block['bbox']))
            if bbox not in blocks_by_bbox: blocks_by_bbox[bbox] = []
            blocks_by_bbox[bbox].append(block)
        return blocks_by_bbox


    def post_process(self, session_id, dmc_id, bucket, token):
        pdf_content = self.download_dmc_file(dmc_id, session_id, bucket)
        if not pdf_content: return {"success": False, "message": "文件下载失败"}
        return self._process_pdf_common(pdf_content, session_id, bucket, token)

    def post_process_pdf(self, request):
        session_id = f"{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
        logger.info(f"开始处理请求: {session_id}")
        token, bucket = request.headers.get("token"), request.form.get("bucket", self.config["default_bucket"])
        if 'pdf_file' in request.files:
            pdf_file = request.files['pdf_file']
            if pdf_file.filename == '': return jsonify({"error": "未选择文件"}), 400
            pdf_content = pdf_file.read()
        else:
            return jsonify({"error": "请提供PDF文件"}), 400
        return jsonify(self._process_pdf_common(pdf_content, session_id, bucket, token)), 200

    def process_detection_request(self, request):
        session_id = f"{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
        logger.info(f"开始处理请求: {session_id}")
        request_data = request.get_json()
        dmc_id = request_data.get("dmc_id")
        bucket = request_data.get("bucket", self.config["default_bucket"])
        token = request.headers.get("token")

        logger.info(f"请求参数: dmc_id={dmc_id}, bucket={bucket}")  # 添加日志


        def generate_events():
            try:
                # 检查文件大小
                dmcutil = DmcUtil()
                file_size = self._get_file_size_with_retry(dmcutil, dmc_id, bucket)

                if file_size == -1:
                    yield self._format_sse_event(session_id, "failed",
                                                 {"failed_info": "服务端繁忙，多次调用无法获取文件大小"})
                    return
                elif file_size > kz_file_limit_size:
                    yield self._format_sse_event(session_id, "failed",
                                                 {"failed_info": "文件过大无法解析"})
                    return

                # 在子线程中处理（复用当前实例，不重新创建）
                process_complete = threading.Event()
                results = {}
                error_msg = None

                def process_pic_wrapper():
                    nonlocal results, error_msg
                    try:
                        logger.info(f"开始进行图纸内容识别")
                        results = self.post_process(session_id, dmc_id, bucket, token)  # 使用self
                        logger.info(f"图纸内容识别完成")
                    except Exception as e:
                        error_msg = str(e)
                        logger.error(f"图纸内容识别失败: {e}", exc_info=True)
                    finally:
                        process_complete.set()

                processing_thread = threading.Thread(target=process_pic_wrapper, daemon=True)
                processing_thread.start()

                # 发送心跳
                while not process_complete.is_set():
                    yield self._format_sse_event(session_id, "heartbeat", {})
                    process_complete.wait(kz_heartbeat_interval)

                if error_msg:
                    raise Exception(error_msg)

                processing_thread.join()
                yield self._format_sse_event(session_id, "message", results)
                yield self._format_sse_event(session_id, "SUCCESS", "所有解析结果已发送完成")

            except Exception as e:
                logger.error(f"处理请求失败: {e}", exc_info=True)
                yield self._format_sse_event(session_id, "failed", str(e))

        return Response(
            generate_events(),
            mimetype="text/event-stream",
            headers={"Cache-Control": "no-cache", "Connection": "keep-alive"}
        )

    def _get_file_size_with_retry(self, dmcutil, dmc_id, bucket, max_retries=3):
        """获取文件大小（带重试）"""
        from web.api.kz_api_zixuan.kz_tech_pdfparse.kz_dmc_service import DmcUtil as NewDmcUtil

        logger.info(f"尝试获取文件信息: dmc_id={dmc_id}, bucket={bucket}")

        # 使用新版本的DmcUtil
        try:
            new_dmcutil = NewDmcUtil()
            token = new_dmcutil.token
        except Exception as e:
            logger.error(f"初始化DmcUtil失败: {e}")
            return -1

        for retry in range(max_retries):
            try:
                response_fileinfo = new_dmcutil.get_file_info(token, dmc_id, bucket)
                response_data = response_fileinfo.json()

                logger.info(f"第{retry + 1}次获取文件信息，状态码: {response_fileinfo.status_code}")
                logger.debug(f"响应内容: {response_data}")

                if response_data.get("code") == 200:
                    file_size = response_data.get("data", {}).get("size", -1)
                    if file_size != -1:
                        logger.info(f"成功获取文件大小: {file_size} bytes")
                        return file_size
                else:
                    logger.warning(f"DMC返回错误: {response_data.get('message')}")
            except Exception as e:
                logger.warning(f"第{retry + 1}次获取文件大小失败: {e}")
                import traceback
                traceback.print_exc()

        logger.error(f"多次重试后仍无法获取文件大小")
        return -1

    def _format_sse_event(self, session_id, event_type, data):
        """格式化SSE事件"""
        data_str = json.dumps(data, ensure_ascii=False) if isinstance(data, dict) else str(data)
        return f"id: {session_id}\nevent: {event_type}\ndata: {data_str}\n\n"

    def attach_control_table_category_with_order(self, grouped_images):
        """识别并添加控制点表格"""
        cat_name = self.config["control_table"]["category_name"]
        if cat_name not in grouped_images:
            grouped_images[cat_name] = []

        tables = grouped_images.get("table", [])
        if not tables:
            return grouped_images

        # 提取表格图像（统一处理元组和直接图像）
        table_images = []
        for item in tables:
            if isinstance(item, tuple):
                table_images.append(item[0])  # 元组的第一个元素是图像
            elif isinstance(item, Image.Image):
                table_images.append(item)

        if table_images:
            hit_img = self.find_control_point_table(table_images)
            if hit_img:
                grouped_images[cat_name].append(hit_img)
                logger.info("找到控制点表格，已加入分组")

        return grouped_images

    def _get_text_content(self, img, seg_info):
        """获取文本内容 - 优先使用分段信息"""
        # 优先使用已有的OCR结果
        if seg_info and seg_info.get('segments'):
            texts = [seg['text'] for seg in seg_info['segments'] if seg.get('text')]
            if texts:
                logger.debug(f"从分段信息获取文本({len(texts)}段)")
                return '\n'.join(texts)

        # 否则重新OCR
        try:
            logger.debug("通过OCR服务重新识别文本")
            # 这里调用的是 _call_ocr_service，它默认如果不传 return_bbox=True，返回的是 2个元素
            lines = self._call_ocr_service(img)
            # 为了保险，这里也改为 item[0]
            return '\n'.join([item[0] for item in lines]) if lines else ''
        except Exception as e:
            logger.warning(f"OCR识别失败: {e}")
            return ''

    def call_kz_recognize_with_order(self, grouped_images, bucket, token):
        """调用下游接口 - 使用context统一格式，正确处理混合排序和分段"""
        try:
            # 准备传给下游的数据
            downstream_data = {
                'context': [],  # inside区域的文本和表格（混合排序）
                'outside': [],  # outside区域的内容（混合排序）
                'poumian': [],
                'gongzhuang': [],
                'hengpou': [],
                'kezi': [],
                'keziw': [],
                'quxian': [],
                'quxian_s': [],
                'tuyou': [],
                'strength': [],
                'other_zhuangzhi': []
            }

            # ========== 1. 处理inside区域：混合text和table，统一排序分段 ==========
            context_items = []

            # 收集所有text块
            for item in grouped_images.get('text', []):
                if isinstance(item, tuple) and len(item) >= 4:
                    img, original_order, seg_info, order_display = item
                    context_items.append({
                        'original_order': original_order,
                        'type': 'text',
                        'image': img,
                        'seg_info': seg_info
                    })

            # 收集所有table块
            for item in grouped_images.get('table', []):
                if isinstance(item, tuple) and len(item) >= 3:
                    img, original_order, order_display = item
                    context_items.append({
                        'original_order': original_order,
                        'type': 'table',
                        'image': img,
                        'seg_info': None
                    })

            # 按原始顺序排序
            context_items.sort(key=lambda x: x['original_order'])

            logger.info(f"Context原始顺序: {[(x['type'], x['original_order']) for x in context_items]}")

            # 展开分段并重新编号
            new_idx = 1
            for item in context_items:
                if item['type'] == 'text':
                    seg_info = item['seg_info']

                    # 检查是否有分段
                    if seg_info and seg_info.get('is_split') and seg_info.get('segments'):
                        segments = seg_info['segments']
                        logger.info(
                            f"Text(原顺序{item['original_order']})分成{len(segments)}段，占用idx {new_idx}-{new_idx + len(segments) - 1}")

                        # 每个分段单独添加
                        for segment in segments:
                            downstream_data['context'].append({
                                'idx': new_idx,
                                'type': 'text',
                                'content': segment.get('text', '')
                            })
                            new_idx += 1
                    else:
                        # 无分段，整体添加
                        logger.info(f"Text(原顺序{item['original_order']})无分段，占用idx {new_idx}")
                        ocr_text = self._get_text_content(item['image'], seg_info)
                        downstream_data['context'].append({
                            'idx': new_idx,
                            'type': 'text',
                            'content': ocr_text
                        })
                        new_idx += 1

                elif item['type'] == 'table':
                    # 表格不分段，直接添加
                    logger.info(f"Table(原顺序{item['original_order']})占用idx {new_idx}")
                    downstream_data['context'].append({
                        'idx': new_idx,
                        'type': 'table',
                        'content': item['image']
                    })
                    new_idx += 1

            # ========== 2. 处理outside区域：同样的混合排序逻辑 ==========
            outside_items = []

            for item in grouped_images.get('outside', []):
                if isinstance(item, tuple) and len(item) >= 4:
                    img, original_order, seg_info, order_display = item
                    original_type = seg_info.get('original_category', 'text')

                    outside_items.append({
                        'original_order': original_order,
                        'type': original_type,
                        'image': img,
                        'seg_info': seg_info
                    })

            # 按原始顺序排序
            outside_items.sort(key=lambda x: x['original_order'])

            # 展开分段并重新编号
            new_idx = 1
            for item in outside_items:
                if item['type'] == 'text':
                    seg_info = item['seg_info']

                    if seg_info and seg_info.get('is_split') and seg_info.get('segments'):
                        segments = seg_info['segments']
                        logger.info(f"Outside Text(原顺序{item['original_order']})分成{len(segments)}段")

                        for segment in segments:
                            downstream_data['outside'].append({
                                'idx': new_idx,
                                'type': 'text',
                                'content': segment.get('text', '')
                            })
                            new_idx += 1
                    else:
                        ocr_text = self._get_text_content(item['image'], seg_info)
                        downstream_data['outside'].append({
                            'idx': new_idx,
                            'type': 'text',
                            'content': ocr_text
                        })
                        new_idx += 1

                elif item['type'] == 'table':
                    downstream_data['outside'].append({
                        'idx': new_idx,
                        'type': 'table',
                        'content': item['image']
                    })
                    new_idx += 1

            # ========== 3. 处理其他检测类型（不变） ==========
            other_categories = [
                'poumian', 'gongzhuang', 'hengpou', 'kezi', 'keziw',
                'quxian', 'quxian_s', 'tuyou', 'strength', 'other_zhuangzhi'
            ]

            for category in other_categories:
                if category in grouped_images and grouped_images[category]:
                    for item in grouped_images[category]:
                        if isinstance(item, Image.Image):
                            downstream_data[category].append(item)
                        elif isinstance(item, tuple):
                            downstream_data[category].append(item[0])

            # 处理控制点表格
            if 'control_table' in grouped_images and grouped_images['control_table']:
                downstream_data['control_table'] = grouped_images['control_table'][0]

            # ========== 4. 统计和日志 ==========
            stats = {}
            for key, value in downstream_data.items():
                if key in ['context', 'outside']:
                    if value:
                        type_counts = {}
                        for item in value:
                            t = item.get('type', 'unknown')
                            type_counts[t] = type_counts.get(t, 0) + 1
                        stats[key] = f"共{len(value)}项({type_counts})"
                elif isinstance(value, list) and value:
                    stats[key] = len(value)

            logger.info(f"========== 调用下游接口数据统计 ==========")
            logger.info(f"统计: {stats}")

            # 显示context详情
            if downstream_data['context']:
                logger.info(f"Context详情（前10项）:")
                for item in downstream_data['context'][:10]:
                    content_preview = str(item.get('content', ''))[:50] if item['type'] == 'text' else '<Image>'
                    logger.info(f"  idx={item['idx']}, type={item['type']}, content={content_preview}")
                if len(downstream_data['context']) > 10:
                    logger.info(f"  ... 还有 {len(downstream_data['context']) - 10} 项")

            # 显示outside详情
            if downstream_data['outside']:
                logger.info(f"Outside详情（前5项）:")
                for item in downstream_data['outside'][:5]:
                    content_preview = str(item.get('content', ''))[:50] if item['type'] == 'text' else '<Image>'
                    logger.info(f"  idx={item['idx']}, type={item['type']}, content={content_preview}")

            # ========== 5. 调用下游接口 ==========
            from web.api.kz_tools_api import kz_recognize
            print(downstream_data)
            result = kz_recognize(downstream_data, bucket, token)

            return result

        except Exception as e:
            logger.error(f"调用下游接口失败: {str(e)}", exc_info=True)
            return {"error": f"调用下游接口失败: {str(e)}"}