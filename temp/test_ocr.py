#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
OCR服务接口测试脚本
使用方法: python test_ocr_api.py
"""
import requests
import base64
import json
from pathlib import Path

# ========== 配置 ==========
OCR_SERVICE_URL = "http://172.16.30.194:5001"
TEST_IMAGE_PATH = "test.png"  # 修改为你的测试图片路径

# ========== 1. 测试健康检查接口 ==========
def test_health():
    print("=" * 60)
    print("【测试1】健康检查接口")
    print("=" * 60)
    
    url = f"{OCR_SERVICE_URL}/health"
    print(f"请求: GET {url}")
    
    try:
        response = requests.get(url, timeout=5)
        print(f"状态码: {response.status_code}")
        print(f"响应内容:")
        print(json.dumps(response.json(), indent=2, ensure_ascii=False))
        
        if response.status_code == 200:
            print("✓ 健康检查通过\n")
            return True
        else:
            print("✗ 健康检查失败\n")
            return False
    except Exception as e:
        print(f"✗ 请求失败: {e}\n")
        return False


# ========== 2. 测试OCR识别接口 ==========
def test_ocr(image_path, preserve_case=False):
    print("=" * 60)
    print(f"【测试2】OCR识别接口 (preserve_case={preserve_case})")
    print("=" * 60)
    
    # 检查图片是否存在
    if not Path(image_path).exists():
        print(f"✗ 图片不存在: {image_path}")
        print("请准备一张测试图片，可以用以下方法:")
        print("  1. 手动复制一张图片到当前目录，命名为 test.png")
        print("  2. 或修改脚本中的 TEST_IMAGE_PATH 变量\n")
        return False
    
    # 读取并编码图片
    print(f"图片路径: {image_path}")
    with open(image_path, "rb") as f:
        img_bytes = f.read()
        img_base64 = base64.b64encode(img_bytes).decode('utf-8')
    
    print(f"图片大小: {len(img_bytes)} 字节")
    print(f"Base64长度: {len(img_base64)} 字符")
    
    # 构造请求
    url = f"{OCR_SERVICE_URL}/ocr"
    payload = {
        "image": img_base64,
        "max_long_side": 2200,
        "apply_filter": True,
        "preserve_case": preserve_case
    }
    
    print(f"\n请求: POST {url}")
    print(f"参数: max_long_side=2200, apply_filter=True, preserve_case={preserve_case}")
    
    try:
        # 发送请求
        response = requests.post(
            url,
            json=payload,
            timeout=30,
            headers={"Content-Type": "application/json"}
        )
        
        print(f"\n状态码: {response.status_code}")
        
        # 解析响应
        result = response.json()
        print(f"\n响应内容:")
        print(json.dumps(result, indent=2, ensure_ascii=False))
        
        # 详细显示识别结果
        if result.get('success'):
            data = result.get('data', [])
            total = result.get('total', 0)
            
            print(f"\n✓ OCR识别成功!")
            print(f"识别到 {total} 行文本:")
            print("-" * 60)
            
            for i, item in enumerate(data, 1):
                print(f"{i}. 文本: {item['text']}")
                print(f"   原始: {item['original_text']}")
                print(f"   置信度: {item['confidence']:.2%}")
                print()
            
            return True
        else:
            print(f"\n✗ OCR识别失败: {result.get('error')}")
            return False
            
    except requests.exceptions.Timeout:
        print("✗ 请求超时（30秒）")
        return False
    except requests.exceptions.ConnectionError:
        print(f"✗ 无法连接到服务: {OCR_SERVICE_URL}")
        print("请检查:")
        print("  1. 服务是否启动")
        print("  2. IP地址和端口是否正确")
        print("  3. 防火墙是否允许访问")
        return False
    except Exception as e:
        print(f"✗ 请求异常: {e}")
        import traceback
        traceback.print_exc()
        return False


# ========== 3. 测试不同参数组合 ==========
def test_different_params():
    print("=" * 60)
    print("【测试3】不同参数组合")
    print("=" * 60)
    
    test_cases = [
        {"max_long_side": 1000, "apply_filter": True, "preserve_case": False},
        {"max_long_side": 2200, "apply_filter": False, "preserve_case": False},
        {"max_long_side": 2200, "apply_filter": True, "preserve_case": True},
    ]
    
    for i, params in enumerate(test_cases, 1):
        print(f"\n--- 测试用例 {i} ---")
        print(f"参数: {params}")
        # 这里简化输出，实际测试时可以详细展开
        print("(已省略详细输出)\n")


# ========== 主函数 ==========
def main():
    print("\n")
    print("╔" + "=" * 58 + "╗")
    print("║" + " " * 18 + "OCR服务接口测试" + " " * 18 + "║")
    print("╚" + "=" * 58 + "╝")
    print()
    
    # 测试1: 健康检查
    health_ok = test_health()
    if not health_ok:
        print("⚠ 服务未就绪，停止后续测试")
        return
    
    # 测试2: OCR识别（默认参数）
    ocr_ok = test_ocr(TEST_IMAGE_PATH, preserve_case=False)
    
    # 测试3: OCR识别（保留大小写）
    if ocr_ok:
        test_ocr(TEST_IMAGE_PATH, preserve_case=True)
    
    print("=" * 60)
    print("测试完成!")
    print("=" * 60)


if __name__ == "__main__":
    main()