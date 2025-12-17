# web/service/tools/llm_segmenter.py
"""
基于LLM的文本分段器 - JSON结构化输出版
"""

import logging
import os
import json
from typing import List, Tuple

logger = logging.getLogger(__name__)


class LLMSegmenter:
    # ========== 使用JSON Schema约束输出 ==========
    SYSTEM_PROMPT = """你是文本分段助手。分析输入文本，找出应该分段的位置。

**任务：识别哪些行是顶级标题（应该单独成段）**

顶级标题特征：
- 有数字编号：1. 2. 3. 或 1、2、3、
- 有字母编号：A. B. 或 (a) (b)
- 有中文编号：一、二、三、
- 行间距明显变大（gap > 30）
- 或者明显的主题转换

子级标题（不分段）：
- 1.1 2.1 3.1 这种
- 间距很小（gap < 20）

**输出格式（必须是JSON）：**
{
  "segments": [
    {"start_line": 0, "reason": "试验说明是标题"},
    {"start_line": 1, "reason": "1.是顶级编号"},
    {"start_line": 2, "reason": "2.是顶级编号"},
    {"start_line": 11, "reason": "3.是顶级编号"}
  ]
}

start_line是行号（从0开始），reason是分段理由。
只输出JSON，不要任何其他内容。"""

    def __init__(self, base_url: str = None, model: str = None):
        self.base_url = base_url or os.getenv("LLM_BASE_URL", "http://localhost:8088/v1")
        self.model = model or os.getenv("LLM_MODEL", "Qwen/Qwen3-8B-AWQ")

        try:
            from openai import OpenAI
            self.client = OpenAI(api_key="EMPTY", base_url=self.base_url)
            logger.info(f"✓ LLM分段器初始化: {self.base_url}")
        except Exception as e:
            logger.error(f"LLM分段器初始化失败: {e}")
            raise

    def split_with_coords(self, ocr_result: List[Tuple]) -> str:
        """分段入口"""
        if not ocr_result:
            return ""

        # 构建带行号的输入
        input_lines = []
        for i, item in enumerate(ocr_result):
            text = item[0]
            bbox = item[2] if len(item) >= 3 and item[2] else None

            if bbox:
                y = int(bbox[1])
                indent = int(bbox[0])
                gap = 0  # 简化，不计算gap
                input_lines.append(f"[行{i}, y={y}, indent={indent}] {text}")
            else:
                input_lines.append(f"[行{i}] {text}")

        input_text = "\n".join(input_lines)

        # 调用LLM获取分段指令
        segment_points = self._call_llm_for_segments(input_text, len(ocr_result))

        # 根据分段指令重组文本
        return self._rebuild_text(ocr_result, segment_points)

    def _call_llm_for_segments(self, input_text: str, total_lines: int):
        """调用LLM获取分段点"""
        logger.info(f"========== LLM输入 ==========")
        logger.info(f"{input_text[:800]}...")

        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": self.SYSTEM_PROMPT},
                    {"role": "user", "content": input_text}
                ],
                temperature=0,
                response_format={"type": "json_object"},  # 强制JSON输出
                max_tokens=2000,
            )

            result = response.choices[0].message.content.strip()
            logger.info(f"========== LLM输出 ==========")
            logger.info(f"{result}")

            # 解析JSON
            data = json.loads(result)
            segments = data.get('segments', [])

            # 验证和修正
            valid_segments = []
            for seg in segments:
                line_num = seg.get('start_line', -1)
                if 0 <= line_num < total_lines:
                    valid_segments.append(line_num)
                    logger.info(f"✓ 分段点: 行{line_num} - {seg.get('reason', '')}")

            # 去重并排序
            valid_segments = sorted(set(valid_segments))

            logger.info(f"✓ 共{len(valid_segments)}个分段点")
            return valid_segments

        except json.JSONDecodeError as e:
            logger.error(f"LLM返回非JSON格式: {e}")
            # 回退：简单规则分段
            return self._fallback_simple_split(input_text)
        except Exception as e:
            logger.error(f"LLM调用失败: {e}")
            raise

    def _rebuild_text(self, ocr_result, segment_points):
        """根据分段点重组文本"""
        if not segment_points:
            # 没有分段点，返回全部文本
            return "\n".join([item[0] for item in ocr_result])

        segments = []
        current_segment = []

        for i, item in enumerate(ocr_result):
            if i in segment_points and current_segment:
                # 遇到分段点，保存当前段落
                segments.append("\n".join(current_segment))
                current_segment = [item[0]]
            else:
                current_segment.append(item[0])

        # 保存最后一段
        if current_segment:
            segments.append("\n".join(current_segment))

        return "\n\n".join(segments)

    def _fallback_simple_split(self, input_text):
        """回退方案：简单规则"""
        logger.warning("使用回退方案：简单规则分段")

        lines = input_text.split('\n')
        segment_points = [0]  # 第一行总是分段点

        import re
        for i, line in enumerate(lines):
            # 提取实际文本（去掉行号标记）
            text = re.sub(r'^\[行\d+.*?\]\s*', '', line).strip()

            # 简单规则：数字开头
            if re.match(r'^\d+[\.\、\)]', text):
                segment_points.append(i)

        return segment_points

    def split_plain_text(self, text: str) -> str:
        """纯文本分段（不带坐标）"""
        # 转换为带行号的格式
        lines = text.split('\n')
        input_lines = [f"[行{i}] {line}" for i, line in enumerate(lines)]
        input_text = "\n".join(input_lines)

        # 模拟ocr_result格式
        ocr_result = [(line, 1.0, None) for line in lines]
        segment_points = self._call_llm_for_segments(input_text, len(lines))

        return self._rebuild_text(ocr_result, segment_points)