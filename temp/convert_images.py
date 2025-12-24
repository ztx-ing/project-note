from PIL import Image
import os


def convert_to_formats(source_image):
    """将PNG转换为多种格式"""

    print(f"源图片: {source_image}")

    # 加载源图片
    img = Image.open(source_image)
    base_name = os.path.splitext(source_image)[0]

    formats = {
        'jpg': 'JPEG',
        'jpeg': 'JPEG',
        'bmp': 'BMP',
        'tif': 'TIFF',
        'tiff': 'TIFF',
        'webp': 'WEBP',
        'gif': 'GIF'
    }

    converted_files = []

    for ext, format_name in formats.items():
        try:
            output_file = f"{base_name}.{ext}"

            # 特殊处理JPEG（需要RGB模式）
            if format_name == 'JPEG':
                if img.mode in ('RGBA', 'LA', 'P'):
                    # 转换为RGB
                    rgb_img = Image.new('RGB', img.size, (255, 255, 255))
                    if img.mode == 'P':
                        img = img.convert('RGBA')
                    rgb_img.paste(img, mask=img.split()[-1] if img.mode in ('RGBA', 'LA') else None)
                    rgb_img.save(output_file, format_name, quality=95)
                else:
                    img.save(output_file, format_name, quality=95)
            else:
                img.save(output_file, format_name)

            file_size = os.path.getsize(output_file)
            converted_files.append(output_file)
            print(f"  ✓ {ext.upper()}: {output_file} ({file_size} bytes)")

        except Exception as e:
            print(f"  ✗ {ext.upper()}: 转换失败 - {e}")

    return converted_files


if __name__ == "__main__":
    source = "0124_1.png"

    if not os.path.exists(source):
        print(f"错误：文件不存在 {source}")
        exit(1)

    print("开始转换图片格式...")
    print("=" * 50)

    converted = convert_to_formats(source)

    print("\n" + "=" * 50)
    print(f"转换完成！生成了 {len(converted)} 个文件")
    print("可以使用这些文件测试识别功能")