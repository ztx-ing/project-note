# from Crypto.SelfTest.Cipher.test_CFB import file_name
from flask import Blueprint, request, Response
import json
from web.llm.kz_service import VLChatManager
import base64
import requests
from web.service.tools.kz_section_tooling_detector_service import KZSectionToolingService
import io

from web.api.kz_api_zixuan.kz_tech_pdfparse.kz_dmc_service import DmcUtil
# from web.util.dmc_util import DmcUtil
from web.util.log_setting import setup_logging

from config import iam_url, iam_token_analyze, iam_app_token
logger = setup_logging()
kz = Blueprint('kz', __name__)


def get_tenantId(token):
    url = iam_url + iam_token_analyze
    headers = {'digi-middleware-auth-app': iam_app_token, 'digi-middleware-auth-user': token,
               'Content-Type': 'application/json'}
    response = requests.post(url, headers=headers)
    tenantId= json.loads(response.text).get('tenantId')
    return tenantId

def kz_sp(pic):
    buffered = io.BytesIO()
    pic.save(buffered, format="PNG")
    img_bytes = buffered.getvalue()
    pic_b64 = base64.b64encode(img_bytes).decode('utf-8')
    # 获取数据
    try:
        sys = ""
        prompt = "你是一位经验丰富的工业CAD图纸识别专家，特别擅长识别缓冲块相关的结构图,请帮我分析这个图"
        vl_chat_manager = VLChatManager()
        res = vl_chat_manager.get_response(sys, prompt, pic_b64, "sp_sft")
        res_json = json.loads(res)
        sp_key_mapping = {
            "最大外径": "buffer_block_max_outer_diameter",
            "自由高度": "buffer_block_free_height",
            "最小内径": "buffer_block_min_inner_diameter"
        }
        result = {sp_key_mapping[key]: value for key, value in res_json.items()}
        return result
    except Exception as e:
        result = {
            "success": False,
            "message": "解析竖剖图错误",
            "data": ""
        }
        return result

def kz_gz(pic):
    # 获取数据
    buffered = io.BytesIO()
    pic.save(buffered, format="PNG")
    img_bytes = buffered.getvalue()
    pic_b64 = base64.b64encode(img_bytes).decode('utf-8')
    try:
        sys = ""
        prompt = "你是一位经验丰富的工业CAD图纸识别专家，特别擅长识别缓冲块相关的结构图,请帮我分析这个图"
        vl_chat_manager = VLChatManager()
        res_num = vl_chat_manager.get_response(sys, prompt, pic_b64, "gz_num_sft")
        res_sign= vl_chat_manager.get_response(sys, prompt, pic_b64, "gz_sign_sft")
        res_num_json,res_sign_json = json.loads(res_num),json.loads(res_sign)
        res_dict = {**res_num_json, **res_sign_json}
        gz_key_mapping = {
            "底杯-内径": "bottom_cup_inner_diameter",
            "底杯-深度": "bottom_cup_depth",
            "活塞杆-外径": "piston_rod_outer_diameter",
            "冲头-外径": "punch_outer_diameter",
            "冲头-内径": "punch_inner_diameter",
            "底杯孔-内径": "bottom_cup_hole_inner_diameter",
            "底杯-最小内径": "bottom_cup_min_inner_diameter",
            "缓冲块是否与底杯固定": "is_buffer_block_fix_bottom_cup",
            "缓冲块是否与活塞杆固定": "is_buffer_block_fix_piston_rod",
            "是否与防尘罩装配": "is_dust_cover_assembly",
            "全包或者半包结构": "full_or_half_pack_structure"
        }
        result = {gz_key_mapping[key]: value for key, value in res_dict.items()}
        return result
    except Exception as e:
        result = {
            "success": False,
            "message": "解析工装图错误",
            "data": ""
        }
        return result

def kz_hp(pic):
    buffered = io.BytesIO()
    pic.save(buffered, format="PNG")
    img_bytes = buffered.getvalue()
    pic_b64 = base64.b64encode(img_bytes).decode('utf-8')
    try:
        sys = ""
        prompt = "你是一位经验丰富的工业CAD图纸识别专家，特别擅长识别缓冲块相关的结构图,请帮我分析这个图"
        vl_chat_manager = VLChatManager()
        res = vl_chat_manager.get_response(sys, prompt, pic_b64, "hp_sft")
        res_json = json.loads(res)
        hp_key_mapping = {
            "最大外径": "buffer_block_max_outer_diameter",
            "最小内径": "buffer_block_min_inner_diameter"
        }
        result = {hp_key_mapping[key]: value for key, value in res_json.items()}
        result["type"] = "底视图"
        return result
    except Exception as e:
        result = {
            "success": False,
            "message": "解析横剖图错误",
            "data": ""
        }
        return result

