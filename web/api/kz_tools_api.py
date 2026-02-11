# from Crypto.SelfTest.Cipher.test_CFB import file_name
from flask import Blueprint, request, Response
import json
import os
import sys

# ==================== 启动日志 ====================
print("=" * 100)
print("kz_tools_api.py 开始加载")
print(f"Python版本: {sys.version}")
print(f"当前工作目录: {os.getcwd()}")
print(f"环境变量中的代理设置:")
for key in os.environ:
    if 'proxy' in key.lower():
        print(f"  {key} = {os.environ[key]}")
print("=" * 100)

# 清理代理环境变量
proxy_count = 0
for key in list(os.environ.keys()):
    if 'proxy' in key.lower():
        del os.environ[key]
        proxy_count += 1
        print(f"已清理环境变量: {key}")
if proxy_count > 0:
    print(f"总共清理了 {proxy_count} 个代理相关环境变量")
else:
    print("没有发现代理相关环境变量")

# 导入其他模块
print("\n开始导入依赖模块...")
try:
    from web.llm.kz_service import VLChatManager

    print("✓ 成功导入 VLChatManager")
except Exception as e:
    print(f"✗ 导入 VLChatManager 失败: {e}")

import base64
import requests
from web.service.tools.kz_section_tooling_detector_service import KZSectionToolingService
import io
import traceback
import time

from web.api.kz_api_zixuan.kz_tech_pdfparse.kz_dmc_service import DmcUtil
from web.util.log_setting import setup_logging
from config import iam_url, iam_token_analyze, iam_app_token, kz_vl_model
from web.util.authorization_utils import AuthorizationUtils

print("✓ 所有模块导入完成")
print(f"LLM服务配置: {kz_vl_model}")

logger = setup_logging()
logger.info("=" * 100)
logger.info("kz_tools_api.py 初始化开始")
logger.info("=" * 100)

kz = Blueprint('kz', __name__)
logger.info("✓ Blueprint 'kz' 创建成功")


