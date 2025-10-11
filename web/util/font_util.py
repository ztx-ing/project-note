# app/util/font_util.py
import os
import logging
from PIL import ImageFont

logger = logging.getLogger('SectionToolingAPI')

class FontLoader:
    def __init__(self, font_path="arial.ttf", font_size=24):
        self.font_path = font_path
        self.font_size = font_size
        self.font = self._load_font()

    def _load_font(self):
        """加载字体，失败时使用默认字体"""
        try:
            if os.path.exists(self.font_path):
                font = ImageFont.truetype(self.font_path, self.font_size)
                logger.info(f"成功加载字体: {self.font_path}")
            else:
                font = ImageFont.load_default()
                logger.warning(f"字体文件不存在，使用默认字体: {self.font_path}")
            return font
        except Exception as e:
            logger.error(f"加载字体失败: {str(e)}，使用默认字体")
            return ImageFont.load_default()