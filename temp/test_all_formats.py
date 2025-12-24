import os

os.environ['NO_PROXY'] = '*'
os.environ['HTTP_PROXY'] = ''
os.environ['HTTPS_PROXY'] = ''

from web.api.kz_api_zixuan.kz_tech_pdfparse.kz_dmc_service import DmcUtil
import requests
import glob
import time


def test_image_format(image_path, bucket='KSC'):
    """测试单个图片"""
    print("\n" + "=" * 60)
    print(f"测试图片: {image_path}")
    print("=" * 60)

    # 1. 上传
    try:
        dmcutil = DmcUtil()
        filename = os.path.basename(image_path)
        file_ext = os.path.splitext(filename)[1].lower()

        print(f"  格式: {file_ext}")
        print(f"  大小: {os.path.getsize(image_path)} bytes")
        print(f"  上传中...")

        dmc_id = dmcutil.upload_file(
            dmc_bucket=bucket,
            file_name=filename,
            file_path=image_path
        )

        if isinstance(dmc_id, dict) and not dmc_id.get('success', True):
            print(f"  ✗ 上传失败: {dmc_id.get('message')}")
            return {'format': file_ext, 'upload': False, 'recognition': False}

        print(f"  ✓ 上传成功: {dmc_id}")

    except Exception as e:
        print(f"  ✗ 上传异常: {e}")
        return {'format': file_ext, 'upload': False, 'recognition': False}

    # 2. 识别
    try:
        print(f"  识别中...")

        response = requests.post(
            'http://127.0.0.1:5000/isv/v1/recognition/drawing',
            headers={'Content-Type': 'application/json'},
            json={'dmc_id': dmc_id, 'bucket': bucket},
            stream=True,
            timeout=300
        )

        if response.status_code != 200:
            print(f"  ✗ 识别失败: HTTP {response.status_code}")
            return {'format': file_ext, 'upload': True, 'recognition': False, 'dmc_id': dmc_id}

        # 检查是否有错误
        has_error = False
        success_count = 0

        for line in response.iter_lines():
            if line:
                decoded = line.decode('utf-8')
                if 'failed' in decoded.lower() or 'error' in decoded.lower():
                    has_error = True
                    print(f"  ⚠️  {decoded}")
                elif 'success' in decoded.lower():
                    success_count += 1

        if has_error:
            print(f"  ✗ 识别过程中有错误")
            return {'format': file_ext, 'upload': True, 'recognition': False, 'dmc_id': dmc_id}
        else:
            print(f"  ✓ 识别成功")
            return {'format': file_ext, 'upload': True, 'recognition': True, 'dmc_id': dmc_id}

    except Exception as e:
        print(f"  ✗ 识别异常: {e}")
        return {'format': file_ext, 'upload': True, 'recognition': False, 'dmc_id': dmc_id}


def test_all_formats(pattern='0124_1.*', bucket='KSC'):
    """测试所有格式的图片"""

    # 查找所有匹配的图片
    image_files = glob.glob(pattern)

    if not image_files:
        print(f"没有找到匹配的文件: {pattern}")
        return

    print(f"找到 {len(image_files)} 个文件:")
    for f in image_files:
        print(f"  - {f}")

    # 测试每个文件
    results = []
    for image_file in image_files:
        result = test_image_format(image_file, bucket)
        results.append(result)
        time.sleep(1)  # 避免请求过快

    # 输出汇总
    print("\n" + "=" * 60)
    print("测试汇总")
    print("=" * 60)
    print(f"{'格式':<10} {'上传':<10} {'识别':<10} {'DMC ID'}")
    print("-" * 60)

    for r in results:
        upload_status = '✓ 成功' if r['upload'] else '✗ 失败'
        recog_status = '✓ 成功' if r['recognition'] else '✗ 失败'
        dmc_id = r.get('dmc_id', 'N/A')[:20]

        print(f"{r['format']:<10} {upload_status:<10} {recog_status:<10} {dmc_id}")

    # 统计
    upload_success = sum(1 for r in results if r['upload'])
    recog_success = sum(1 for r in results if r['recognition'])

    print("-" * 60)
    print(f"总计: {len(results)} 个文件")
    print(f"上传成功: {upload_success}/{len(results)}")
    print(f"识别成功: {recog_success}/{len(results)}")

    # 如果有失败的，提供详细信息
    failed = [r for r in results if not r['recognition']]
    if failed:
        print("\n失败的格式:")
        for r in failed:
            print(f"  - {r['format']}")


if __name__ == "__main__":
    # 测试所有 0124_1.* 格式的文件
    test_all_formats('0124_1.*', bucket='KSC')

    # 或者指定特定文件
    # test_image_format('0124_1.jpg', bucket='KSC')