# ==================== 全局配置检查和诊断 ====================
def diagnose_llm_service():
    """启动时诊断LLM服务"""
    print("\n" + "=" * 80)
    print("开始 LLM 服务诊断")
    print("=" * 80)

    logger.info("=" * 80)
    logger.info("LLM服务诊断开始")
    logger.info("=" * 80)

    diagnosis = {
        "service_url": kz_vl_model,
        "service_accessible": False,
        "available_models": [],
        "test_chat_success": False,
        "errors": [],
        "diagnosis_time": time.strftime("%Y-%m-%d %H:%M:%S")
    }

    # === 新增：初始化鉴权工具 ===
    auth_tool = AuthorizationUtils()
    # 生成 Header (AppID 根据你的实际业务填写，例如 "kcf")
    auth_header = {"Authorization": auth_tool.create_authorization(app_id="kcf")} 

    try:
        # 1. 测试服务可达性
        logger.info(f"测试LLM服务连接: {kz_vl_model}")
        print(f"正在测试 LLM 服务连接: {kz_vl_model}")
        models_url = f"{kz_vl_model}/models"

        try:
            response = requests.get(models_url, headers=auth_header, timeout=5)
            diagnosis["service_accessible"] = True
            logger.info(f"✓ 服务连接成功，状态码: {response.status_code}")
            print(f"✓ LLM 服务连接成功 (状态码: {response.status_code})")

            if response.status_code == 200:
                models_data = response.json()
                logger.info(f"模型列表响应: {json.dumps(models_data, indent=2, ensure_ascii=False)}")

                if 'data' in models_data:
                    diagnosis["available_models"] = [m['id'] for m in models_data['data']]
                elif 'models' in models_data:
                    diagnosis["available_models"] = models_data['models']

                logger.info(f"✓ 可用模型: {diagnosis['available_models']}")
                print(f"✓ 发现 {len(diagnosis['available_models'])} 个可用模型: {diagnosis['available_models']}")
        except requests.exceptions.ConnectionError as e:
            diagnosis["errors"].append(f"连接错误: {str(e)}")
            logger.error(f"✗ 无法连接到LLM服务: {e}")
            print(f"✗ 无法连接到LLM服务")
        except requests.exceptions.Timeout as e:
            diagnosis["errors"].append(f"超时错误: {str(e)}")
            logger.error(f"✗ 连接超时: {e}")
            print(f"✗ 连接超时")
        except Exception as e:
            diagnosis["errors"].append(f"未知错误: {str(e)}")
            logger.error(f"✗ 其他错误: {e}")
            print(f"✗ 其他错误: {e}")

        # 2. 测试chat接口
        if diagnosis["service_accessible"]:
            try:
                test_model = diagnosis["available_models"][0] if diagnosis["available_models"] else "openchat"
                logger.info(f"测试chat接口，使用模型: {test_model}")
                print(f"正在测试 chat 接口，使用模型: {test_model}")

                chat_url = f"{kz_vl_model}/chat/completions"
                test_payload = {
                    "model": test_model,
                    "messages": [{"role": "user", "content": "测试"}],
                    "max_tokens": 10
                }

                response = requests.post(chat_url, json=test_payload,headers=auth_header, timeout=10)
                if response.status_code == 200:
                    diagnosis["test_chat_success"] = True
                    logger.info(f"✓ Chat接口测试成功")
                    print(f"✓ Chat接口测试成功")
                else:
                    diagnosis["errors"].append(f"Chat接口返回错误: {response.status_code}")
                    logger.warning(f"✗ Chat接口测试失败: {response.status_code}, {response.text}")
                    print(f"✗ Chat接口测试失败: {response.status_code}")
            except Exception as e:
                diagnosis["errors"].append(f"Chat接口测试失败: {str(e)}")
                logger.error(f"✗ Chat接口测试异常: {e}")
                print(f"✗ Chat接口测试异常: {e}")

    except Exception as e:
        diagnosis["errors"].append(f"诊断过程异常: {str(e)}")
        logger.error(f"诊断过程出错: {e}")
        print(f"诊断过程出错: {e}")

    logger.info("=" * 80)
    logger.info(f"诊断结果: {json.dumps(diagnosis, indent=2, ensure_ascii=False)}")
    logger.info("=" * 80)

    print("=" * 80)
    print("LLM 服务诊断完成")
    print(f"  - 服务可访问: {diagnosis['service_accessible']}")
    print(f"  - 可用模型数: {len(diagnosis['available_models'])}")
    print(f"  - Chat接口正常: {diagnosis['test_chat_success']}")
    if diagnosis['errors']:
        print(f"  - 错误数: {len(diagnosis['errors'])}")
    print("=" * 80)

    return diagnosis


# 启动时运行诊断
print("\n即将运行 LLM 服务诊断...")
try:
    LLM_DIAGNOSIS = diagnose_llm_service()
    print("✓ LLM 服务诊断完成并保存到 LLM_DIAGNOSIS")
    logger.info("✓ LLM服务诊断完成")
except Exception as e:
    logger.error(f"启动诊断失败: {e}")
    print(f"✗ 启动诊断失败: {e}")
    LLM_DIAGNOSIS = {"service_accessible": False, "available_models": [], "errors": [str(e)]}


# ==================== 辅助函数 ====================
def get_tenantId(token):
    logger.debug(f"获取租户ID，token前10位: {token[:10] if token else 'None'}...")
    url = iam_url + iam_token_analyze
    headers = {
        'digi-middleware-auth-app': iam_app_token,
        'digi-middleware-auth-user': token,
        'Content-Type': 'application/json'
    }
    response = requests.post(url, headers=headers)
    tenantId = json.loads(response.text).get('tenantId')
    logger.debug(f"获取到租户ID: {tenantId}")
    return tenantId