def kz_qx(pic):
    buffered = io.BytesIO()
    pic.save(buffered, format="PNG")
    img_bytes = buffered.getvalue()
    pic_b64 = base64.b64encode(img_bytes).decode('utf-8')
    try:
        sys = ""
        prompt = "你是一位经验丰富的工业CAD图纸识别专家，特别擅长识别缓冲块相关的结构图,请帮我分析这个图"
        vl_chat_manager = VLChatManager()
        res = vl_chat_manager.get_response(sys, prompt, pic_b64, "qx_sft")
        res_json = json.loads(res)
        qx_key_mapping = {
            "载荷": "load",
            "公差": "tolerance",
            "位移量":"displacement"
        }
        result = [
            {qx_key_mapping[k]: v for k, v in item.items()}
            for item in res_json
        ]
        return result
    except Exception as e:
        result = {
            "success": False,
            "message": "解析横剖图错误",
            "data": ""
        }
        return result

def kz_kezi(pic,bucket,token):
    buffered = io.BytesIO()
    pic.save(buffered, format="PNG")
    buffered.seek(0)
    try:
        file_name='刻字图'
        tenantId=get_tenantId(token)
        res=DmcUtil().upload_file(bucket, file_name, buffered,tenantId)
        return res
    except Exception as e:
        result = {
            "success": False,
            "message": "解析刻字图错误",
            "data": str(e)
        }
        return result
def kz_table(context_data,bucket,token):
    pic=context_data.get("content")
    buffered = io.BytesIO()
    pic.save(buffered, format="PNG")
    img_bytes = buffered.getvalue()
    pic_b64 = base64.b64encode(img_bytes).decode('utf-8')

    try:
        file_name = '表格'
        tenantId = get_tenantId(token)
        buffered.seek(0)  # ✅ 添加这行，重置指针位置
        dmc_res = DmcUtil().upload_file(bucket, file_name, buffered, tenantId)
        sys = """
        你是一款专业的图像识别模型。请你识别输入图像，忽略图像的风格和样式，准确呈现图像内容，识别过程中不要有多余的说明。
        """
        prompt = """
         对于表格对象，请你将其转换为清晰的html格式，严格按照html格式输出，禁止使用markdown。
        对于数学公式或符号对象，请使用latex公式进行表示。
        对于其他非表格对象，利用图中的关键信息对该对象进行详细描述，使用<img> 标签包裹。
        对于检测到文档中的签名和水印，分别用 <signature> 和 <watermark> 标签标记出来。
        """
        vl_chat_manager = VLChatManager()
        res = vl_chat_manager.get_response(sys, prompt, pic_b64, "openchat")
        context_data["content"]=res
        context_data["table_dmc_id"]=dmc_res
        return context_data
    except Exception as e:
        result = {
            "success": False,
            "message": "解析表格图错误",
            "data": ""
        }
        return result
#
def kz_text_paragraph(pic):
    buffered = io.BytesIO()
    pic.save(buffered, format="PNG")
    img_bytes = buffered.getvalue()
    pic_b64 = base64.b64encode(img_bytes).decode('utf-8')
    try:
        sys = ""
        prompt = "你是一位文本提取专家，特别擅长识别文本大段里的信息,请帮我提取文本信息"
        vl_chat_manager = VLChatManager()
        res = vl_chat_manager.get_response(sys, prompt, pic_b64, "openchat")
        result = {
            "content": res
        }
        return result
    except Exception as e:
        result = {
            "success": False,
            "message": "解析文本大段错误",
            "data": ""
        }
        return result


