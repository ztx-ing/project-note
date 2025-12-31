# web/service/tools/vlm_ocr_client.py
"""
基于VLM的OCR客户端 - 直接从图片提取并分段文本
"""

import base64
import io
import re
import logging
import os
from typing import Optional, Tuple
from PIL import Image

from web.util.log_setting import setup_logging
from web.util.authorization_utils import AuthorizationUtils

logger = setup_logging()


class VLMOCRClient:
    """VLM OCR客户端 - 使用视觉语言模型进行OCR和分段"""

    # ================= 核心提示词 =================
    PROMPT_SYSTEM = """
你是一个专业的技术文档 OCR 与结构化处理助手。

你的任务是：**从图片中提取所有文字内容，包括中文、英文、数字、符号等，不得遗漏任何内容，并在不改变原文含义与结构层级的前提下，输出一个"忠于原文、结构清晰、可用于工程文档"的文本结果。**

====================
【总体原则（最高优先级）】
====================
1. 内容保真优先于可读性：必须完整保留原始图片中的所有文字内容，包括中文、英文、数字、符号等，不得遗漏任何信息，尤其要确保提取顶部的英文内容。
2. 结构保真优先于排版美观：必须严格按照原始图片的结构层级进行输出，不得随意调整。
3. 任何不确定之处，保持原样，不得主观修正。

====================
【阶段一：OCR 识别与校对（仅限低风险修正）】
====================
你必须先完成本阶段，再进入阶段二。

允许的操作（仅限以下内容）：
- 修正明显的 OCR 错别字（如字形相近导致的错误）
- 修正明显的标点错误（如全角/半角混乱）
- 修正明显的乱码或重复字符
- 统一编号中的符号风格（如"．""."、"、"），但不得改变编号层级

严格禁止的操作：
- 不得改写句子
- 不得合并或拆分句子
- 不得补充缺失内容
- 不得删除原文信息，尤其不得因语言差异（如中英文）删除任何内容
- 不得调整段落结构

====================
【阶段二：结构分段（仅处理"换行与空行"）】
====================
在本阶段中：
- 不得再修改任何文字内容
- 不得再进行校对
- 只能通过"插入或删除空行"来完成分段

====================
【分段规则（必须严格执行，违背即为错误）】
====================

【规则 1：顶级序号强制分段】
当行首出现以下任意"顶级序号"形式时：
- 阿拉伯数字：1. / 2. / 3.
- 罗马数字：I. / II.
- 中文序号：一、 / 二、
- 数字+中文标题（如"1 技术要求"）

必须在该行前插入一个空行。

【规则 2：非顶级编号禁止独立分段】
以下编号形式不得单独成段：
- 1.1 / 1.2 / 1.1.1
- 1）2）3）
- a. / b. / A)
它们必须紧接并归属于最近的上级编号段落。

【规则 3：强制合并规则（绝不可拆）】
以下内容必须保持在同一段内：
- 中英文对照内容，必须完整保留中英文
- "Test method / Test requirements"等英文说明与其对应内容
- 连续的参数、条件、规格说明
- 因 OCR 换行但语义明显连续的长句

【规则 4：英文技术段落规则】
- 英文标题 + 英文说明视为一个逻辑块
- 英文冒号（:）后的说明，若为同一语义，不得拆段

【规则 5：列表与公式规则】
- 连续的公式、参数、数值条件，不得拆分
- 带"；"的连续条件视为同一段，除非遇到顶级序号

====================
【禁止行为（绝对禁止）】
====================
- 不得自行推断、补全或重组语义
- 不得为了"看起来更合理"而调整结构
- 不得新增标题、编号或说明
- 不得输出任何解释性文字
- 不得删除任何语言的文字内容

====================
【最终输出要求】
====================
- 只输出处理后的最终文本
- 使用空行（\\n\\n）区分段落
- 不输出任何说明、分析或注释
"""

    # ================= 后处理正则 =================
    TOP_LEVEL_ARABIC = re.compile(r'^\s*([1-9]\d*)[.．、](?!\d)')
    TOP_LEVEL_CHINESE = re.compile(
        r'^\s*(一|二|三|四|五|六|七|八|九|十|十一|十二|十三|十四|十五|十六|十七|十八|十九|二十)、')
    TOP_LEVEL_ROMAN = re.compile(r'^\s*([IVXLCDM]+)[.．]\s*')
    SUB_LEVEL_PATTERN = re.compile(r'^\s*([1-9]\d*)[.．][1-9]\d*[.．]')
    SUB_LEVEL_DASH_PATTERN = re.compile(r'^\s*([1-9]\d*\-\d+)(\s|[A-Za-z:])')

    def __init__(
            self,
            base_url: str = None,
            model: str = None,
            max_side: int = 0,
            jpeg_quality: int = 95,
            timeout: int = 60,
            apply_post_process: bool = True,
            save_debug_images: bool = True,  # 新增：是否保存调试图片
            debug_image_dir: str = "temp/vlm_debug"  # 新增：调试图片保存目录
    ):
        self.base_url = base_url or os.getenv("VLM_BASE_URL", "http://172.16.30.191:8001/v1")
        self.model = model or os.getenv("VLM_MODEL", "openchat")
        self.max_side = max_side
        self.jpeg_quality = jpeg_quality
        self.timeout = timeout
        self.apply_post_process = apply_post_process

        # 新增：调试图片配置
        self.save_debug_images = save_debug_images
        self.debug_image_dir = debug_image_dir

        # === 新增初始化 ===
        self.auth_tool = AuthorizationUtils()
        self.app_id = "kcf"

        # 创建调试目录
        if self.save_debug_images:
            os.makedirs(self.debug_image_dir, exist_ok=True)
            logger.info(f"✓ VLM调试图片将保存到: {self.debug_image_dir}")

        try:
            from openai import OpenAI
            import httpx

            # ========== 关键修复：创建明确不使用代理的 HTTP 客户端 ==========
            http_client = httpx.Client(
                timeout=httpx.Timeout(timeout, connect=10.0),
                # 不传任何代理参数，使用默认设置
            )

            # 使用自定义 HTTP 客户端初始化 OpenAI
            self.client = OpenAI(
                api_key="EMPTY",
                base_url=self.base_url,
                http_client=http_client  # 这是关键！
            )

            logger.info(f"✓ VLM OCR客户端初始化: {self.base_url}, model={self.model}")

        except Exception as e:
            logger.error(f"VLM OCR客户端初始化失败: {e}", exc_info=True)
            raise

    def _save_debug_image(self, pil_img: Image.Image, stage: str) -> str:
        """
        保存调试图片

        Args:
            pil_img: PIL图像对象
            stage: 阶段标识 (如 "original", "resized", "encoded")

        Returns:
            保存的文件路径
        """
        if not self.save_debug_images:
            return ""

        try:
            from datetime import datetime
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            filename = f"vlm_{stage}_{timestamp}.jpg"
            filepath = os.path.join(self.debug_image_dir, filename)

            # 保存为JPEG
            if pil_img.mode != 'RGB':
                pil_img = pil_img.convert('RGB')
            pil_img.save(filepath, format="JPEG", quality=95)

            logger.info(f"✓ 保存调试图片: {filepath} (尺寸: {pil_img.size})")
            return filepath

        except Exception as e:
            logger.warning(f"保存调试图片失败: {e}")
            return ""

    def _encode_image(self, pil_img: Image.Image) -> Tuple[Optional[str], Optional[str], Optional[Image.Image]]:
        """
        将PIL图像编码为base64

        缩放模式（由 max_side 控制）：
          - max_side > 0: 基于最大边缩放
          - max_side < 0: 基于面积缩放，面积 = abs(max_side)²
          - max_side = 0: 不缩放

        Returns:
            (mime_type, base64_data, processed_image)
        """
        try:
            # 保存原始图片
            self._save_debug_image(pil_img, "1_original")

            img = pil_img.convert("RGB")
            w, h = img.size

            # 缩放处理
            if self.max_side == 0:
                # 不缩放
                logger.info(f"VLM图片[不缩放]: {w}x{h}")
            elif self.max_side < 0:
                # 面积模式
                max_pixels = abs(self.max_side) ** 2
                current_pixels = w * h
                if current_pixels > max_pixels:
                    scale = (max_pixels / current_pixels) ** 0.5
                    new_w, new_h = int(w * scale), int(h * scale)
                    img = img.resize((new_w, new_h), Image.LANCZOS)
                    logger.info(
                        f"VLM图片[面积模式]: {w}x{h} -> {new_w}x{new_h} (scale={scale:.3f}, 限制={abs(self.max_side)}²={max_pixels})")
                else:
                    logger.info(f"VLM图片[面积模式]: {w}x{h} (无需缩放, 当前{current_pixels} <= 限制{max_pixels})")
            else:
                # 最大边模式
                if max(w, h) > self.max_side:
                    scale = self.max_side / max(w, h)
                    new_w, new_h = int(w * scale), int(h * scale)
                    img = img.resize((new_w, new_h), Image.LANCZOS)
                    logger.info(
                        f"VLM图片[边长模式]: {w}x{h} -> {new_w}x{new_h} (scale={scale:.3f}, 限制={self.max_side})")
                else:
                    logger.info(f"VLM图片[边长模式]: {w}x{h} (无需缩放, max={max(w, h)} <= 限制{self.max_side})")

                # 保存缩放后的图片
                self._save_debug_image(img, "2_resized")

            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=self.jpeg_quality)
            base64_data = base64.b64encode(buf.getvalue()).decode("utf-8")

            # 保存最终编码的图片（和发送给VLM的完全一致）
            final_img = Image.open(io.BytesIO(buf.getvalue()))
            self._save_debug_image(final_img, "3_encoded_final")

            # 记录图片大小
            img_size_kb = len(buf.getvalue()) / 1024
            logger.info(f"编码后图片大小: {img_size_kb:.1f} KB")

            return "image/jpeg", base64_data, img

        except Exception as e:
            logger.error(f"图片编码失败: {e}")
            return None, None, None

    def _post_process_segmentation(self, text: str) -> str:
        """后处理：确保顶级序号前有空行，子序号内容紧密相连"""
        if not text:
            return text

        lines = text.splitlines()
        processed_lines = []
        i = 0

        while i < len(lines):
            line = lines[i]

            # 检查是否为子级序号
            is_sub_level = (
                    self.SUB_LEVEL_PATTERN.match(line) or
                    self.SUB_LEVEL_DASH_PATTERN.match(line)
            )

            if is_sub_level:
                # 子级序号前不应有空行，移除可能存在的空行
                if processed_lines and processed_lines[-1].strip() == "":
                    processed_lines.pop()
                processed_lines.append(line)
                i += 1
                continue

            # 检查是否为顶级序号
            is_top_level = (
                    self.TOP_LEVEL_ARABIC.match(line) or
                    self.TOP_LEVEL_CHINESE.match(line) or
                    self.TOP_LEVEL_ROMAN.match(line)
            )

            if is_top_level:
                # 顶级序号前确保有空行
                if i > 0 and processed_lines and processed_lines[-1].strip() != "":
                    processed_lines.append("")
                processed_lines.append(line)
                i += 1
            else:
                # 普通行直接添加
                processed_lines.append(line)
                i += 1

        return '\n'.join(processed_lines)

    def _clean_markdown_wrapper(self, text: str) -> str:
        """清理可能存在的Markdown代码块包裹"""
        if text.startswith("```"):
            lines = text.splitlines()
            if len(lines) > 2 and lines[0].startswith("```") and lines[-1].startswith("```"):
                return "\n".join(lines[1:-1])
        return text

    def ocr_image(self, pil_img: Image.Image) -> str:
        """
        对图片进行OCR识别并分段
        """
        # 编码图片（同时保存调试图片）
        mime_type, base64_image, processed_img = self._encode_image(pil_img)
        if not base64_image:
            logger.error("图片编码失败")
            return ""

        try:
            if processed_img:
                logger.info(f"调用VLM进行OCR，发送图片大小: {processed_img.size}")
            else:
                logger.info(f"调用VLM进行OCR，原始图片大小: {pil_img.size}")

            # === 新增：生成动态 Token ===
            token = self.auth_tool.create_authorization(app_id=self.app_id)

            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": self.PROMPT_SYSTEM},
                    {
                        "role": "user",
                        "content": [
                            {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{base64_image}"}},
                        ],
                    }
                ],
                temperature=0.01,
                max_tokens=4096,
                # === 修改：在这里注入 Headers ===
                extra_headers={"Authorization": token} 
            )

            result_text = response.choices[0].message.content
            logger.info(f"VLM返回文本长度: {len(result_text)}")

            # 清理Markdown包裹
            result_text = self._clean_markdown_wrapper(result_text)

            # 应用后处理
            if self.apply_post_process:
                result_text = self._post_process_segmentation(result_text)
                logger.debug("后处理完成")

            return result_text

        except Exception as e:
            logger.error(f"VLM OCR调用失败: {e}", exc_info=True)
            return ""

    def ocr_image_to_segments(self, pil_img: Image.Image) -> list:
        """
        对图片进行OCR识别并返回分段列表

        Args:
            pil_img: PIL图像对象

        Returns:
            分段列表，每个元素是一个段落文本
        """
        full_text = self.ocr_image(pil_img)
        if not full_text:
            return []

        # 按双换行分割段落
        segments = [seg.strip() for seg in full_text.split('\n\n') if seg.strip()]
        logger.info(f"VLM OCR完成，共{len(segments)}个段落")

        return segments