def safe_llm_call(vl_chat_manager, sys, prompt, pic_b64, model_type, max_retries=2):
    """
    安全的LLM调用，包含重试和降级逻辑
    """
    logger.info(f"[safe_llm_call] 开始，目标模型: {model_type}")
    available_models = LLM_DIAGNOSIS.get("available_models", [])

    # 检查是否有可用模型
    if not LLM_DIAGNOSIS.get("service_accessible", False):
        logger.error(f"LLM服务不可用: {kz_vl_model}")
        raise Exception(f"LLM服务不可用: {kz_vl_model}")

    # 如果请求的模型不可用，尝试降级
    fallback_models = [model_type, "openchat", "gpt-4-vision-preview", "qwen-vl-chat"]
    if available_models:
        fallback_models = [m for m in fallback_models if m in available_models]
        if not fallback_models and available_models:
            fallback_models = [available_models[0]]  # 使用第一个可用模型

    logger.info(f"[safe_llm_call] 备选模型列表: {fallback_models}")

    last_error = None

    for attempt in range(max_retries):
        for model in fallback_models:
            try:
                logger.info(f"尝试调用模型: {model} (尝试 {attempt + 1}/{max_retries})")

                start_time = time.time()
                res = vl_chat_manager.get_response(sys, prompt, pic_b64, model)
                elapsed = time.time() - start_time

                logger.info(f"✓ 模型 {model} 响应成功，耗时: {elapsed:.2f}秒")
                logger.info(f"响应内容预览: {res[:100]}...")

                return res, model

            except Exception as e:
                last_error = e
                logger.warning(f"✗ 模型 {model} 调用失败 (尝试 {attempt + 1}): {str(e)}")
                if attempt < max_retries - 1:
                    time.sleep(1)  # 重试前等待
                continue

    # 所有尝试都失败
    logger.error(f"[safe_llm_call] 所有尝试都失败")
    raise Exception(f"所有模型调用都失败。最后错误: {str(last_error)}")


# ==================== 图像识别函数 ====================
def kz_sp(pic):
    """竖剖图处理 - 完整错误追踪版本"""
    function_name = "kz_sp"
    logger.info(f"{'=' * 60}")
    logger.info(f"[{function_name}] ===== 开始处理 =====")
    logger.info(f"{'=' * 60}")

    debug_info = {
        "function": function_name,
        "steps": [],
        "errors": []
    }

    try:
        # Step 1: 图片处理
        logger.info(f"[{function_name}] Step 1: 开始图片处理")
        debug_info["steps"].append("1. 开始图片处理")
        buffered = io.BytesIO()
        pic.save(buffered, format="PNG")
        img_bytes = buffered.getvalue()
        pic_b64 = base64.b64encode(img_bytes).decode('utf-8')
        logger.info(f"[{function_name}] ✓ 图片处理成功，大小: {len(img_bytes)} bytes, base64长度: {len(pic_b64)}")
        debug_info["steps"].append(f"1. 图片处理完成 (大小: {len(img_bytes)} bytes)")

        # Step 2: 创建VLChatManager
        logger.info(f"[{function_name}] Step 2: 创建VLChatManager")
        debug_info["steps"].append("2. 创建VLChatManager")
        vl_chat_manager = VLChatManager()
        logger.info(f"[{function_name}] ✓ VLChatManager创建成功，服务URL: {kz_vl_model}")
        debug_info["steps"].append("2. VLChatManager创建完成")

        # Step 3: 调用LLM
        logger.info(f"[{function_name}] Step 3: 准备调用LLM")
        debug_info["steps"].append("3. 准备调用LLM")
        sys = ""
        # prompt = "你是一位经验丰富的工业CAD图纸识别专家，特别擅长识别缓冲块相关的结构图,请帮我分析这个图"
        # 新版 竖剖提示词
        prompt="\n# Role\n你是一位精通工业CAD图纸解析的视觉审计专家，专门负责减震器缓冲块（竖剖图）的几何尺寸精准提取。\n\n# 核心组件定义\n1. 【活塞杆】：图中垂直居中的长条形刚性件，为参考中心轴。\n2. 【缓冲块】：对称分布在活塞杆两侧的弹性部件，具有复杂的内外轮廓。\n\n# 参数识别任务与逻辑 (包含/排除准则)\n请严谨分析图纸中的轮廓与标注线，提取以下3个参数。\n\n1. 缓冲块-最大外径：\n   - [识别位置]：寻找水平方向最宽处的标注。\n   - [关键判定]：取包含所有突出结构在内的最外侧水平跨度。\n\n2. 缓冲块-自由高度：\n   - [识别位置]：寻找垂直方向的总高度标注。\n   - [关键判定]：请提取缓冲块主体结构（肉厚部分）的纯净高度尺寸。\n\n3. 缓冲块-最小内径：\n   - [识别位置]：寻找内孔最窄处的水平标注。\n   - [关键判定]：提取由凸筋形成的、最靠近活塞杆的最小通过直径。\n\n# 输出约束\n1. 仅输出最终的 JSON 结果，严禁输出任何分析过程。\n\n}"
        model_type = "sp_sft"

        res, used_model = safe_llm_call(vl_chat_manager, sys, prompt, pic_b64, model_type)
        logger.info(f"[{function_name}] ✓ LLM调用成功，使用模型: {used_model}")
        debug_info["steps"].append(f"3. LLM调用完成 (模型: {used_model})")
        debug_info["llm_response"] = res[:200]

        # Step 4: 解析JSON
        logger.info(f"[{function_name}] Step 4: 解析JSON响应")
        debug_info["steps"].append("4. 解析JSON响应")
        try:
            res_json = json.loads(res)
            logger.info(f"[{function_name}] ✓ JSON解析成功: {res_json}")
        except json.JSONDecodeError as e:
            logger.warning(f"[{function_name}] JSON解析失败，尝试从文本中提取: {e}")
            # 尝试从响应中提取JSON
            import re
            json_match = re.search(r'\{[^}]+\}', res)
            if json_match:
                res_json = json.loads(json_match.group())
                logger.info(f"[{function_name}] ✓ 从文本中提取JSON成功: {res_json}")
            else:
                raise Exception(f"无法从响应中提取JSON: {res[:500]}")

        debug_info["steps"].append("4. JSON解析完成")

        # Step 5: 字段映射
        logger.info(f"[{function_name}] Step 5: 字段映射")
        debug_info["steps"].append("5. 字段映射")
        sp_key_mapping = {
            "缓冲块-最大外径": "buffer_block_max_outer_diameter",
            "缓冲块-自由高度": "buffer_block_free_height",
            "缓冲块-最小内径": "buffer_block_min_inner_diameter"
        }
        result = {sp_key_mapping.get(key, key): value for key, value in res_json.items()}
        logger.info(f"[{function_name}] ✓ 字段映射完成: {result}")
        debug_info["steps"].append("5. 字段映射完成")

        logger.info(f"{'=' * 60}")
        logger.info(f"[{function_name}] ===== 处理成功 =====")
        logger.info(f"{'=' * 60}")

        return result

    except Exception as e:
        error_trace = traceback.format_exc()
        debug_info["errors"].append({
            "type": type(e).__name__,
            "message": str(e),
            "trace": error_trace
        })

        logger.error(f"{'=' * 60}")
        logger.error(f"[{function_name}] ===== 处理失败 =====")
        logger.error(f"错误类型: {type(e).__name__}")
        logger.error(f"错误信息: {str(e)}")
        logger.error(f"错误堆栈:\n{error_trace}")
        logger.error(f"调试信息: {json.dumps(debug_info, indent=2, ensure_ascii=False)}")
        logger.error(f"{'=' * 60}")

        return {
            "error": True,
            "error_type": type(e).__name__,
            "error_message": str(e),
            "debug_info": debug_info,
            "llm_diagnosis": LLM_DIAGNOSIS
        }


