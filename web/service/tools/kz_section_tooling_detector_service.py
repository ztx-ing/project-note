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
from web.util.image_util import draw_detections
from config import dmc_username, dmc_pwdhash, dmc_url, yolo_url, kz_file_limit_size, kz_heartbeat_interval
from web.util.dmc_util import DmcUtil
from web.util.gpt4o_pics import is_url
from web.util.log_setting import setup_logging

logger = setup_logging()

# 全局配置
CONFIG = {
    # ... 其他配置保持不变 ...
    "margin_ratio": 0.05,
    "output_dir": "temp/results",
    "max_pages": 5,
    "default_bucket": "KSC",
    "font_path": "arial.ttf",
    "font_size": 24,
    "class_names": {
        0: "section", 1: "tooling", 2: "table", 3: "text", 4: "kezi",
        5: "keziw", 6: "quxian", 7: "tuyou", 8: "other_zhuangzhi",
        9: "unknown", 10: "inside", 11: "hengpou", 12: "strength", 13: "quxian_s",
    },
    "box_colors": {
        "section": "#FF0000", "tooling": "#0000FF", "table": "#008000", "text": "#FFFF00",
        "kezi": "#00FFFF", "keziw": "#FF00FF", "quxian": "#A52A2A", "tuyou": "#FFC0CB",
        "other_zhuangzhi": "#808080", "unknown": "#FFA500", "inside": "#800080",
        "hengpou": "#008080", "strength": "FFC0CB", "quxian_s": "FFA500"
    },
    "category_map": {
        "section": "poumian", "tooling": "gongzhuang", "table": "table", "text": "text",
        "kezi": "kezi", "keziw": "keziw", "quxian": "quxian", "tuyou": "tuyou",
        "other_zhuangzhi": "other_zhuangzhi", "unknown": "unknown", "inside": "inside",
        "hengpou": "hengpou", "strength": "strength", "quxian_s": "quxian_s"
    },
    "class_thresholds": {
        "section": 0.6, "tooling": 0.6, "table": 0.25, "text": 0.25,
        "kezi": 0.25, "keziw": 0.25, "quxian": 0.25, "tuyou": 0.25,
        "other_zhuangzhi": 0.25, 'unknown': 0.25, 'inside': 0.25,
        'hengpou': 0.25, "strength": 0.25, "quxian_s": 0.25,
    },
    "conf_threshold": 0.25,
    "save_intermediate_results": False,
    "visualize_reading_order": True,
    "visualization_options": {
        "draw_all_detections": False,
        "draw_reading_order": False,
        "color_schemes": {
            "inside": {"text": "#0000FF", "table": "#00FFFF"},
            "outside": {"text": "#FF0000", "table": "#00FF00"}
        }
    },
    "use_onnx_model": False,
    "torch_model_path": "app/llm/tools/torch_yolo/best.pt",
    "onnx_model_path": "app/llm/tools/onnx_yolo/best.onnx",
    "ocr": {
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
            "DEFECTION": "DEFLECTION", "DEFELETION": "DEFLECTION", "CONTRAL": "CONTROL",
            "STATICT": "STATIC", "HEIGTH": "HEIGHT", "LODE": "LOAD", "FORCR": "FORCE",
            "PRÜFKRAFT": "PRUEFKRAFT", "PRUFKRAFT": "PRUEFKRAFT"
        },
        "header_regex": [
            r"\bF\s*\(N\)", r"\bH\s*\(MM\)"
        ]
    },
    # OCR服务配置
    "ocr_service": {
        "url": os.environ.get('OCR_SERVICE_URL', 'http://localhost:5001'),
        "timeout": int(os.environ.get('OCR_TIMEOUT', '30')),
        "max_retries": int(os.environ.get('OCR_MAX_RETRIES', '3')),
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

    def _ocr_image(self, pil_img: Image.Image):
        try:
            lines = self.ocr_client.ocr_image(
                pil_img=pil_img,
                max_long_side=self.config["ocr"].get("max_long_side", 2200),
                apply_filter=True
            )
            if not lines: logger.warning("OCR返回空结果，可能是图像无文字或识别失败")
            return lines
        except Exception as e:
            logger.error(f"OCR调用失败: {e}", exc_info=True)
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
                lines = self._ocr_image(img)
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
        try:
            response = requests.get(download_url)
            if response.status_code == 200:
                logger.info(f"文件下载成功, 大小: {len(response.content)} 字节")
                return response.content
            logger.error(f"文件下载失败, 状态码: {response.status_code}")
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
        """调用YOLO服务检测所有组件，只返回检测结果，不绘图"""
        all_detections = []
        for page_idx, image in enumerate(images, start=1):
            logger.info(f"处理第 {page_idx}/{len(images)} 页...")
            try:
                buf = io.BytesIO()
                image.save(buf, format='JPEG')
                buf.seek(0)
                res = requests.post(yolo_url, files={'file': ('image.jpg', buf, 'image/jpeg')})
                results = res.json()
                logger.debug(f"YOLO服务返回结果: {results}")

                if 'cls' in results:
                    for cls_, conf, xyxy in zip(results['cls'], results['conf'], results['xyxy']):
                        class_name = self.config["class_names"].get(int(cls_), f"unknown_{int(cls_)}")
                        if conf < self.config["class_thresholds"].get(class_name,
                                                                      self.config["conf_threshold"]): continue
                        x1, y1, x2, y2 = map(int, xyxy)
                        margin_x = int((x2 - x1) * self.config['margin_ratio'])
                        margin_y = int((y2 - y1) * self.config['margin_ratio'])
                        x1, y1 = max(0, x1 - margin_x), max(0, y1 - margin_y)
                        x2, y2 = min(image.width, x2 + margin_x), min(image.height, y2 + margin_y)

                        detection = {"class_name": class_name, "confidence": conf, "page": page_idx,
                                     "bbox": [x1, y1, x2, y2], "cropped_image": image.crop((x1, y1, x2, y2))}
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
        images = self.pdf_to_images(pdf_content, self.config['max_pages'])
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
        if self.config.get("visualize_reading_order"):
            logger.info("配置已开启，准备进行阅读顺序可视化...")
            for idx, image in enumerate(images, start=1):
                vis_url = self.visualize_enhanced_reading_order(image, detections, reading_order_result, session_id,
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
        logger.info("开始文字分段...")
        reading_order_result['inside_blocks'] = self._segment_blocks_by_numbering(
            reading_order_result['inside_blocks'], 'inside_order')
        reading_order_result['outside_blocks'] = self._segment_blocks_by_numbering(
            reading_order_result['outside_blocks'], 'outside_order')
        reading_order_result['all_blocks'] = reading_order_result['inside_blocks'] + reading_order_result[
            'outside_blocks']
        return reading_order_result

    def _segment_blocks_by_numbering(self, blocks, order_field):
        new_blocks, current_order = [], 1
        for block in blocks:
            if block['type'] == 'text':
                split_blocks = self._split_text_block_by_numbering(block)
                for split_block in split_blocks:
                    split_block[order_field] = current_order
                    new_blocks.append(split_block)
                current_order += 1
            else:
                block[order_field] = current_order
                new_blocks.append(block)
                current_order += 1
        logger.info(f"分段完成: 原{len(blocks)}个块 -> 现{len(new_blocks)}个块（order范围：1-{current_order - 1}）")
        return new_blocks

    def _split_text_block_by_numbering(self, block):
        if 'cropped_image' not in block: return [block]
        try:
            ocr_result = self._ocr_image(block['cropped_image'])
            if not ocr_result:
                block['ocr_text'] = ''
                return [block]

            full_text = ' '.join([text for text, _ in ocr_result])
            numbering_patterns = [r'^\d+[\.\、]', r'^\(\d+\)', r'^[一二三四五六七八九十]+[\.\、]', r'^[①②③④⑤⑥⑦⑧⑨⑩]',
                                  r'^[a-zA-Z][\.\、\)]', r'^第[一二三四五六七八九十\d]+[条章节]']

            segments, current_segment = [], []
            for line_text, confidence in ocr_result:
                is_new = any(re.match(p, line_text.strip()) for p in numbering_patterns)
                if is_new and current_segment:
                    segments.append(current_segment)
                    current_segment = []
                current_segment.append((line_text, confidence))
            if current_segment: segments.append(current_segment)

            if len(segments) <= 1:
                block['ocr_text'] = full_text
                return [block]

            logger.info(f"文本块(bbox:{block['bbox']})拆分成{len(segments)}个段落")
            split_blocks = []
            for segment_idx, segment_lines in enumerate(segments):
                new_block = block.copy()
                new_block['ocr_text'] = ' '.join([text for text, _ in segment_lines])
                new_block.update({'segment_index': segment_idx + 1, 'is_split': True, 'total_segments': len(segments),
                                  'original_bbox': block['bbox']})
                split_blocks.append(new_block)
            return split_blocks
        except Exception as e:
            logger.warning(f"文本块拆分失败: {e}")
            block['ocr_text'] = ''
            return [block]

    def _group_images_with_reading_order(self, detections, reading_order_result):
        logger.info("开始按阅读顺序分组图像...")
        grouped_images = {k: [] for k in self.config["category_map"].values()}
        grouped_images['outside'] = []

        blocks_by_bbox_order = {}
        for block in reading_order_result['all_blocks']:
            bbox_key = tuple(block.get('original_bbox', block['bbox']))
            order_region = 'outside' if block.get('is_outside') else 'inside'
            order = block.get('outside_order' if block.get('is_outside') else 'inside_order', 0)
            key = (bbox_key, (order_region, order))
            if key not in blocks_by_bbox_order: blocks_by_bbox_order[key] = []
            blocks_by_bbox_order[key].append(block)

        processed_detections = set()
        for det in detections:
            if id(det) in processed_detections: continue

            class_name, cropped_image, bbox_key = det['class_name'], det['cropped_image'], tuple(det['bbox'])
            downstream_category = self.config["category_map"].get(class_name, class_name)

            matched = False
            for (stored_bbox, (region, order)), blocks in blocks_by_bbox_order.items():
                if stored_bbox == bbox_key:
                    matched = True
                    segment_info = self._build_segment_info(blocks)
                    if det.get('is_outside'):
                        segment_info['original_category'] = det.get('original_category', class_name)
                        grouped_images['outside'].append((cropped_image, order, segment_info))
                    elif class_name == 'text':
                        grouped_images['text'].append((cropped_image, order, segment_info))
                    elif class_name == 'table':
                        grouped_images['table'].append((cropped_image, order))
                    processed_detections.add(id(det))
                    break

            if not matched and downstream_category in grouped_images:
                grouped_images[downstream_category].append(cropped_image)

        for category in ['text', 'table', 'outside']:
            if grouped_images[category]:
                grouped_images[category] = sorted(grouped_images[category], key=lambda x: x[1])
                logger.info(f"{category}类别完成: {len(grouped_images[category])}个图像")
        return grouped_images

    def _build_segment_info(self, blocks):
        segment_info = {'is_split': len(blocks) > 1, 'total_segments': len(blocks), 'segments': []}
        sorted_blocks = sorted(blocks, key=lambda b: b.get('segment_index', 0))
        for block in sorted_blocks:
            segment_info['segments'].append({
                'segment_index': block.get('segment_index', 1),
                'text': block.get('ocr_text', ''),
                'type': block.get('type', 'text')})
        return segment_info

    def visualize_enhanced_reading_order(self, image, detections, reading_order_result, session_id, page_idx=1):
        """
        可视化完整结果 - 绘图全部通过服务完成
        """
        from PIL import ImageDraw, ImageFont

        vis_options = self.config.get("visualization_options", {})
        draw_all = vis_options.get("draw_all_detections", True)
        draw_order = vis_options.get("draw_reading_order", True)

        if not (draw_all or draw_order):
            return None

        # 1. 远程绘制所有检测框
        if draw_all:
            logger.info(f"Page {page_idx}: 通过服务绘制检测框...")

            page_detections = [det for det in detections if det.get('page', 1) == page_idx]

            # 准备绘图服务需要的数据
            draw_data = [{'bbox': d['bbox'], 'label': d['class_name']} for d in page_detections]

            vis_image = self.ocr_client.draw_detections(image, draw_data)

            if not vis_image:
                logger.error("远程绘图失败，使用原始图像")
                vis_image = image.copy()
        else:
            vis_image = image.copy()

        # 2. 本地绘制阅读顺序标签
        if draw_order:
            logger.info(f"Page {page_idx}: 绘制阅读顺序标签...")
            draw = ImageDraw.Draw(vis_image)
            try:
                label_font = ImageFont.truetype(self.config["font_path"], 40)
            except IOError:
                logger.warning("字体文件不存在，使用默认字体")
                label_font = ImageFont.load_default()

            color_schemes = vis_options.get("color_schemes", {})

            for group, prefix in [('inside_blocks', 'IN'), ('outside_blocks', 'OUT')]:
                blocks_by_bbox = self._merge_split_blocks(reading_order_result.get(group, []))
                for _, blocks in blocks_by_bbox.items():
                    self._draw_reading_order_label(draw, blocks, color_schemes.get(group.split('_')[0], {}), label_font,
                                                   prefix)

    def _merge_split_blocks(self, blocks):
        blocks_by_bbox = {}
        for block in blocks:
            bbox = tuple(block.get('original_bbox', block['bbox']))
            if bbox not in blocks_by_bbox: blocks_by_bbox[bbox] = []
            blocks_by_bbox[bbox].append(block)
        return blocks_by_bbox

    def _draw_merged_block(self, draw, blocks, color_scheme, font, prefix):
        first_block = blocks[0]
        bbox = first_block.get('original_bbox', first_block['bbox'])
        order = first_block.get('inside_order' if prefix == 'IN' else 'outside_order', 0)
        text = f"{prefix}-{order} [{len(blocks)}段]" if len(blocks) > 1 and first_block.get(
            'is_split') else f"{prefix}-{order}"

        x1, y1, x2, y2 = map(int, bbox)
        color = color_scheme.get(first_block['type'], '#FFFF00')

        # 绘制边框
        draw.rectangle([x1, y1, x2, y2], outline=color, width=8)

        # 绘制标签
        try:
            bbox_text = draw.textbbox((0, 0), text, font=font)
        except:
            bbox_text = (0, 0, 150, 40)

        text_width, text_height = bbox_text[2] - bbox_text[0], bbox_text[3] - bbox_text[1]
        padding = 10

        # ========== 修复：正确获取图像宽度 ==========
        try:
            image_width, _ = draw.im.getbbox()[2:]
        except AttributeError:
            # 兼容旧版Pillow
            image_width, _ = draw.im.size

        bg_x1 = max(0, x1 - 5)
        bg_y1 = max(0, y1 - text_height - padding * 2 - 5)
        bg_x2 = min(image_width, bg_x1 + text_width + padding * 2)
        bg_y2 = y1 - 5

        draw.rectangle([bg_x1, bg_y1, bg_x2, bg_y2], fill=color)
        draw.text((bg_x1 + padding, bg_y1 + padding), text, fill='#FFFFFF', font=font)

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

    def attach_control_table_category_with_order(self, grouped_images):
        cat_name = self.config["control_table"]["category_name"]
        if cat_name not in grouped_images: grouped_images[cat_name] = []

        tables = grouped_images.get("table", [])
        if tables:
            table_images = [img for img, _ in tables] if isinstance(tables[0], tuple) else tables
            hit_img = self.find_control_point_table(table_images)
            if hit_img:
                grouped_images[cat_name].append(hit_img)
                logger.info("找到控制点表格，已加入分组")
        return grouped_images

    def call_kz_recognize_with_order(self, grouped_images, bucket, token):
        try:
            summary = {'statistics': {}, 'text_segments': [], 'outside_segments': []}
            for category, items in grouped_images.items():
                if category in ['text', 'outside'] and items and len(items[0]) == 3:
                    summary['statistics'][category] = len(items)
                    for _, order, seg_info in items:
                        seg_summary = {'order': order,
                                       'segments': [{'index': s['segment_index'], 'preview': s['text'][:100]} for s in
                                                    seg_info['segments']]}
                        if category == 'text':
                            summary['text_segments'].append(seg_summary)
                        else:
                            summary['outside_segments'].append(seg_summary)
                elif category == 'table' and items and isinstance(items[0], tuple):
                    orders = [order for _, order in items]
                    summary['statistics'][category] = len(items)
                    if orders: summary['statistics'][f"{category}_order_range"] = f"{min(orders)}-{max(orders)}"
                else:
                    summary['statistics'][category] = len(items) if items else 0

            logger.info(f"调用下游接口 kz_recognize, 图像数量统计: {summary['statistics']}")

            from web.api.kz_tools_api import kz_recognize
            result = kz_recognize(grouped_images, bucket, token)
            result['segment_info'] = summary
            logger.info("下游接口调用成功")
            return result
        except Exception as e:
            logger.error(f"调用下游接口失败: {str(e)}", exc_info=True)
            return {"error": f"调用下游接口失败"}