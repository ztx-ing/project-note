# app/util/image_util.py
import logging
from PIL import Image, ImageDraw, ImageFont

logger = logging.getLogger('SectionToolingAPI')

def draw_detections(image, detections, box_colors, font):
    """
    在图像上绘制检测框和标签
    :param image: PIL图像对象
    :param detections: 检测结果列表
    :param box_colors: 边界框颜色配置
    :param font: 使用的字体
    :return: 绘制后的PIL图像
    """
    draw = ImageDraw.Draw(image)

    for det in detections:
        class_name = det["class_name"]
        confidence = det["confidence"]
        bbox = det["bbox"]

        # 获取颜色
        color = box_colors.get(class_name, "green")

        # 绘制边界框
        draw.rectangle(bbox, outline=color, width=3)

        # 创建标签文本
        label = f"{class_name}: {confidence:.2f}"

        # 计算文本位置
        text_position = (bbox[0] + 5, bbox[1] + 5)

        # 绘制文本背景
        text_bbox = draw.textbbox(text_position, label, font=font)
        draw.rectangle(text_bbox, fill=color)

        # 绘制文本
        draw.text(text_position, label, fill="white", font=font)

    return image