def kz_gz(pic):
    """工装图处理 - 完整错误追踪版本"""
    function_name = "kz_gz"
    logger.info(f"{'=' * 60}")
    logger.info(f"{function_name} 开始处理")
    logger.info(f"{'=' * 60}")

    debug_info = {"function": function_name, "steps": [], "errors": []}

    try:
        # 图片处理
        buffered = io.BytesIO()
        pic.save(buffered, format="PNG")
        img_bytes = buffered.getvalue()
        pic_b64 = base64.b64encode(img_bytes).decode('utf-8')
        logger.info(f"✓ 图片处理成功")

        # 创建管理器
        vl_chat_manager = VLChatManager()
        sys = ""
        # prompt = "你是一位经验丰富的工业CAD图纸识别专家，特别擅长识别缓冲块相关的结构图,请帮我分析这个图"
        # 新版工装提示词
        prompt_num = "\n# Role\n你是一位精通工业CAD图纸识别的视觉专家，擅长解析减震器工装总成图。请阅读下方图纸描述并提取指定参数。\n\n# 结构定位逻辑 \n在分析图纸时，请遵循以下空间层次：\n1. 中心轴线：垂直贯穿图中的长条状物体为【活塞杆】。\n2. 核心包覆：紧贴活塞杆两侧的弹性块为【缓冲块】。\n3. 上部支撑：位于缓冲块上方、呈U型或杯状的金属构件为【底杯】。\n4. 下部组件：活塞杆底部紧贴的盘状或块状零件为【冲头】。\n5. 外部防护：包围在最外侧的波纹状柔性件为【防尘罩】。\n\n# 任务要求 \n请识别图中所有的数值标注。对于每一项需要提取的参数，请先找到图中对应的标注线和数字位置，然后填入下方 JSON 格式中。\n\n## 提取参数定义：\n- 底杯-内径：底杯底部宽度。注意区分：如果有防尘罩，不可识别防尘罩的内径。\n- 底杯-深度：底杯排除底部厚度的高度（深度）。\n- 活塞杆-外径：活塞杆本身的水平宽度。\n- 冲头-外径：冲头整个的宽度，冲头可能也是盘子的形态\n- 冲头-内径：冲头中心孔的水平宽度，冲头也可能是盘子形状。\n- 底杯孔-内径：底杯底面正中央开孔的宽度。\n- 底杯-最小内径：底杯内部的最小宽度\n\n# 输出约束 \n1. 仅输出最终的 JSON 对象。\n\n"
        prompt_sign = "\n# Role\n你是一位精通工业CAD图纸解析的视觉审计专家，专门负责减震器总成中缓冲块与周边零件的装配逻辑判定。\n\n# 零部件参考定义\n1. 【活塞杆】：垂直居中的长条形刚性零件。\n2. 【缓冲块】：紧贴活塞杆两侧的弹性块状结构。\n3. 【底杯】：位于缓冲块上方，起到支撑作用的金属构件。\n4. 【冲头】：位于活塞杆下方，紧贴活塞杆的组件。\n5. 【防尘罩】：套在最外层的波纹状柔性保护件。\n\n# 判定任务与输出标准\n请分析图纸中的特征，提取以下4项参数。\n注意：[输出逻辑] 必须严格执行。\n\n1. 缓冲块是否与底杯固定：\n   - [判定特征]：观察底杯与缓冲块接触位是否有互相卡住的凹槽或物理嵌套特征。\n   - [输出逻辑]：是(Y) / 否(N)\n\n2. 缓冲块是否与活塞杆固定：\n   - [判定特征]：观察缓冲块内孔与活塞杆接触位是否存在过盈（线条重合或挤压变形）特征。\n   - [输出逻辑]：是(Y) / 否(N)\n\n3. 是否与防尘罩装配：\n   - [判定特征]：图中是否存在外部波纹状防尘套。\n   - [输出逻辑]：是(Y) / 否(N)\n\n4. 全包或者半包结构：\n   - [判定逻辑]：\n     - 若“是否与防尘罩装配”为 N 或 N/A，此处必须输出：N/A\n     - 若存在防尘罩，观察其包裹范围：防尘罩从底杯位置开始一直延伸至底部完全包裹缓冲块的为“全包”；仅包裹一部分的为“半包”。\n   - [输出逻辑]：全包 / 半包 / N/A\n\n# 输出约束\n1. 仅输出最终的 JSON 结果，严禁包含任何文字解释。\n2. 确保“全包或者半包结构”字段输出的是中文标签或N/A。\n"

        # 调用两个模型
        logger.info("调用 gz_num_sft 模型")
        res_num, model_num = safe_llm_call(vl_chat_manager, sys, prompt_num, pic_b64, "gz_num_sft")
        debug_info["model_num"] = model_num

        logger.info("调用 gz_sign_sft 模型")
        res_sign, model_sign = safe_llm_call(vl_chat_manager, sys, prompt_sign, pic_b64, "gz_sign_sft")
        debug_info["model_sign"] = model_sign

        # 解析和合并
        res_num_json, res_sign_json = json.loads(res_num), json.loads(res_sign)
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
        result = {gz_key_mapping.get(key, key): value for key, value in res_dict.items()}

        logger.info(f"✓ {function_name} 处理成功")
        return result

    except Exception as e:
        error_trace = traceback.format_exc()
        logger.error(f"✗ {function_name} 失败: {str(e)}\n{error_trace}")

        return {
            "error": True,
            "error_type": type(e).__name__,
            "error_message": str(e),
            "debug_info": debug_info,
            "llm_diagnosis": LLM_DIAGNOSIS
        }


