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


def kz_recognize(data,bucket,token):
    # 获取数据
    sp_datas,gz_datas,hp_datas,qx_datas,kezi_datas,context_datas,out_datas =(
    data.get("poumian", []),
    data.get("gongzhuang", []),
    data.get("hengpou", []),
    data.get("quxian", []),
    data.get("kezi", [])+data.get("keziw", []),
    data.get("context",[]),
    data.get("outside", [])
    )


    try:
        sp_list=[]
        if len(sp_datas)>0:
            for sp_data in sp_datas:
                sp_res=kz_sp(sp_data)
                sp_list.append(sp_res)
        logger.info("竖剖图解析完成")
        gz_list=[]
        if len(gz_datas)>0:
            for gz_data in gz_datas:
                gz_res=kz_gz(gz_data)
                gz_list.append(gz_res)
        logger.info("工装图解析完成")
        hp_list=[]
        if len(hp_datas)>0:
            for hp_data in hp_datas:
                hp_res=kz_hp(hp_data)
                hp_list.append(hp_res)
        logger.info("横剖图解析完成")
        qx_list=[]
        if len(qx_datas)>0:
            for qx_data in qx_datas:
                qx_res=kz_qx(qx_data)
                qx_list+=qx_res
        logger.info("曲线图解析完成")
        kezi_list=[]
        if len(kezi_datas)>0:
            for kezi_data in kezi_datas:
                kezi_res=kz_kezi(kezi_data,bucket,token)
                kezi_list.append(kezi_res)
        logger.info("刻字信息解析完成")
        context_list=[]
        if len(context_datas)>0:
            for context_data in context_datas:
                if context_data.get("type")=="table":
                    context_res=kz_table(context_data,bucket,token)
                else:
                    context_res=context_data
                context_list.append(context_res)
        context_list.sort(key=lambda x: x["idx"])
        logger.info("段落表格類解析完成")
        out_list=[]
        if len(out_datas)>0:
            for out_data in out_datas:
                out_res=kz_table({"content": out_data["image"]}, bucket, token)
                out_list.append(out_res)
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
                "context":context_list
            },
            "outside_range": {
                "table": out_list
            }
        }
        return all_res
    except Exception as e:
        result = {
            "success": False,
            "message": "解析错误，/kz/recognize",
            "data": ""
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


