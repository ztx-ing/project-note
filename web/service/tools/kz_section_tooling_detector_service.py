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
from web.util.authorization_utils import AuthorizationUtils


logger = setup_logging()

# 全局配置
# 全局配置 (精简优化版)
CONFIG = {
    # --- 基础设置 ---
    "output_dir": "temp/results",
    "max_pages": 5,  # PDF最大处理页数
    "default_bucket": "KSC",  # DMC默认存储桶
    "save_intermediate_results": False,  # 是否保存中间过程图片(调试用)

    # --- 字体设置 (本地画图用) ---
    "font_path": "arial.ttf",
    "font_size": 24,  # (注: 新版画图代码已自动缩放字号，此基准值仍需保留)

    # ---  阈值设置 ---
    # 逻辑：只需定义与全局阈值(0.25)不同的类别。
    # 代码中已使用 .get(name, conf_threshold) 获取，未定义的会自动用 0.25
    "conf_threshold": 0.25,  # 全局默认阈值
    "class_thresholds": {
        "section": 0.6,  # 只有这两个需要高置信度
        "tooling": 0.6,
        # 其他所有类别 (table, text, inside...) 默认走 0.25，无需在此罗列
    },

    # --- 颜色定义 (用于画图) ---
    # 确保包含了你新训练的所有类别
    "box_colors": {
        "section": "#FF0000", "tooling": "#0000FF",
        "table": "#008000", "text": "#FFFF00",
        "inside": "#800080", "hengpou": "#008080", "quxian_s": "#FFA500",  # 新类别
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
        "draw_all_detections": False,  # True/False
        "draw_reading_order": False,  # 如果设为 True，会调用优化后的画图逻辑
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

    # ========== 视觉服务配置（矫正+检测合并）==========
    "vision_service": {
        "enabled": True,
        "preprocess_url": os.environ.get('preprocess_service_url', 'http://localhost:5002'),
        "detect_url": os.environ.get('yolo_url', 'http://localhost:8079'),
        "timeout": 60,
        "max_size": 4096,
    },

    # --- OCR服务配置 ---
    "ocr": {"max_long_side": 2200},
    "ocr_service": {
        "url": os.environ.get('ocr_service_url', 'http://localhost:5001'),
        "timeout": int(os.environ.get('OCR_TIMEOUT', '30')),
        "max_retries": int(os.environ.get('OCR_MAX_RETRIES', '3')),
    },

    # ========== 文本分段配置 ==========
    "text_segmentation": {
        "method": "vlm",  # 可选: "rules" | "llm" | "vlm" | "disabled"

        # 规则分段配置
        "rules": {
            "enabled": False,
            "exclude_sub_levels": True,
        },

        # LLM分段配置（原有的）
        "llm": {
            "enabled": False,
            "use_coordinates": True,
            "fallback_to_rules": True,
            "base_url": os.environ.get("llm_base_url", "http://localhost:8088/v1"),
            "model": os.environ.get("llm_model", "Qwen/Qwen3-8B-AWQ"),
            "temperature": 0,
        },

        # ========== VLM OCR配置 ==========
        "vlm": {
            "enabled": True,
            "save_debug_images": False,
            "base_url": os.environ.get("vlm_base_url", "http://172.16.30.194:8089/v1"),
            "model": os.environ.get("vlm_model", "openchat"),
            "max_side": -2048,  # 0表示不缩放
            "jpeg_quality": 95,
            "timeout": 60,
            "apply_post_process": True,  # 是否应用后处理规则
            "fallback_to_rules": True,  # VLM失败时回退到规则分段
        },
    },

}

if CONFIG['save_intermediate_results']:
    os.makedirs(CONFIG['output_dir'], exist_ok=True)
    logger.info(f"结果目录: {CONFIG['output_dir']}")

import numpy as np


class ReadingOrderProcessor:
    """
    针对 HI Mando 复杂布局的深度优化版。
    核心逻辑：X轴投影密度分析 + 严格泳道优先排序。
    """

    def __init__(self, **kwargs):
        # 只要水平方向重叠度低于 10%，就视为独立泳道
        self.lane_split_sensitivity = 0.1

    def process_detections(self, detections):
        # 1. 预处理
        valid_detections = [d for d in detections if d['class_name'] not in ['inside']]
        if not valid_detections:
            return {"all_blocks": [], "total_blocks": 0}

        blocks = []
        for det in valid_detections:
            x1, y1, x2, y2 = det['bbox']
            blocks.append({
                'data': det,
                'bbox': [x1, y1, x2, y2],
                'x1': x1, 'y1': y1, 'x2': x2, 'y2': y2,
                'cx': (x1 + x2) / 2, 'cy': (y1 + y2) / 2,
                'width': x2 - x1, 'height': y2 - y1,
                'class_name': det['class_name']
            })

        # 2. 核心：通过 X 轴投影直方图强制分栏
        lanes = self._split_by_projection(blocks)

        # 3. 排序：先按泳道(从左到右)，泳道内按高度(从上到下)
        sorted_full_list = []
        for lane_blocks in lanes:
            # 泳道内部按 Y 轴排序
            lane_blocks.sort(key=lambda b: b['y1'])
            sorted_full_list.extend(lane_blocks)

        # 4. 过滤：只保留用户需要的 context (text 和 table)
        context_blocks = [b for b in sorted_full_list if b['class_name'] in ['text', 'table']]

        return self._format_context_output(context_blocks)

    def _split_by_projection(self, blocks):
        """
        利用 X 轴投影直方图寻找分栏点，即使有轻微重叠也能切开。
        """
        if not blocks: return []

        # 获取页面总宽度范围
        min_x = min(b['x1'] for b in blocks)
        max_x = max(b['x2'] for b in blocks)
        width = int(max_x - min_x) + 1

        # 创建投影数组：记录每个 X 坐标上有多少个 bbox 覆盖
        projection = np.zeros(width)
        for b in blocks:
            # 将每个块在 X 轴上的占用范围标记出来
            start = int(b['x1'] - min_x)
            end = int(b['x2'] - min_x)
            projection[start:end] += 1

        # 寻找“山谷”：即投影最少的地方作为切分点
        # 我们寻找投影值接近 0 或远低于平均值的连续区域
        avg_density = np.mean(projection)
        threshold = max(1, avg_density * self.lane_split_sensitivity)

        # 找到所有低于阈值的点
        valleys = projection <= threshold

        # 识别连续的“山峰”区域，每个山峰代表一个泳道
        lanes_blocks = []
        in_peak = False
        current_lane_range = [0, 0]

        peaks = []
        for i, is_valley in enumerate(valleys):
            if not is_valley and not in_peak:
                in_peak = True
                current_lane_range[0] = i
            elif is_valley and in_peak:
                in_peak = False
                current_lane_range[1] = i
                peaks.append(tuple(current_lane_range))
        if in_peak:
            current_lane_range[1] = width
            peaks.append(tuple(current_lane_range))

        # 如果没有识别出任何泳道（分栏），则将所有块作为一个整体返回，避免后续报错
        if not peaks:
            logger.warning("未识别出有效分栏，将所有块视为单栏处理")
            return [blocks]

        # 根据确定的山峰区间分发块
        # 逻辑：块的中心点落在哪个区间，就属于哪个泳道
        lanes = [[] for _ in range(len(peaks))]
        for b in blocks:
            rel_cx = b['cx'] - min_x
            assigned = False
            for i, (p_start, p_end) in enumerate(peaks):
                if p_start <= rel_cx <= p_end:
                    lanes[i].append(b)
                    assigned = True
                    break
            # 如果中心点在缝隙里，分给最近的泳道
            if not assigned:
                dist = [min(abs(rel_cx - ps), abs(rel_cx - pe)) for ps, pe in peaks]
                lanes[np.argmin(dist)].append(b)

        # 过滤空泳道并返回
        return [l for l in lanes if l]

    def _format_context_output(self, context_blocks):
        result = []
        for idx, block in enumerate(context_blocks, 1):
            d = block['data']
            result.append({
                'order': idx,
                'type': block['class_name'],
                'bbox': block['bbox'],
                'page': d.get('page', 1),
                'cropped_image': d['cropped_image']
            })
        return {"all_blocks": result, "total_blocks": len(result)}


class KZSectionToolingService:
    def __init__(self):
        self.config = CONFIG
        # === 新增：初始化鉴权工具 ===
        self.auth_tool = AuthorizationUtils()
        self.app_id = "kcf"

        self.font_loader = FontLoader(
            font_path=self.config["font_path"],
            font_size=self.config["font_size"]
        )
        self.font = self.font_loader.font
        if self.config["save_intermediate_results"]:
            os.makedirs(self.config['output_dir'], exist_ok=True)

        # 初始化视觉服务配置（矫正+检测）
        self.vision_config = self.config.get("vision_service", {})
        if self.vision_config.get("enabled"):
            preprocess_url = self.vision_config.get("preprocess_url", "未配置")
            detect_url = self.vision_config.get("detect_url", "未配置")
            logger.info(f"视觉服务已启用:")
            logger.info(f"  - 预处理服务: {preprocess_url}")
            logger.info(f"  - 检测服务: {detect_url}")
            self._check_vision_service_health()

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

        # 初始化 VLM 客户端
        vlm_config = seg_config.get("vlm", {})
        if self.segmentation_method == "vlm" or vlm_config.get("enabled", False):
            try:
                from web.service.tools.vlm_ocr_client import VLMOCRClient
                self.vlm_ocr_client = VLMOCRClient(
                    base_url=vlm_config.get("base_url"),
                    model=vlm_config.get("model"),
                    max_side=vlm_config.get("max_side", 0),
                    jpeg_quality=vlm_config.get("jpeg_quality", 95),
                    timeout=vlm_config.get("timeout", 60),
                    apply_post_process=vlm_config.get("apply_post_process", True),
                    save_debug_images=vlm_config.get("save_debug_images",False),
                )
                logger.info("✓ VLM OCR客户端已初始化")
            except Exception as e:
                logger.error(f"✗ VLM OCR客户端初始化失败: {e}")
                self.vlm_ocr_client = None
                if self.segmentation_method == "vlm":
                    logger.warning("→ VLM不可用，回退到规则分段")
                    self.segmentation_method = "rules"
        else:
            self.vlm_ocr_client = None
            logger.info("VLM OCR功能已禁用")
        if self.vlm_ocr_client:
            self._check_vlm_service_health()

        # 初始化 LLM 分段器（保持原有逻辑）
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

    def _check_vision_service_health(self):
        """检查视觉服务健康状态（预处理 + 检测）"""
        preprocess_url = self.vision_config.get("preprocess_url")
        detect_url = self.vision_config.get("detect_url")

        # 检查预处理服务
        try:
            # === 修改：添加 headers ===
            token = self.auth_tool.create_authorization(app_id=self.app_id)
            response = requests.get(f"{preprocess_url}/health", headers={"Authorization": token}, timeout=5)
            if response.status_code == 200:
                logger.info(f"✓ 预处理服务可用: {preprocess_url}")
            else:
                logger.warning(f"⚠️ 预处理服务响应异常: {response.status_code}")
        except Exception as e:
            logger.warning(f"⚠️ 无法连接预处理服务: {e}")

        # 检查检测服务（YOLO服务通常没有health端点，只记录地址）
        logger.info(f"检测服务地址: {detect_url}")

    def _check_vlm_service_health(self):
        """检查VLM服务健康状态"""
        vlm_config = self.config.get("text_segmentation", {}).get("vlm", {})
        base_url = vlm_config.get("base_url", "")

        try:
            # 尝试获取模型列表来验证服务可用性
            # === 修改：添加 headers ===
            token = self.auth_tool.create_authorization(app_id=self.app_id)
            response = requests.get(f"{base_url}/models", headers={"Authorization": token}, timeout=5)
            if response.status_code == 200:
                logger.info(f"✓ VLM服务可用: {base_url}")
            else:
                logger.warning(f"⚠️ VLM服务响应异常: {response.status_code}")
        except Exception as e:
            logger.warning(f"⚠️ 无法连接VLM服务: {e}")

    def _map_coords_to_original(self, x1, y1, x2, y2, rectify_info, scale_factor, original_img):
        """
        将检测坐标（基于 rectified_image）映射回原图坐标

        Args:
            x1, y1, x2, y2: 检测框坐标（基于 rectified_image）
            rectify_info: 预处理信息，包含 rotation, padding, original_size 等
            scale_factor: 预缩放因子
            original_img: 原图 PIL Image

        Returns:
            [orig_x1, orig_y1, orig_x2, orig_y2]: 原图坐标
        """
        rotation = rectify_info.get('rotation', 0)
        padding = rectify_info.get('padding', 50)
        orig_w, orig_h = original_img.size  # 真正的原图尺寸

        # 步骤1: 去掉 padding
        x1 = x1 - padding
        y1 = y1 - padding
        x2 = x2 - padding
        y2 = y2 - padding

        # 步骤2: 逆缩放（如果有预缩放）
        if scale_factor != 1.0:
            x1 = x1 / scale_factor
            y1 = y1 / scale_factor
            x2 = x2 / scale_factor
            y2 = y2 / scale_factor

        # 步骤3: 逆旋转
        # 计算旋转后的内容尺寸（用于坐标变换）
        if rotation == 90 or rotation == 270:
            # 旋转90°或270°后，宽高互换
            content_w, content_h = orig_h, orig_w
        else:
            content_w, content_h = orig_w, orig_h

        if rotation == 270:
            # 预处理做了逆时针90°（=顺时针270°）
            # 逆变换：顺时针90°
            # (x, y) → (content_h - y, x)
            new_x1 = content_h - y2
            new_y1 = x1
            new_x2 = content_h - y1
            new_y2 = x2
            x1, y1, x2, y2 = new_x1, new_y1, new_x2, new_y2

        elif rotation == 180:
            # 预处理做了180°
            # 逆变换：再转180°
            # (x, y) → (content_w - x, content_h - y)
            new_x1 = content_w - x2
            new_y1 = content_h - y2
            new_x2 = content_w - x1
            new_y2 = content_h - y1
            x1, y1, x2, y2 = new_x1, new_y1, new_x2, new_y2

        elif rotation == 90:
            # 预处理做了顺时针90°（=逆时针270°）
            # 逆变换：逆时针90°
            # (x, y) → (y, content_w - x)
            new_x1 = y1
            new_y1 = content_w - x2
            new_x2 = y2
            new_y2 = content_w - x1
            x1, y1, x2, y2 = new_x1, new_y1, new_x2, new_y2

        # rotation == 0 时不需要变换

        # 步骤4: 边界检查并取整
        x1 = max(0, min(int(x1), orig_w - 1))
        y1 = max(0, min(int(y1), orig_h - 1))
        x2 = max(0, min(int(x2), orig_w))
        y2 = max(0, min(int(y2), orig_h))

        # 确保坐标有效
        if x2 <= x1:
            x2 = x1 + 1
        if y2 <= y1:
            y2 = y1 + 1

        return [x1, y1, x2, y2]

    def _call_vision_service(self, image):
        """
        调用视觉服务：预处理 + 检测（串联调用）

        流程：
        1. 原图 → 预缩放（如果太大）
        2. 调用预处理服务（旋转、倾斜校正、padding）
        3. 用预处理后的图片调用检测服务
        4. 返回预处理后的图片 + 检测结果（坐标已对齐）
        """
        if not self.vision_config.get("enabled"):
            return {
                'success': False,
                'rectified': False,
                'rectified_image': image,
                'original_image': image,
                'detections': {'xyxy': [], 'conf': [], 'cls': [], 'names': [], 'count': 0},
                'scale_factor': 1.0,
                'error': 'vision_service_disabled'
            }
        
        # === 新增：生成鉴权 Header ===
        # 建议在每次请求前生成，以保证时间戳最新
        auth_token = self.auth_tool.create_authorization(app_id=self.app_id)
        headers = {"Authorization": auth_token}

        try:
            preprocess_url = self.vision_config.get("preprocess_url")
            detect_url = self.vision_config.get("detect_url")
            timeout = self.vision_config.get('timeout', 60)
            max_size = self.vision_config.get("max_size", 4096)

            # 原图
            original_image = image.copy()
            original_size = image.size

            # ========== 步骤1：预缩放（避免超大图） ==========
            scale_factor = 1.0
            img_to_process = image

            if max(image.size) > max_size:
                scale_factor = max_size / max(image.size)
                new_size = (int(image.width * scale_factor), int(image.height * scale_factor))
                # 长/宽 > max_size为 缩放后的图，否则为原图
                img_to_process = image.resize(new_size, Image.LANCZOS)
                logger.info(f"图片预缩放: {original_size} → {new_size}, scale={scale_factor:.3f}")

            # ========== 步骤2：调用预处理服务 ==========
            rectify_info = {'rectified': False, 'rotation': 0, 'padding': 0}
            try:
                logger.info(f"→ 调用预处理服务: {preprocess_url}/preprocess")

                buffer = io.BytesIO()
                img_to_process.save(buffer, format='JPEG', quality=95)
                buffer.seek(0)

                preprocess_response = requests.post(
                    f"{preprocess_url}/preprocess",
                    files={'image': ('image.jpg', buffer, 'image/jpeg')},
                    data={'device': 'gpu'},
                    headers=headers,  # === 修改：添加 headers ===
                    timeout=timeout
                )

                if preprocess_response.status_code == 200:
                    # ========== 从响应头获取变换信息 ==========
                    rotation = int(preprocess_response.headers.get('X-Rotation', 0))
                    padding = int(preprocess_response.headers.get('X-Padding', 50))
                    cls_id = int(preprocess_response.headers.get('X-Cls-Id', 0))
                    score = float(preprocess_response.headers.get('X-Score', 0))

                    preprocessed_bytes = preprocess_response.content

                    #  调试：保存预处理服务原始返回的字节（不经过PIL处理）
                    # raw_response_path = os.path.join(debug_dir, f"{timestamp}_2_raw_response.jpg")
                    # with open(raw_response_path, 'wb') as f:
                    #     f.write(preprocessed_bytes)
                    # logger.info(f"已保存预处理服务原始返回: {raw_response_path}, bytes={len(preprocessed_bytes)}")


                    # preprocess服务返回的旋转+增加padding过的图，预期转正，但可能会失败不正
                    rectified_image = Image.open(io.BytesIO(preprocessed_bytes))

                    # 【调试】
                    # rectified_image.save(f"preprocess.jpg")

                    rectify_info = {
                        'rectified': True,
                        'rotation': rotation,
                        'padding': padding,
                        'cls_id': cls_id,
                        'score': score,
                        'input_size': list(img_to_process.size),  # 缩放后的图
                        'output_size': list(rectified_image.size), # 预处理后的图
                    }

                    logger.info(f"预处理完成: rotation={rotation}°, padding={padding}, "
                                f"size: {img_to_process.size} -> {rectified_image.size}")
                else:
                    logger.warning(f"预处理失败(status={preprocess_response.status_code})，使用原图")

            except Exception as e:
                logger.warning(f"预处理服务异常，使用原图: {e}")

            # ========== 步骤3：调用检测服务 ==========
            try:
                logger.info(f"调用检测服务: {detect_url}/yolo_detect")
                buffer = io.BytesIO()
                rectified_image.save(buffer, format='JPEG', quality=95)
                buffer.seek(0)

                detect_response = requests.post(
                    f"{detect_url}/yolo_detect",
                    files={'file': ('image.jpg', buffer, 'image/jpeg')},
                    headers=headers,  # === 修改：添加 headers ==
                    timeout=timeout
                )

                if detect_response.status_code != 200:
                    logger.error(f"检测服务失败: HTTP {detect_response.status_code}")
                    return {
                        'success': False,
                        'rectified': rectify_info.get('rectified', False),
                        'rectified_image': rectified_image,
                        'original_image': original_image,
                        'detections': {'xyxy': [], 'conf': [], 'cls': [], 'names': [], 'count': 0},
                        'scale_factor': scale_factor,
                        'rectify_info': rectify_info,
                        'error': f'detect_error_{detect_response.status_code}'
                    }

                detect_result = detect_response.json()
                if 'count' not in detect_result:
                    detect_result['count'] = len(detect_result.get('xyxy', []))

                logger.info(f"检测完成: 发现 {detect_result['count']} 个目标")

                return {
                    'success': True,
                    'rectified': rectify_info.get('rectified', False),
                    'rectified_image': rectified_image,
                    'original_image': original_image,
                    'detections': detect_result,  # 坐标基于rectified_image
                    'scale_factor': scale_factor,
                    'rectify_info': rectify_info
                }

            except Exception as e:
                logger.error(f"✗ 检测服务异常: {e}", exc_info=True)
                return {
                    'success': False,
                    'rectified': rectify_info.get('rectified', False),
                    'rectified_image': rectified_image,
                    'original_image': original_image,
                    'detections': {'xyxy': [], 'conf': [], 'cls': [], 'names': [], 'count': 0},
                    'scale_factor': scale_factor,
                    'rectify_info': rectify_info,
                    'error': str(e)
                }

        except Exception as e:
            logger.error(f"✗ 视觉服务调用失败: {e}", exc_info=True)
            return {
                'success': False,
                'rectified': False,
                'rectified_image': image,
                'original_image': image,
                'detections': {'xyxy': [], 'conf': [], 'cls': [], 'names': [], 'count': 0},
                'scale_factor': 1.0,
                'rectify_info': {'rotation': 0, 'padding': 0},
                'error': str(e)
            }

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

    def _is_inside_any_box(self, bbox, inside_boxes):
        x1, y1, x2, y2 = bbox
        center_x, center_y = (x1 + x2) / 2, (y1 + y2) / 2
        for ix1, iy1, ix2, iy2 in inside_boxes:
            if ix1 <= center_x <= ix2 and iy1 <= center_y <= iy2:
                return True
        return False

    def _process_pdf_common(self, pdf_content, session_id, bucket, token):
        import sys

        print("=" * 100)
        print(f"_process_pdf_common 开始, session={session_id}")
        print("=" * 100)
        sys.stdout.flush()

        # 判断文件类型
        if pdf_content[:4] == b'%PDF':
            images = self.pdf_to_images(pdf_content, self.config['max_pages'])
        else:
            img = Image.open(io.BytesIO(pdf_content))
            if img.mode != 'RGB':
                img = img.convert('RGB')
            images = [img]

        # 【调试】保存img
        # for i,img_ in enumerate(images):
        #     img_.save(f"image{i}.jpg")

        if not images:
            return {"success": False, "message": "PDF转换图像失败"}

        # ========== 使用视觉服务（矫正+检测）==========
        all_detections = []
        processed_images = []  # 预处理后的图片（用于可视化）
        original_images = []  # 原图（用于裁剪）

        for page_idx, img in enumerate(images, 1):
            logger.info(f"处理第 {page_idx}/{len(images)} 页, 原图尺寸: {img.size}")

            # 调用视觉服务（矫正+检测）
            vision_result = self._call_vision_service(img)

            if vision_result['success']:
                processed_img = vision_result['rectified_image']  # 预处理后的图
                original_img = vision_result['original_image']  # 原图
                scale_factor = vision_result['scale_factor']
                rectify_info = vision_result.get('rectify_info', {})

                # 获取旋转信息
                rotation = rectify_info.get('rotation', 0)
                padding = rectify_info.get('padding', 50)

                logger.info(f"预处理信息: rotation={rotation}°, padding={padding}, scale={scale_factor}")

                detections = vision_result['detections']

                for i in range(len(detections.get('xyxy', []))):
                    bbox = detections['xyxy'][i]
                    conf = detections['conf'][i]
                    class_name = detections['names'][i]

                    threshold = self.config["class_thresholds"].get(class_name, self.config["conf_threshold"])
                    if conf < threshold:
                        continue

                    # 检测坐标（基于 rectified_image，含 padding 和旋转）
                    x1, y1, x2, y2 = map(int, bbox)

                    # 边界检查，processed_img=rectified_image
                    x1 = max(0, min(x1, processed_img.width - 1))
                    y1 = max(0, min(y1, processed_img.height - 1))
                    x2 = max(0, min(x2, processed_img.width))
                    y2 = max(0, min(y2, processed_img.height))

                    if x2 <= x1 or y2 <= y1:
                        continue

                    # ========== 坐标逆映射：从 rectified_image 坐标 -> 原图坐标 ==========
                    try:
                        original_bbox = self._map_coords_to_original(
                            x1, y1, x2, y2,
                            rectify_info,
                            scale_factor,
                            original_img
                        )
                        orig_x1, orig_y1, orig_x2, orig_y2 = original_bbox

                        # 从原图裁剪（高清）
                        cropped_image = original_img.crop((orig_x1, orig_y1, orig_x2, orig_y2))

                        logger.info(
                            f"坐标映射: 检测{[x1, y1, x2, y2]} -> 原图{original_bbox} "
                            f"(rotation={rotation}°, scale={scale_factor:.3f})"
                        )

                    except Exception as e:
                        logger.warning(f"坐标映射失败，回退到从 rectified_image 裁剪: {e}")
                        # 回退：从预处理后的图裁剪
                        cropped_image = processed_img.crop((x1, y1, x2, y2))
                        original_bbox = [x1, y1, x2, y2]

                    detection = {
                        "class_name": class_name,
                        "confidence": conf,
                        "page": page_idx,
                        "bbox": [x1, y1, x2, y2],  # 基于 rectified_image 的坐标（用于可视化）
                        "original_bbox": original_bbox,  # 基于原图的坐标
                        "cropped_image": cropped_image,
                        "scale_factor": scale_factor,
                        "rotation": rotation,
                    }
                    all_detections.append(detection)

                    logger.info(f"第 {page_idx} 页检测到 {class_name}, 置信度: {conf:.4f}")

                processed_images.append(processed_img)
                original_images.append(original_img)
            else:
                # 服务失败，使用原图
                processed_images.append(img)
                original_images.append(img)
                logger.warning(f"第 {page_idx} 页视觉服务调用失败: {vision_result.get('error')}")

        # 更新 images 为预处理后的图片（用于可视化）
        images = processed_images

        detections = all_detections
        if not detections:
            return {"success": False, "message": "未检测到任何组件"}


        # 1. 识别 inside 和 outside 区域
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
        vis_opts = self.config.get("visualization_options", {})
        should_visualize = vis_opts.get("draw_all_detections") or vis_opts.get("draw_reading_order")

        if should_visualize:
            logger.info("可视化选项已开启，准备生成结果图...")
            for idx, image in enumerate(images, start=1):
                vis_url = self.generate_visualization_image(
                    image, detections, reading_order_result, session_id, idx
                )
                if vis_url:
                    page_visualizations.append({
                        "page": idx,
                        "image_url": vis_url
                    })
                    logger.info(f"Page {idx} 可视化URL: {vis_url}")

        # 7. 调用下游接口
        kz_response = self.call_kz_recognize_with_order(grouped_images, bucket, token, session_id)
        kz_response["session_id"] = session_id
        kz_response["visualizations"] = page_visualizations
        return kz_response

    def _enhanced_process_detections(self, reading_order_processor, detections):
        """
        [修改版] 按页面分组处理阅读顺序，避免多页坐标混淆
        """
        # 初始化结果容器
        all_inside_blocks = []
        all_outside_blocks = []

        # 1. 获取所有出现的页码并排序
        page_numbers = sorted(list(set(d['page'] for d in detections)))

        for page_num in page_numbers:
            # 2. 筛选当前页面的检测框
            page_dets = [d for d in detections if d['page'] == page_num]

            # 3. 分离 Inside 和 Outside (仅限当前页)
            inside_detections = [d for d in page_dets if
                                 d['class_name'] in ['text', 'table'] and not d.get('is_outside')]
            outside_detections = [d for d in page_dets if d['class_name'] in ['text', 'table'] and d.get('is_outside')]
            inside_containers = [d for d in page_dets if d['class_name'] == 'inside']

            # 4. 处理 Inside (当前页)
            # 注意：传入 inside_containers 是为了逻辑完整，虽然 processor 内部可能会过滤掉 inside 类
            inside_result = reading_order_processor.process_detections(inside_detections + inside_containers)

            # 为处理后的块显式标记 inside_order (基于当前页排序)
            for idx, block in enumerate(inside_result['all_blocks'], 1):
                block['inside_order'] = idx
                # 确保 page 字段存在
                block['page'] = page_num

            all_inside_blocks.extend(inside_result['all_blocks'])

            # 5. 处理 Outside (当前页)
            outside_result = reading_order_processor.process_detections(outside_detections)

            for idx, block in enumerate(outside_result['all_blocks'], 1):
                block['outside_order'] = idx
                block['is_outside'] = True
                block['original_category'] = block['type']
                block['page'] = page_num

            all_outside_blocks.extend(outside_result['all_blocks'])

        # 6. 合并所有页面的结果
        all_blocks = all_inside_blocks + all_outside_blocks

        return {
            'has_inside': bool(all_inside_blocks),
            'inside_blocks': all_inside_blocks,
            'outside_blocks': all_outside_blocks,
            'all_blocks': all_blocks,
            'total_blocks': len(all_blocks)
        }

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
        """按编号模式拆分文本块 - 配置化分段（支持VLM）"""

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
            elif self.segmentation_method == "vlm":
                return self._vlm_segmentation(block)  # 新增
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

    def _validate_and_refine_vlm_segments(self, segments):
        """
        对VLM分段结果应用规则验证和修正
        检查每个段落内部是否还包含多个顶级序号，如果有则进一步拆分

        Args:
            segments: VLM返回的文本段落列表

        Returns:
            修正后的段落列表
        """
        refined_segments = []
        modified_count = 0

        for seg_idx, segment in enumerate(segments, 1):
            # 将段落按行分割
            lines = segment.strip().splitlines()

            # 转换为类似OCR结果的格式（没有坐标，只有文本）
            # 格式：[(text, confidence, bbox), ...]
            pseudo_ocr_lines = [(line.strip(), 1.0, None) for line in lines if line.strip()]

            if not pseudo_ocr_lines:
                continue

            # 应用编号规则分段（重用现有逻辑）
            sub_segments = self._apply_numbering_rules(pseudo_ocr_lines)

            if len(sub_segments) > 1:
                # 发现内部还有多个顶级序号段落，需要拆分
                logger.info(f"  段落{seg_idx}内发现{len(sub_segments)}个子段，拆分中...")
                modified_count += 1

                for sub_seg_lines in sub_segments:
                    # 重新组装成文本
                    sub_text = '\n'.join([item[0] for item in sub_seg_lines])
                    refined_segments.append(sub_text)
            else:
                # 没有需要拆分的，保持原样
                refined_segments.append(segment)

        if modified_count > 0:
            logger.info(f"✓ 规则修正：{len(segments)}段 → {len(refined_segments)}段 (修正了{modified_count}个段落)")

        return refined_segments

    def _vlm_segmentation(self, block):
        """VLM分段：使用视觉语言模型直接进行OCR和分段"""

        if not self.vlm_ocr_client:
            logger.warning("VLM客户端未初始化，回退到规则分段")
            return self._rule_segmentation(block)

        seg_config = self.config.get("text_segmentation", {})
        vlm_config = seg_config.get("vlm", {})

        try:
            logger.info("→ 使用VLM进行OCR和分段...")

            # ========== 步骤1：调用VLM获取初步分段 ==========
            segments = self.vlm_ocr_client.ocr_image_to_segments(block['cropped_image'])

            if not segments:
                logger.warning("VLM返回空结果")
                if vlm_config.get("fallback_to_rules", True):
                    logger.info("→ 回退到规则分段...")
                    return self._rule_segmentation(block)
                else:
                    block['ocr_text'] = ''
                    block['is_split'] = False
                    return [block]

            logger.info(f"✓ VLM分段完成: {len(segments)}个段落")

            # ========== 步骤2：应用规则验证和修正（不调用大模型！）==========
            if vlm_config.get("apply_post_process", True):
                logger.info("→ 对VLM结果应用后处理规则...")
                segments = self._validate_and_refine_vlm_segments(segments)

            # ========== 步骤3：构建最终结果 ==========
            if len(segments) <= 1:
                block['ocr_text'] = segments[0] if segments else ''
                block['is_split'] = False
                block['segmentation_method'] = 'vlm'
                return [block]
            else:
                return self._build_split_blocks_from_text(block, segments, 'vlm')

        except Exception as e:
            logger.error(f"✗ VLM分段失败: {e}", exc_info=True)

            if vlm_config.get("fallback_to_rules", True):
                logger.info("→ 回退到规则分段...")
                return self._rule_segmentation(block)
            else:
                block['ocr_text'] = ''
                block['is_split'] = False
                return [block]

    def _post_process_segment(self, text):
        """
        对单个分段应用后处理规则（兜底）

        主要处理：
        1. 序号格式修复（1。 → 1.）
        2. 罗马数字修复（II. → 11.）
        3. 全角/半角统一
        """
        if not text:
            return text

        lines = text.split('\n')
        processed_lines = []

        for line in lines:
            # 应用已有的清洗规则
            cleaned = self._clean_ocr_text(line)
            processed_lines.append(cleaned)

        return '\n'.join(processed_lines)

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
        """应用编号规则进行分段（全能版：支持符号、字母、空格分隔）"""

        exclude_sub = self.config.get("text_segmentation", {}).get("rules", {}).get("exclude_sub_levels", True)
        numbering_patterns = []

        # ==================== 1. 字母/特殊符号类 ====================

        # A. 字母 + 数字 + 标点 (解决 B1. / A-1. 问题)
        # 匹配: B1., A-1.
        numbering_patterns.append(r'^[A-Z]\s*[-]?\s*\d+\s*[\.．、]')

        numbering_patterns.append(r'^[A-Z]\s*[\.．、]\s+')

        # B. 特殊符号 + 数字 (解决 ◎ 6. / ● 7. 问题)
        # 匹配: ◎6., ● 7.
        numbering_patterns.append(r'^[◎●○•]\s*\d+\s*[\.．、]')

        # ==================== 2. 数字 + 空格类 (新增) ====================

        # C. 【新增】数字 + 空格 + 大写字母/中文 (解决 "1 Quantity" 问题)
        # 解释：
        # ^\d+   : 行首数字
        # \s+    : 必须有空格
        # (?=...) : 正向预查，要求空格后面紧跟的是 [A-Z] 或 [中文]
        # 作用：能匹配 "1 Quantity"，但会跳过 "50 mm" (小写m开头)
        if exclude_sub:
            # 如果排除子级，只匹配纯整数 (1 Quantity)
            numbering_patterns.append(r'^\d+\s+(?=[A-Z\u4e00-\u9fa5])')
        else:
            # 如果包含子级，匹配小数 (2.1 Measure)
            numbering_patterns.append(r'^\d+(?:[\.．]\d+)?\s+(?=[A-Z\u4e00-\u9fa5])')

        # D. 【新增】孤立数字 (解决 OCR 把 "2" 和 "Measure" 拆成两行的情况)
        # 匹配: 这一行只有一个数字 "2"
        numbering_patterns.append(r'^\d+$')

        # ==================== 3. 常规标点类 ====================

        # E. 标准数字 + 标点 (1. / 1、)
        if exclude_sub:
            # 排除 1.1 (后面不能紧跟数字)
            numbering_patterns.append(r'^(?:\[[A-Za-z0-9]+\]\s*)?\d+\s*[\.．、]\s*(?!\d)')
        else:
            numbering_patterns.append(r'^(?:\[[A-Za-z0-9]+\]\s*)?\d+\s*[\.．、]')

        # F. 中文数字 (一、 / 第一条)
        numbering_patterns.append(r'^[一二三四五六七八九十]+\s*[、\.．]')
        numbering_patterns.append(r'^第[一二三四五六七八九十\d]+[条章节]')

        # G. 带圈数字 (①)
        numbering_patterns.append(r'^[①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳]')

        compiled_patterns = [re.compile(p) for p in numbering_patterns]

        segments = []
        current_segment = []

        for item in text_lines:
            line_text = item[0]
            line_stripped = line_text.strip()

            matched = False
            for p in compiled_patterns:
                if p.match(line_stripped):
                    matched = True
                    break

            if matched:
                logger.debug(f"✓ 匹配分段序号: '{line_stripped[:15]}...'")
                if current_segment:
                    segments.append(current_segment)
                current_segment = [item]
            else:
                current_segment.append(item)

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
        split_blocks = []
        for seg_idx, segment_text in enumerate(text_segments, 1):
            # 只拷贝需要的字段，避免深拷贝大图像
            new_block = {
                'type': block.get('type', 'text'),
                'bbox': block['bbox'].copy() if isinstance(block.get('bbox'), list) else block.get('bbox'),
                'page': block.get('page', 1),
                'cropped_image': block.get('cropped_image'),  # 共享引用没问题
                'ocr_text': segment_text,
                'segment_index': seg_idx,
                'is_split': True,
                'total_segments': len(text_segments),
                'original_bbox': block['bbox'],
                'segmentation_method': method
            }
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
            # 【新增】获取页码
            page_num = det.get('page', 1)
            downstream_category = self.config["category_map"].get(class_name, class_name)

            if class_name in ['text', 'table'] and bbox_key in blocks_by_bbox:
                matched_blocks = blocks_by_bbox[bbox_key]
                final_order = matched_blocks[0].get('final_order', 0)
                order_display = matched_blocks[0].get('order_display', str(final_order))

                if det.get('is_outside'):
                    segment_info = self._build_segment_info(matched_blocks)
                    segment_info['original_category'] = det.get('original_category', class_name)
                    # 【修改】元组增加 page_num (倒数第二个位置)
                    grouped_images['outside'].append(
                        (cropped_image, final_order, segment_info, order_display, page_num))
                else:
                    if class_name == 'text':
                        segment_info = self._build_segment_info(matched_blocks)
                        # 【修改】元组增加 page_num
                        grouped_images['text'].append(
                            (cropped_image, final_order, segment_info, order_display, page_num))
                    elif class_name == 'table':
                        # 【修改】元组增加 page_num
                        grouped_images['table'].append((cropped_image, final_order, order_display, page_num))

            elif class_name in ['text', 'table']:
                if downstream_category in grouped_images:
                    grouped_images[downstream_category].append(cropped_image)

            else:
                if downstream_category in grouped_images:
                    grouped_images[downstream_category].append(cropped_image)

                # 【修改】排序逻辑：先按 page (index 4/3) 排序，再按 order (index 1) 排序
        for category in ['text', 'table', 'outside']:
            if grouped_images[category]:
                # 这里的逻辑稍微复杂，因为 table 和 text 的元组长度不一样
                # Text/Outside tuple: (img, order, info, display, page) -> page是下标4
                # Table tuple:        (img, order, display, page)       -> page是下标3

                def sort_key(item):
                    if not isinstance(item, tuple): return (0, 0)
                    # 动态获取 page 位置：它是元组的最后一个元素
                    page = item[-1]
                    order = item[1]
                    return (page, order)

                grouped_images[category].sort(key=sort_key)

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

        # 1. 准备画布
        vis_image = image.convert("RGBA")
        overlay = Image.new("RGBA", vis_image.size, (255, 255, 255, 0))
        draw = ImageDraw.Draw(overlay)

        # 2. 动态计算视觉参数
        img_w, img_h = vis_image.size
        min_dim = min(img_w, img_h)
        scale_ratio = max(1, min_dim / 2000)

        line_width = int(5 * scale_ratio)
        font_size = int(40 * scale_ratio)

        try:
            font = ImageFont.truetype(self.config["font_path"], font_size)
        except:
            font = ImageFont.load_default()

        # 3. 绘制所有检测框 (原始检测结果)
        if draw_all:
            page_detections = [det for det in detections if det.get('page', 1) == page_idx]
            for det in page_detections:
                cls_name = det['class_name']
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

            groups = [
                ('inside_blocks', 'IN', color_schemes.get('inside', {})),
                ('outside_blocks', 'OUT', color_schemes.get('outside', {}))
            ]

            for group_key, prefix, scheme in groups:
                blocks = reading_order_result.get(group_key, [])
                if not blocks: continue

                # =========== [关键修改开始] ===========
                # 过滤掉非当前页面的块！
                # 只有属于当前 page_idx 的块才参与合并与绘制
                current_page_blocks = [b for b in blocks if b.get('page', 1) == page_idx]

                if not current_page_blocks:
                    continue

                # 合并分段块 (只合并当前页的)
                merged_blocks = self._merge_split_blocks(current_page_blocks)
                # =========== [关键修改结束] ===========

                for bbox_tuple, block_list in merged_blocks.items():
                    first_block = block_list[0]
                    b_type = first_block['type']

                    # 确定颜色
                    color = scheme.get(b_type, '#FFFF00')
                    if b_type == 'table': color = '#008000'

                    # 确定标签文本
                    label_text = first_block.get('order_display', '')
                    if not label_text:
                        order_key = 'inside_order' if prefix == 'IN' else 'outside_order'
                        idx = first_block.get(order_key, '?')
                        label_text = f"{prefix}-{idx}"

                    self._draw_box_with_label(
                        draw, bbox_tuple, label_text, color,
                        font, line_width, fill_opacity=60
                    )

        # 5. 合并图层
        vis_image = Image.alpha_composite(vis_image, overlay)
        vis_image = vis_image.convert("RGB")

        # 6. 保存结果
        try:
            temp_filename = f"vis_{session_id}_page{page_idx}.jpg"
            temp_path = os.path.join(self.config.get('output_dir', 'temp/results'), temp_filename)
            os.makedirs(os.path.dirname(temp_path), exist_ok=True)
            vis_image.save(temp_path, quality=85)
            abs_path = os.path.abspath(temp_path)
            logger.info(f"！！！图片绝对路径！！！: {abs_path}")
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
        import sys

        session_id = f"{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
        print(f"→ session_id: {session_id}", flush=True)

        request_data = request.get_json()
        dmc_id = request_data.get("dmc_id")
        bucket = request_data.get("bucket", self.config["default_bucket"])
        token = request.headers.get("token")

        print(f"→ 请求参数: dmc_id={dmc_id}, bucket={bucket}", flush=True)
        sys.stdout.flush()

        def generate_events():
            # ⚠️ 关键：生成器内部也要强制刷新
            import sys
            print("=" * 100, flush=True)
            print("!!! generate_events 生成器开始执行 !!!", flush=True)
            sys.stdout.flush()

            try:
                print("→ 开始文件大小检查...", flush=True)
                sys.stdout.flush()

                # 检查文件大小
                dmcutil = DmcUtil()
                file_size = self._get_file_size_with_retry(dmcutil, dmc_id, bucket)

                print(f"→ 文件大小: {file_size}", flush=True)
                sys.stdout.flush()

                if file_size == -1:
                    print("→ 无法获取文件大小", flush=True)
                    yield self._format_sse_event(session_id, "failed",
                                                 {"failed_info": "服务端繁忙，多次调用无法获取文件大小"})
                    return
                elif file_size > kz_file_limit_size:
                    print("→ 文件过大", flush=True)
                    yield self._format_sse_event(session_id, "failed",
                                                 {"failed_info": "文件过大无法解析"})
                    return

                print("→ 开始子线程处理...", flush=True)
                sys.stdout.flush()

                # 在子线程中处理
                process_complete = threading.Event()
                results = {}
                error_msg = None

                def process_pic_wrapper():
                    nonlocal results, error_msg
                    import sys
                    import traceback

                    # 强制刷新输出
                    print("=" * 100)
                    print("!!! 子线程 process_pic_wrapper 开始执行 !!!")
                    print("=" * 100)
                    sys.stdout.flush()
                    sys.stderr.flush()

                    try:
                        logger.info(f"开始进行图纸内容识别")
                        print(f"→ 开始调用 post_process, session_id={session_id}")
                        sys.stdout.flush()

                        results = self.post_process(session_id, dmc_id, bucket, token)

                        print(f"→ post_process 返回成功")
                        sys.stdout.flush()
                        logger.info(f"图纸内容识别完成")

                    except Exception as e:
                        error_msg = str(e)
                        print(f"✗ 子线程错误: {e}")
                        traceback.print_exc()
                        sys.stdout.flush()
                        sys.stderr.flush()
                        logger.error(f"图纸内容识别失败: {e}", exc_info=True)
                    finally:
                        print("→ 子线程执行结束")
                        sys.stdout.flush()
                        process_complete.set()

                processing_thread = threading.Thread(target=process_pic_wrapper, daemon=True)
                processing_thread.start()

                print("→ 子线程已启动，等待完成...", flush=True)
                sys.stdout.flush()

                # 发送心跳
                heartbeat_count = 0
                while not process_complete.is_set():
                    heartbeat_count += 1
                    print(f"→ 发送心跳 #{heartbeat_count}", flush=True)
                    sys.stdout.flush()
                    yield self._format_sse_event(session_id, "heartbeat", {})
                    process_complete.wait(kz_heartbeat_interval)

                if error_msg:
                    print(f"→ 处理出错: {error_msg}", flush=True)
                    raise Exception(error_msg)

                processing_thread.join()

                print("→ 处理完成，发送结果...", flush=True)
                sys.stdout.flush()

                yield self._format_sse_event(session_id, "message", results)
                yield self._format_sse_event(session_id, "SUCCESS", "所有解析结果已发送完成")

                print("→ 所有事件已发送", flush=True)
                sys.stdout.flush()

            except Exception as e:
                print(f"✗ generate_events 错误: {e}", flush=True)
                import traceback
                traceback.print_exc()
                sys.stdout.flush()
                yield self._format_sse_event(session_id, "failed", str(e))

        print("→ 返回 SSE Response...", flush=True)
        sys.stdout.flush()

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

    def call_kz_recognize_with_order(self, grouped_images, bucket, token, session_id=None):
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

            # 收集 text
            for item in grouped_images.get('text', []):
                # 【修改】解包 page
                if isinstance(item, tuple) and len(item) >= 5:
                    img, original_order, seg_info, order_display, page = item
                    context_items.append({
                        'page': page,  # 存入
                        'original_order': original_order,
                        'type': 'text',
                        'image': img,
                        'seg_info': seg_info
                    })

            # 收集 table
            for item in grouped_images.get('table', []):
                # 【修改】解包 page
                if isinstance(item, tuple) and len(item) >= 4:
                    img, original_order, order_display, page = item
                    context_items.append({
                        'page': page,  # 存入
                        'original_order': original_order,
                        'type': 'table',
                        'image': img,
                        'seg_info': None
                    })

            # 【关键修改】排序：先 page，后 original_order
            context_items.sort(key=lambda x: (x['page'], x['original_order']))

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
                # 【修改】解包 page
                if isinstance(item, tuple) and len(item) >= 5:
                    img, original_order, seg_info, order_display, page = item
                    original_type = seg_info.get('original_category', 'text')

                    outside_items.append({
                        'page': page,  # 存入
                        'original_order': original_order,
                        'type': original_type,
                        'image': img,
                        'seg_info': seg_info
                    })

            # 【关键修改】排序：先 page，后 original_order
            outside_items.sort(key=lambda x: (x['page'], x['original_order']))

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

            # ========== 5. 保存图片（新增）==========
            # try:
            #     save_dir, saved_count = self._save_downstream_images(downstream_data, session_id)
            #     logger.info(f"downstream_data 图片已保存到: {save_dir}")
            # except Exception as e:
            #     logger.warning(f"保存 downstream_data 图片失败（不影响主流程）: {e}")

            # ========== 6. 调用下游接口 ==========
            from web.api.kz_tools_api import kz_recognize
            result = kz_recognize(downstream_data, bucket, token)

            return result

        except Exception as e:
            logger.error(f"调用下游接口失败: {str(e)}", exc_info=True)
            return {"error": f"调用下游接口失败: {str(e)}"}

    def _save_downstream_images(self, downstream_data, session_id):
        """保存 downstream_data 中的所有图片用于调试"""
        import os
        from PIL import Image
        import time

        # 创建保存目录
        save_dir = os.path.join(
            self.config.get('output_dir', 'temp/results'),
            'downstream_images',
            session_id or f"batch_{int(time.time())}"
        )
        os.makedirs(save_dir, exist_ok=True)

        logger.info(f"========== 保存 downstream_data 图片 ==========")
        logger.info(f"保存目录: {save_dir}")

        saved_count = 0

        # 1. 处理 context 中的内容（表格图片 + 文本）
        if 'context' in downstream_data:
            context_dir = os.path.join(save_dir, 'context')
            os.makedirs(context_dir, exist_ok=True)

            for item in downstream_data['context']:
                if isinstance(item, dict):
                    idx = item.get('idx', saved_count + 1)
                    item_type = item.get('type', 'unknown')
                    content = item.get('content')

                    if item_type == 'table' and isinstance(content, Image.Image):
                        # 保存表格图片
                        filename = f"idx{idx:03d}_table.jpg"
                        filepath = os.path.join(context_dir, filename)
                        content.save(filepath, format='JPEG', quality=95)
                        saved_count += 1
                        logger.info(f"  ✓ 保存: context/{filename}, 尺寸: {content.size}")

                    elif item_type == 'text' and isinstance(content, str):
                        # 保存文本内容
                        filename = f"idx{idx:03d}_text.txt"
                        filepath = os.path.join(context_dir, filename)
                        with open(filepath, 'w', encoding='utf-8') as f:
                            f.write(content)
                        saved_count += 1
                        preview = content[:50].replace('\n', ' ') + ('...' if len(content) > 50 else '')
                        logger.info(f"  ✓ 保存: context/{filename}, 内容: {preview}")

        # 2. 处理 outside 中的内容（表格图片 + 文本）
        if 'outside' in downstream_data:
            outside_dir = os.path.join(save_dir, 'outside')
            os.makedirs(outside_dir, exist_ok=True)

            for item in downstream_data['outside']:
                if isinstance(item, dict):
                    idx = item.get('idx', saved_count + 1)
                    item_type = item.get('type', 'unknown')
                    content = item.get('content')

                    if item_type == 'table' and isinstance(content, Image.Image):
                        # 保存表格图片
                        filename = f"idx{idx:03d}_table.jpg"
                        filepath = os.path.join(outside_dir, filename)
                        content.save(filepath, format='JPEG', quality=95)
                        saved_count += 1
                        logger.info(f"  ✓ 保存: outside/{filename}, 尺寸: {content.size}")

                    elif item_type == 'text' and isinstance(content, str):
                        # 保存文本内容
                        filename = f"idx{idx:03d}_text.txt"
                        filepath = os.path.join(outside_dir, filename)
                        with open(filepath, 'w', encoding='utf-8') as f:
                            f.write(content)
                        saved_count += 1
                        preview = content[:50].replace('\n', ' ') + ('...' if len(content) > 50 else '')
                        logger.info(f"  ✓ 保存: outside/{filename}, 内容: {preview}")

        # 3. 处理其他类别的图片
        other_categories = [
            'poumian', 'gongzhuang', 'hengpou', 'kezi', 'keziw',
            'quxian', 'quxian_s', 'tuyou', 'strength', 'other_zhuangzhi'
        ]

        for category in other_categories:
            if category in downstream_data and downstream_data[category]:
                category_dir = os.path.join(save_dir, category)
                os.makedirs(category_dir, exist_ok=True)

                for idx, img in enumerate(downstream_data[category], 1):
                    if isinstance(img, Image.Image):
                        filename = f"{idx:03d}.jpg"
                        filepath = os.path.join(category_dir, filename)
                        img.save(filepath, format='JPEG', quality=95)
                        saved_count += 1
                        logger.info(f"  ✓ 保存: {category}/{filename}, 尺寸: {img.size}")

        # 4. 处理控制点表格
        if 'control_table' in downstream_data:
            img = downstream_data.get('control_table')
            if isinstance(img, Image.Image):
                filename = "control_table.jpg"
                filepath = os.path.join(save_dir, filename)
                img.save(filepath, format='JPEG', quality=95)
                saved_count += 1
                logger.info(f"  ✓ 保存: {filename}, 尺寸: {img.size}")

        # 5. 保存汇总信息
        summary_path = os.path.join(save_dir, '_summary.txt')
        with open(summary_path, 'w', encoding='utf-8') as f:
            f.write(f"Session ID: {session_id}\n")
            f.write(f"保存时间: {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write(f"总计保存: {saved_count} 个文件\n")
            f.write("\n========== 各类别统计 ==========\n")

            # context 统计
            if 'context' in downstream_data:
                text_count = sum(1 for item in downstream_data['context']
                                 if isinstance(item, dict) and item.get('type') == 'text')
                table_count = sum(1 for item in downstream_data['context']
                                  if isinstance(item, dict) and item.get('type') == 'table')
                f.write(f"context: {len(downstream_data['context'])} 项 (text={text_count}, table={table_count})\n")

            # outside 统计
            if 'outside' in downstream_data:
                text_count = sum(1 for item in downstream_data['outside']
                                 if isinstance(item, dict) and item.get('type') == 'text')
                table_count = sum(1 for item in downstream_data['outside']
                                  if isinstance(item, dict) and item.get('type') == 'table')
                f.write(f"outside: {len(downstream_data['outside'])} 项 (text={text_count}, table={table_count})\n")

            # 其他类别统计
            for category in other_categories:
                if category in downstream_data and downstream_data[category]:
                    f.write(f"{category}: {len(downstream_data[category])} 张图片\n")

            if 'control_table' in downstream_data and downstream_data['control_table']:
                f.write(f"control_table: 1 张图片\n")

        logger.info(f"========== 共保存 {saved_count} 个文件 ==========")
        return save_dir, saved_count