def kz_hp(pic):
    """横剖图处理 - 完整错误追踪版本"""
    function_name = "kz_hp"
    logger.info(f"{function_name} 开始处理")

    try:
        buffered = io.BytesIO()
        pic.save(buffered, format="PNG")
        img_bytes = buffered.getvalue()
        pic_b64 = base64.b64encode(img_bytes).decode('utf-8')

        vl_chat_manager = VLChatManager()
        sys = ""
        # prompt = "你是一位经验丰富的工业CAD图纸识别专家，特别擅长识别缓冲块相关的结构图,请帮我分析这个图"
        # 新版横剖提示词
        prompt = "\n# Role\n你是一位精通工业CAD图纸解析的视觉审计专家，擅长识别缓冲块横剖图的径向几何尺寸。\n\n# 底视图结构定位（从内向外）\n1. 【活塞杆】：位于图纸最圆心的实心或空心圆圈，是所有尺寸的测量基准。\n2. 【缓冲块】：紧贴中心活塞杆的环状零件。\n3. 【凸筋】：缓冲块外缘或内缘放射状分布的齿状、条状或半圆状突出结构。\n\n# 参数识别任务与逻辑\n请观察图纸中的直径标注线，提取以下2个参数。\n\n1. 缓冲块-最大外径：\n   - [识别位置]：寻找指向缓冲块最外圈的直径标注。\n   - [判定逻辑]：**必须包含凸筋**。观察缓冲块外轮廓，如果有向外突出的“凸筋”结构，最大外径必须是包含这些突出点在内的最大包络圆直径。\n\n2. 缓冲块-最小内径：\n   - [识别位置]：寻找指向缓冲块最内圈（即接触活塞杆处）的直径标注。\n   - [判定逻辑]：提取缓冲块中心空心部分的最小孔径尺寸。\n\n# 输出约束\n仅输出最终的 JSON 结果。\n"

        res, used_model = safe_llm_call(vl_chat_manager, sys, prompt, pic_b64, "hp_sft")
        res_json = json.loads(res)

        hp_key_mapping = {
            "缓冲块-最大外径": "buffer_block_max_outer_diameter",
            "缓冲块-最小内径": "buffer_block_min_inner_diameter"
        }
        result = {hp_key_mapping.get(key, key): value for key, value in res_json.items()}
        result["type"] = "底视图"

        logger.info(f"✓ {function_name} 处理成功")
        return result

    except Exception as e:
        error_trace = traceback.format_exc()
        logger.error(f"✗ {function_name} 失败: {str(e)}\n{error_trace}")

        return {
            "error": True,
            "error_type": type(e).__name__,
            "error_message": str(e),
            "llm_diagnosis": LLM_DIAGNOSIS
        }