def kz_recognize(data, bucket, token):
    """
    增强版：包含详细日志和错误处理
    """
    # 初始化返回结构
    debug_info = []  # 收集调试信息

    try:
        # 1. 数据获取和验证
        logger.info("========== kz_recognize 开始处理 ==========")
        debug_info.append("开始处理")

        sp_datas = data.get("poumian", [])
        gz_datas = data.get("gongzhuang", [])
        hp_datas = data.get("hengpou", [])
        qx_datas = data.get("quxian", [])
        kezi_datas = data.get("kezi", []) + data.get("keziw", [])
        context_datas = data.get("context", [])
        out_datas = data.get("outside", [])

        logger.info(f"数据统计: 竖剖{len(sp_datas)}个, 工装{len(gz_datas)}个, "
                    f"横剖{len(hp_datas)}个, 曲线{len(qx_datas)}个, "
                    f"刻字{len(kezi_datas)}个, context{len(context_datas)}个, "
                    f"outside{len(out_datas)}个")
        debug_info.append(f"数据数量: sp={len(sp_datas)}, gz={len(gz_datas)}, hp={len(hp_datas)}")

        # 2. 竖剖图处理
        sp_list = []
        if len(sp_datas) > 0:
            for i, sp_data in enumerate(sp_datas):
                try:
                    logger.info(f"处理竖剖图 {i + 1}/{len(sp_datas)}")
                    sp_res = kz_sp(sp_data)
                    sp_list.append(sp_res)
                    logger.info(f"竖剖图{i + 1}处理成功: {sp_res}")
                except Exception as e:
                    logger.error(f"竖剖图{i + 1}处理失败: {str(e)}")
                    debug_info.append(f"竖剖图{i + 1}失败: {str(e)}")
                    sp_list.append({"error": f"竖剖图{i + 1}处理失败: {str(e)}"})
        logger.info(f"竖剖图解析完成，共{len(sp_list)}个结果")

        # 3. 工装图处理
        gz_list = []
        if len(gz_datas) > 0:
            for i, gz_data in enumerate(gz_datas):
                try:
                    logger.info(f"处理工装图 {i + 1}/{len(gz_datas)}")
                    gz_res = kz_gz(gz_data)
                    gz_list.append(gz_res)
                    logger.info(f"工装图{i + 1}处理成功: {gz_res}")
                except Exception as e:
                    logger.error(f"工装图{i + 1}处理失败: {str(e)}")
                    debug_info.append(f"工装图{i + 1}失败: {str(e)}")
                    gz_list.append({"error": f"工装图{i + 1}处理失败: {str(e)}"})
        logger.info(f"工装图解析完成，共{len(gz_list)}个结果")

        # 4. 横剖图处理
        hp_list = []
        if len(hp_datas) > 0:
            for i, hp_data in enumerate(hp_datas):
                try:
                    logger.info(f"处理横剖图 {i + 1}/{len(hp_datas)}")
                    hp_res = kz_hp(hp_data)
                    hp_list.append(hp_res)
                    logger.info(f"横剖图{i + 1}处理成功: {hp_res}")
                except Exception as e:
                    logger.error(f"横剖图{i + 1}处理失败: {str(e)}")
                    debug_info.append(f"横剖图{i + 1}失败: {str(e)}")
                    hp_list.append({"error": f"横剖图{i + 1}处理失败: {str(e)}"})
        logger.info(f"横剖图解析完成，共{len(hp_list)}个结果")

        # 5. 曲线图处理
        qx_list = []
        if len(qx_datas) > 0:
            for i, qx_data in enumerate(qx_datas):
                try:
                    logger.info(f"处理曲线图 {i + 1}/{len(qx_datas)}")
                    qx_res = kz_qx(qx_data)
                    if isinstance(qx_res, list):
                        qx_list.extend(qx_res)
                    else:
                        qx_list.append(qx_res)
                    logger.info(f"曲线图{i + 1}处理成功: {qx_res}")
                except Exception as e:
                    logger.error(f"曲线图{i + 1}处理失败: {str(e)}")
                    debug_info.append(f"曲线图{i + 1}失败: {str(e)}")
                    qx_list.append({"error": f"曲线图{i + 1}处理失败: {str(e)}"})
        logger.info(f"曲线图解析完成，共{len(qx_list)}个结果")

        # 6. 刻字信息处理
        kezi_list = []
        if len(kezi_datas) > 0:
            for i, kezi_data in enumerate(kezi_datas):
                try:
                    logger.info(f"处理刻字图 {i + 1}/{len(kezi_datas)}")
                    kezi_res = kz_kezi(kezi_data, bucket, token)
                    kezi_list.append(kezi_res)
                    logger.info(f"刻字图{i + 1}处理成功: {kezi_res}")
                except Exception as e:
                    logger.error(f"刻字图{i + 1}处理失败: {str(e)}")
                    debug_info.append(f"刻字图{i + 1}失败: {str(e)}")
                    kezi_list.append({"error": f"刻字图{i + 1}处理失败: {str(e)}"})
        logger.info(f"刻字信息解析完成，共{len(kezi_list)}个结果")

        # 7. Context处理（包含表格）
        context_list = []
        if len(context_datas) > 0:
            for i, context_data in enumerate(context_datas):
                try:
                    logger.info(f"处理context {i + 1}/{len(context_datas)}, 类型: {context_data.get('type')}")
                    if context_data.get("type") == "table":
                        context_res = kz_table(context_data, bucket, token)
                    else:
                        context_res = context_data
                    context_list.append(context_res)
                    logger.info(f"context{i + 1}处理成功，idx={context_data.get('idx')}")
                except Exception as e:
                    logger.error(f"context{i + 1}处理失败: {str(e)}")
                    debug_info.append(f"context{i + 1}失败: {str(e)}")
                    context_data["error"] = f"处理失败: {str(e)}"
                    context_list.append(context_data)

        # 排序
        try:
            context_list.sort(key=lambda x: x.get("idx", 0))
            logger.info(f"context排序完成")
        except Exception as e:
            logger.error(f"context排序失败: {str(e)}")
            debug_info.append(f"context排序失败: {str(e)}")

        logger.info(f"段落表格解析完成，共{len(context_list)}个结果")

        # 8. Outside处理
        out_list = []
        if len(out_datas) > 0:
            for i, out_data in enumerate(out_datas):
                try:
                    logger.info(f"处理outside {i + 1}/{len(out_datas)}")
                    # 修复：正确处理参数
                    if isinstance(out_data, dict):
                        if "image" in out_data:
                            out_res = kz_table({"content": out_data["image"]}, bucket, token)
                        else:
                            out_res = kz_table({"content": out_data}, bucket, token)
                    else:
                        out_res = kz_table({"content": out_data}, bucket, token)
                    out_list.append(out_res)
                    logger.info(f"outside{i + 1}处理成功")
                except Exception as e:
                    logger.error(f"outside{i + 1}处理失败: {str(e)}")
                    debug_info.append(f"outside{i + 1}失败: {str(e)}")
                    out_list.append({"error": f"outside{i + 1}处理失败: {str(e)}"})
        logger.info(f"Outside解析完成，共{len(out_list)}个结果")

        # 9. 组装最终结果
        logger.info("开始组装最终结果...")
        all_res = {
            "within_range": {
                "vertical_section_drawing": sp_list,
                "tooling_drawing": gz_list,
                "horizontal_section_drawing": hp_list,
                "control_point": [
                    {
                        "static_curve": qx_list,
                    }
                ],
                "engraving_position": kezi_list,
                "context": context_list
            },
            "outside_range": {
                "table": out_list
            }
        }

        # 添加调试信息（开发阶段使用）
        if debug_info:
            all_res["debug_info"] = debug_info

        logger.info("========== kz_recognize 处理完成 ==========")
        logger.info(f"返回结果预览: {str(all_res)[:500]}...")  # 只打印前500字符

        return all_res

    except Exception as e:
        import traceback
        error_detail = traceback.format_exc()
        logger.error(f"kz_recognize 总体错误: {str(e)}")
        logger.error(f"错误堆栈:\n{error_detail}")

        # 返回详细的错误信息
        result = {
            "success": False,
            "message": "解析错误，/kz/recognize",
            "error": str(e),
            "error_detail": error_detail,
            "debug_info": debug_info,
            "data_stats": {
                "sp_count": len(data.get("poumian", [])),
                "gz_count": len(data.get("gongzhuang", [])),
                "hp_count": len(data.get("hengpou", [])),
                "qx_count": len(data.get("quxian", [])),
                "kezi_count": len(data.get("kezi", []) + data.get("keziw", [])),
                "context_count": len(data.get("context", [])),
                "outside_count": len(data.get("outside", []))
            }
        }
        return result

@kz.route('/drawing', methods=['POST'])
def drawing():
    detector_service = KZSectionToolingService()
    return detector_service.process_detection_request(request)


@kz.route('/detect_components_pdf', methods=['POST'])
def detect_components_img():
    detector_service = KZSectionToolingService()
    return detector_service.post_process_pdf(request)

def encode_image(image_path):
    with open(image_path, "rb") as image_file:
        return base64.b64encode(image_file.read()).decode('utf-8')


