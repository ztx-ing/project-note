# 改这一行的导入
from web.api.kz_api_zixuan.kz_tech_pdfparse.kz_dmc_service import DmcUtil
# 不要用: from web.util.dmc_util import DmcUtil

import os


def upload_and_get_id(image_path, bucket='PLM'):
    """
    上传图片到DMC，获取DMC ID
    """
    print("=" * 50)
    print("步骤1: 连接DMC服务")

    # 使用新版本的DmcUtil（不需要传参数，会自动读取config）
    try:
        dmcutil = DmcUtil()
        print(f"  ✓ 登录成功，获得token: {dmcutil.token[:20]}...")
    except Exception as e:
        print(f"  ✗ 登录失败: {e}")
        return None

    print("\n步骤2: 上传文件")
    print(f"  文件路径: {image_path}")
    print(f"  文件大小: {os.path.getsize(image_path)} bytes")
    print(f"  目标Bucket: {bucket}")

    try:
        # 上传文件 - 注意参数顺序：bucket, file_name, file_path
        filename = os.path.basename(image_path)
        dmc_id = dmcutil.upload_file(
            dmc_bucket=bucket,  # bucket名称
            file_name=filename,  # 文件名
            file_path=image_path  # 文件路径
        )

        # 检查上传结果
        if isinstance(dmc_id, dict) and not dmc_id.get('success', True):
            # 上传失败
            print(f"  ✗ 上传失败: {dmc_id.get('message')}")
            print(f"  详情: {dmc_id.get('data')}")
            return None

        print(f"  ✓ 上传成功！")
        print(f"  DMC ID: {dmc_id}")

        return dmc_id

    except Exception as e:
        print(f"  ✗ 上传失败: {e}")
        import traceback
        traceback.print_exc()
        return None


def test_recognition(dmc_id, bucket='PLM'):
    """
    测试识别接口
    """
    import requests

    print("\n步骤3: 调用识别接口")
    print(f"  DMC ID: {dmc_id}")
    print(f"  Bucket: {bucket}")

    response = requests.post(
        'http://127.0.0.1:5000/isv/v1/recognition/drawing',
        headers={'Content-Type': 'application/json'},
        json={
            'dmc_id': dmc_id,
            'bucket': bucket
        },
        stream=True
    )

    print(f"  响应状态: {response.status_code}")

    if response.status_code == 200:
        print("\n步骤4: 接收识别结果")
        print("-" * 50)
        for line in response.iter_lines():
            if line:
                decoded_line = line.decode('utf-8')
                print(decoded_line)

                # 如果是错误消息，特别标注
                if 'error' in decoded_line.lower() or 'failed' in decoded_line.lower():
                    print("  ⚠️ 检测到错误信息")
    else:
        print(f"  ✗ 请求失败")
        print(response.text)


if __name__ == "__main__":
    # 配置
    image_path = "10-客户图纸测试-10.pdf"

    bucket = 'KSC'  # ← 改这里！从PLM改为KSC

    # 检查文件是否存在
    if not os.path.exists(image_path):
        print(f"错误：文件不存在 {image_path}")
        exit(1)

    # 步骤1: 上传图片到DMC
    dmc_id = upload_and_get_id(image_path, bucket)

    if dmc_id:
        # 步骤2: 测试识别
        test_recognition(dmc_id, bucket)

        # 输出curl命令供手动测试
        print("\n" + "=" * 50)
        print("你也可以用以下curl命令手动测试:")
        print(f"""
curl --location 'http://127.0.0.1:5000/isv/v1/recognition/drawing' \\
--header 'Content-Type: application/json' \\
--data '{{
    "dmc_id": "{dmc_id}",
    "bucket": "{bucket}"
}}'
        """)
    else:
        print("\n上传失败，无法继续测试识别接口")