def kz_qx(pic):
    """曲线图处理 - 完整错误追踪版本"""
    function_name = "kz_qx"
    logger.info(f"{function_name} 开始处理")

    try:
        buffered = io.BytesIO()
        pic.save(buffered, format="PNG")
        img_bytes = buffered.getvalue()
        pic_b64 = base64.b64encode(img_bytes).decode('utf-8')

        vl_chat_manager = VLChatManager()
        sys = ""
        prompt = "你是一位经验丰富的工业CAD图纸识别专家，特别擅长识别缓冲块相关的结构图,请帮我分析这个图"

        res, used_model = safe_llm_call(vl_chat_manager, sys, prompt, pic_b64, "qx_sft")
        res_json = json.loads(res)

        qx_key_mapping = {
            "载荷": "load",
            "公差": "tolerance",
            "位移量": "displacement"
        }
        result = [
            {qx_key_mapping.get(k, k): v for k, v in item.items()}
            for item in res_json
        ]

        logger.info(f"✓ {function_name} 处理成功")
        return result

    except Exception as e:
        error_trace = traceback.format_exc()
        logger.error(f"✗ {function_name} 失败: {str(e)}\n{error_trace}")

        return [{
            "error": True,
            "error_type": type(e).__name__,
            "error_message": str(e),
            "llm_diagnosis": LLM_DIAGNOSIS
        }]


def kz_kezi(pic, bucket, token):
    """刻字图处理"""
    buffered = io.BytesIO()
    pic.save(buffered, format="PNG")
    buffered.seek(0)
    try:
        file_name = '刻字图'
        tenantId = get_tenantId(token)
        res = DmcUtil().upload_file(bucket, file_name, buffered, tenantId)
        return res
    except Exception as e:
        logger.error(f"kz_kezi错误: {str(e)}\n{traceback.format_exc()}")
        return {
            "error": True,
            "error_message": str(e)
        }


