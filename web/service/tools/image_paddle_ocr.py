# -*- coding: utf-8 -*-

from app.service.tools.PaddleOCR.paddleocr import PaddleOCR
import time
import logging

# 设置 PaddleOCR 日志级别为 WARNING 及以上，屏蔽 DEBUG 和 INFO
# logging.getLogger("ppocr").setLevel(logging.WARNING)
#
# # 或者直接设置到更高级别，如 ERROR 只保留错误信息
# logging.getLogger("ppocr").setLevel(logging.ERROR)

def get_images_ocr(img, use_angle_cls, cls_model_dir, det_model_dir, rec_model_dir, lang):
    """
    paddleocr识别图片结果

    :param img: 输入图像的路径
    :return: ocr识别文本
    """
    print(f"Processing image: {img}")

    t1 = time.time()
    # 配置PaddleOCR
    # det_limit_side_len：输入图像的最大边长限制32的倍数。长度大于2600 03的单号错误  2592可以 2016也可以
    # det_db_unclip_ratio越大检测框越大。
    # use_dilation=True，可以增强对复杂形状检测的敏感度。
    # det_db_unclip_ratio = 1.5 02那张单价识别错误，只能是1.1
    # drop_score降低保留更多低置信度的识别结果进行后续分析。
    ocr = PaddleOCR(use_angle_cls=use_angle_cls,
                    cls_model_dir=cls_model_dir,
                    det_model_dir=det_model_dir,
                    rec_model_dir=rec_model_dir,
                    lang=lang,
                    # det_limit_side_len=det_limit_side_len,
                    # det_db_unclip_ratio=det_db_unclip_ratio,
                    # use_dilation=use_dilation,
                    # det_db_score_mode=det_db_score_mode,
                    # det_db_box_thresh=0.3
                    )
    result = ocr.ocr(img, cls=use_angle_cls)

    t2 = time.time()
    print(f"ocr time {t2 - t1}")

    ppocr_res = []  # 存储所有结果
    for idx in range(len(result)):
        res = result[idx]

        # Check if res is not None before iterating
        if res is not None:
            # for line in res:
            #   f.write(line[1][0] + "\n")
            # 1、逐行输出识别结果，含位置坐标，提取的信息， 识别字块对应的置信度
            for line in res:
                # print(f"Debug: line={line}")  # 调试用，查看数据结构
                # 提取坐标和信息
                location = line[0]  # 坐标信息
                text = line[1][0]  # 识别的文字信息
                # confidence = line[1][1]  # 置信度

                # 构造结果字典
                result_dict = {
                    "text": text,
                    "location": location
                }
                ppocr_res.append(result_dict)
        else:
            print(f"Warning: No OCR result for image {idx}")

    return ppocr_res