def kz_table(context_data, bucket, token):
    """表格处理"""
    try:
        pic = context_data.get("content")
        
        # 【调试新增】保存本地图像
        # try:
        #     debug_dir = os.path.join(os.getcwd(), 'temp', 'table_images')
        #     if not os.path.exists(debug_dir):
        #         os.makedirs(debug_dir)
            
        #     # 使用时间戳和索引命名
        #     timestamp = int(time.time() * 1000)
        #     idx = context_data.get('idx', 'unknown')
        #     save_path = os.path.join(debug_dir, f"table_idx{idx}_{timestamp}.png")
            
        #     pic.save(save_path)
        #     logger.info(f"[DEBUG] 表格图像已保存至本地: {save_path}")
        # except Exception as save_err:
        #     logger.warning(f"[DEBUG] 保存本地调试图像失败: {str(save_err)}")

        buffered = io.BytesIO()
        pic.save(buffered, format="PNG")
        img_bytes = buffered.getvalue()
        pic_b64 = base64.b64encode(img_bytes).decode('utf-8')

        # 上传文件
        file_name = '表格'
        tenantId = get_tenantId(token)
        buffered.seek(0)
        dmc_res = DmcUtil().upload_file(bucket, file_name, buffered, tenantId)

        # OCR识别
        sys = "你是一款专业的图像识别模型。请你识别输入图像，忽略图像的风格和样式，准确呈现图像内容，识别过程中不要有多余的说明。"
        prompt = """对于表格对象，请你将其转换为清晰的html格式，严格按照html格式输出，禁止使用markdown。
        对于数学公式或符号对象，请使用latex公式进行表示。
        对于其他非表格对象，利用图中的关键信息对该对象进行详细描述，使用<img> 标签包裹。
        对于检测到文档中的签名和水印，分别用 <signature> 和 <watermark> 标签标记出来。"""

        vl_chat_manager = VLChatManager()
        res, used_model = safe_llm_call(vl_chat_manager, sys, prompt, pic_b64, "openchat")

        context_data["content"] = res
        context_data["table_dmc_id"] = dmc_res
        return context_data

    except Exception as e:
        logger.error(f"kz_table错误: {str(e)}\n{traceback.format_exc()}")
        return {
            "error": True,
            "error_message": str(e)
        }


# ==================== 主识别函数 ====================
def kz_recognize(data, bucket, token):
    """
    主识别函数 - 增强版
    """
    logger.info("=" * 100)
    logger.info("[kz_recognize] ========== 开始处理 ==========")
    logger.info(f"[kz_recognize] 调用时间: {time.strftime('%Y-%m-%d %H:%M:%S')}")
    logger.info("=" * 100)

    debug_info = []

    try:
        # 添加LLM诊断信息
        debug_info.append(f"LLM服务状态: {LLM_DIAGNOSIS}")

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

        # 处理各类图像
        sp_list = []
        if len(sp_datas) > 0:
            for i, sp_data in enumerate(sp_datas):
                logger.info(f"处理竖剖图 {i + 1}/{len(sp_datas)}")
                sp_res = kz_sp(sp_data)
                sp_list.append(sp_res)
                if sp_res.get("error"):
                    debug_info.append(f"竖剖图{i + 1}失败: {sp_res.get('error_message')}")

        gz_list = []
        if len(gz_datas) > 0:
            for i, gz_data in enumerate(gz_datas):
                logger.info(f"处理工装图 {i + 1}/{len(gz_datas)}")
                gz_res = kz_gz(gz_data)
                gz_list.append(gz_res)
                if gz_res.get("error"):
                    debug_info.append(f"工装图{i + 1}失败: {gz_res.get('error_message')}")

        hp_list = []
        if len(hp_datas) > 0:
            for i, hp_data in enumerate(hp_datas):
                logger.info(f"处理横剖图 {i + 1}/{len(hp_datas)}")
                hp_res = kz_hp(hp_data)
                hp_list.append(hp_res)
                if hp_res.get("error"):
                    debug_info.append(f"横剖图{i + 1}失败: {hp_res.get('error_message')}")

        qx_list = []
        if len(qx_datas) > 0:
            for i, qx_data in enumerate(qx_datas):
                logger.info(f"处理曲线图 {i + 1}/{len(qx_datas)}")
                qx_res = kz_qx(qx_data)
                if isinstance(qx_res, list):
                    qx_list.extend(qx_res)
                else:
                    qx_list.append(qx_res)

        kezi_list = []
        if len(kezi_datas) > 0:
            for i, kezi_data in enumerate(kezi_datas):
                logger.info(f"处理刻字图 {i + 1}/{len(kezi_datas)}")
                kezi_res = kz_kezi(kezi_data, bucket, token)
                kezi_list.append(kezi_res)

        context_list = []
        if len(context_datas) > 0:
            for i, context_data in enumerate(context_datas):
                logger.info(f"处理context {i + 1}/{len(context_datas)}, 类型: {context_data.get('type')}")
                if context_data.get("type") == "table":
                    context_res = kz_table(context_data, bucket, token)
                else:
                    context_res = context_data
                context_list.append(context_res)

        context_list.sort(key=lambda x: x.get("idx", 0))

        # ========== 修复后 ==========
        out_list = []
        if len(out_datas) > 0:
            for i, out_data in enumerate(out_datas):
                logger.info(f"处理outside {i + 1}/{len(out_datas)}")

                if isinstance(out_data, dict):
                    out_type = out_data.get("type", "")
                    out_content = out_data.get("content")

                    if out_type == "table":
                        # 表格：content 是 Image 对象，需要调用 kz_table 处理
                        out_res = kz_table({"content": out_content}, bucket, token)
                        out_res["idx"] = out_data.get("idx")
                        out_res["type"] = "table"
                    elif out_type == "text":
                        # 文本：content 是字符串，直接保留原数据
                        out_res = out_data
                    else:
                        # 兼容旧格式：如果有 image 字段
                        if "image" in out_data:
                            out_res = kz_table({"content": out_data["image"]}, bucket, token)
                        else:
                            out_res = out_data
                else:
                    # 直接是 Image 对象（兼容旧格式）
                    out_res = kz_table({"content": out_data}, bucket, token)

                out_list.append(out_res)

        # 组装结果
        all_res = {
            "within_range": {
                "vertical_section_drawing": sp_list,
                "tooling_drawing": gz_list,
                "horizontal_section_drawing": hp_list,
                "control_point": [{"static_curve": qx_list}],
                "engraving_position": kezi_list,
                "context": context_list
            },
            "outside_range": {
                "vertical_section_drawing":[],
                "tooling_drawing":[],
                "horizontal_section_drawing":[],
                "control_point":[],
                "engraving_position":[],
                "context": out_list
            },
            "debug_info": debug_info,
            "llm_service_status": {
                "accessible": LLM_DIAGNOSIS.get("service_accessible", False),
                "available_models": LLM_DIAGNOSIS.get("available_models", [])
            }
        }

        logger.info("=" * 100)
        logger.info("[kz_recognize] ========== 处理完成 ==========")
        logger.info("=" * 100)

        return all_res

    except Exception as e:
        error_detail = traceback.format_exc()
        logger.error(f"[kz_recognize] 总体错误: {str(e)}\n{error_detail}")

        return {
            "success": False,
            "message": "解析错误，/kz/recognize",
            "error": str(e),
            "error_detail": error_detail,
            "debug_info": debug_info,
            "llm_diagnosis": LLM_DIAGNOSIS
        }


# ==================== 路由 ====================
@kz.route('/drawing', methods=['POST'])
def drawing():
    detector_service = KZSectionToolingService()
    return detector_service.process_detection_request(request)


@kz.route('/detect_components_pdf', methods=['POST'])
def detect_components_img():
    detector_service = KZSectionToolingService()
    return detector_service.post_process_pdf(request)


@kz.route('/llm_status', methods=['GET'])
def llm_status():
    """新增：查看LLM服务状态的接口"""
    return Response(
        json.dumps(LLM_DIAGNOSIS, indent=2, ensure_ascii=False),
        mimetype='application/json'
    )


def encode_image(image_path):
    with open(image_path, "rb") as image_file:
        return base64.b64encode(image_file.read()).decode('utf-8')