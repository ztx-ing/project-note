import traceback
import requests
import json
import aspose.words as aw
import aspose.pdf as ap
import uuid
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
import os
import io
import logging
import fitz
from PIL import Image

from app.service.headers import requestsUtil

from config import dmc_url, dmc_upload, dmc_login, dmc_bucket_cloud
from flask import request

ap.License().set_license('./app/service/tools/Aspose.PDF.Pythonvia.NET.lic')
aw.License().set_license('./app/service/tools/Aspose.Words.Python.NET.lic')
logger = logging.getLogger(__name__)

def get_office_file_type(file_path):

    # 打开文件并读取前 8 个字节
    with open(file_path, 'rb') as file:
        file_head = file.read(8)

    # 检查文件头和魔数
    if file_head.startswith(b'%PDF-'):
        return 'PDF'
    elif file_head.startswith(b'\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1'):
        # 进一步检查二进制文件的类型
        with open(file_path, 'rb') as file:
            file.seek(512)  # 文件类型信息通常在512字节处
            data = file.read(8)
            if b'Word.Document' in data:
                return 'DOC'
            elif b'PowerPoint.Document' in data:
                return 'PPT'
        return 'Unknown'
    elif file_head.startswith(b'PK'):
        # 对于 DOCX 和 PPTX 文件，读取内容类型以区分
        with open(file_path, 'rb') as file:
            content = file.read()
            if b'word/' in content:
                return 'DOCX'
            elif b'ppt/' in content:
                return 'PPTX'
        return 'Unknown'

    return 'Unknown'


def convert_office_doc_kcf(input_filename: str, output_directory: str, target_format: str):
    """Converts a .doc file to a .docx file using the libreoffice CLI."""
    # NOTE(robinson) - In the future can also include win32com client as a fallback for windows
    # users who do not have LibreOffice installed
    # ref: https://stackoverflow.com/questions/38468442/
    #       multiple-doc-to-docx-file-conversion-using-python
    import subprocess
    status = True
    process_num = 0
    try:
        while status:
            res = subprocess.run(
                [
                    "soffice",
                    "--headless",
                    "--convert-to",
                    target_format,
                    "--outdir",
                    output_directory,
                    input_filename,
                ], capture_output=True, encoding='utf-8'
            )
            print('res.stdout', res.stdout)
            print('res.stderr', res.stderr)
            print('res.returncode', res.returncode)
            status = False
            if res.returncode == 1 and res.stdout == '':
                process_num += 1
                if process_num > 10:
                    print('调用soffice10次，不再重试')
                    raise Exception('解析失败')
                status = True
                print('调用soffice失败，重试')
        return res.stdout
    except FileNotFoundError:
        raise FileNotFoundError(
            """soffice command was not found. Please install libreoffice
            on your system and try again.

            - Install instructions: https://www.libreoffice.org/get-help/install-howto/
            - Mac: https://formulae.brew.sh/cask/libreoffice
            - Debian: https://wiki.debian.org/LibreOffice""",
        )

# 上传文件获取dmcid
class DmcUtil:
    def __init__(self, user, pwd):
        self.user = user
        self.pwd = pwd
        self.token = self.get_user_token()

    def get_user_token(self):
        url = dmc_url + dmc_login
        params = {
            "pwdhash": self.pwd,
            "username": self.user}
        headers = {'Content-Type': 'application/json'}
        response = requestsUtil.post(url, request.headers, data=json.dumps(params), headers=headers)
        # response = requestsUtil.post(url, json=params, headers=headers)
        user_token = json.loads(response.text)['userToken']
        return user_token

    def get_file_stream(self, url):
        headers = {'Content-Type': 'application/octet-stream', 'digi-middleware-auth-user': self.token}
        # response = requests.get(url, headers=headers)
        response = requestsUtil.get(url, request.headers, headers=headers)
        return response

    def upload_file(self, file_name, file_path):
        url = dmc_url + dmc_upload
        url = url.format(bucket=dmc_bucket_cloud)
        headers = {
            'digi-middleware-auth-user': self.token,
        }
        files = {
            'file': (file_name, open(file_path, 'rb'), 'text/plain')
        }
        # response = requests.post(url, headers=headers, files=files)
        response = requestsUtil.post(url, request.headers, headers=headers, files=files)
        dmc_id = json.loads(response.text).get('data').get("id")
        # url_final = url.replace('upload', 'download/') + dmc_id
        return dmc_id

    def judge_file_type(self, filepath):
        fileType = get_office_file_type(filepath)
        if fileType == 'Unknown':
            return fileType
        target_name = filepath + '.' + fileType.lower()
        try:
            os.rename(filepath, target_name)
        except:
            return target_name
        # 若filetype为ppt时，转为pptx
        if fileType == 'ppt':
            convert_office_doc_kcf(target_name, target_name[:target_name.rfind('/')], target_format="pptx")
            target_name = target_name[:target_name.rfind('.ppt')] + ".pptx"
        return target_name
## word
    def extract_word_pic(self, file_path):
        extract_imgs_path = file_path[:file_path.rfind('.')]+'_output' + '/'
        if not os.path.exists(extract_imgs_path):
            os.makedirs(extract_imgs_path)
        document = aw.Document(file_path)
        shapes = document.get_child_nodes(aw.NodeType.SHAPE, True)
        imageIndex = 0
        img_dmc_ids = []
        for shape in shapes:
            shape = shape.as_shape()
            if (shape.has_image):
                imageFileName = f"Image.ExportImages.{imageIndex}_{aw.FileFormatUtil.image_type_to_extension(shape.image_data.image_type)}"

                shape.image_data.save(extract_imgs_path + imageFileName)
                imageIndex += 1
                # 上传图片至dmc
                img_dmc_id = self.upload_file(imageFileName, extract_imgs_path + imageFileName)
                img_dmc_ids.append(img_dmc_id)
        return img_dmc_ids


    ## pptx
    def extract_pptx_pic(self, file_path):
        p_index, documents = 0, []
        prs = Presentation(file_path)
        result = file_path[:file_path.rfind('.pptx')]
        folder_name = f"{result}_output"
        image_count = 1
        img_dmc_ids = []
        if not os.path.exists(folder_name):
            os.makedirs(folder_name)
        for slide in prs.slides:
            html_content = "<div class='slide'>"
            for shape in slide.shapes:
                try:
                    if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
                        image = shape.image.blob
                        ext = shape.image.ext
                        image_name = os.path.basename(file_path) + 'page' + str(p_index + 1) + '.' + str(
                            image_count) + '.' + ext
                        # print(image_name)
                        image_path = folder_name + '/' + image_name
                        image_count += 1
                        with open(image_path, 'wb') as f:
                            f.write(image)
                        img_dmc_id = self.upload_file(image_name, image_path)
                        img_dmc_ids.append(img_dmc_id)
                        html_content += f"![]({image_name})"
                    elif shape.shape_type == MSO_SHAPE_TYPE.PLACEHOLDER:
                        if not shape.image:
                            continue
                        image = shape.image.blob
                        ext = shape.image.ext
                        image_name = os.path.basename(file_path) + 'page' + str(p_index + 1) + '.' + str(
                            image_count) + '.' + ext
                        image_path = folder_name + '/' + image_name
                        image_count += 1
                        with open(image_path, 'wb') as f:
                            f.write(image)
                        img_dmc_id = self.upload_file(image_name, image_path)
                        img_dmc_ids.append(img_dmc_id)
                        html_content += f"![]({image_name})"

                except Exception as e:
                    print("pptx无法解析的shape")
                    traceback.print_exc()
        return img_dmc_ids


    ## pdf
    def extract_pdf_pic(self, file_path):
        # Open document
        document = ap.Document(file_path)
        img_dmc_ids = []
        for pdfPage in document.pages:
            image_list = pdfPage.resources.images
            img_base_path = file_path[:file_path.rfind('.pdf')]
            img_base_path = f"{img_base_path}_output"
            if not os.path.exists(img_base_path):
                os.makedirs(img_base_path)
            for image in image_list:
                # print(image)
                try:
                    image_format = str(image.grayscaled.raw_format).lower()
                except:
                    image_format = "png"
                image_name = str(uuid.uuid4()) + '.' + image_format
                image_path = img_base_path + '/' + image_name
                outputImage = io.FileIO(image_path, "w")
                # Save output image
                image.save(outputImage)
                outputImage.close()
                img_dmc_id = self.upload_file(image_name, image_path)
                img_dmc_ids.append(img_dmc_id)
        return img_dmc_ids

    def extract_images_from_pdf(self, file_path):
        """
        从PDF文件中提取所有图片，修正旋转问题，并保存到指定目录

        参数:
            pdf_path: PDF文件的路径
            output_dir: 图片保存的目标目录

        返回:
            提取的图片数量
        """
        img_dmc_ids = []

        # 打开PDF文件
        pdf_document = fitz.open(file_path)
        image_count = 0
        img_base_path = file_path[:file_path.rfind('.pdf')]
        img_base_path = f"{img_base_path}_output"
        if not os.path.exists(img_base_path):
            os.makedirs(img_base_path)
        # 遍历每一页
        for page_num in range(pdf_document.page_count):
            # 获取当前页面
            page = pdf_document[page_num]

            # 获取页面上的图片
            images = page.get_images()

            # 遍历当前页面的所有图片
            for img_index, img in enumerate(images):
                # 获取图片信息
                xref = img[0]  # 图片的xref号
                base_image = pdf_document.extract_image(xref)
                image_bytes = base_image["image"]  # 获取图片数据
                image_ext = base_image["ext"]  # 获取图片扩展名

                try:
                    # 将图片字节数据转换为PIL Image对象
                    pil_image = Image.open(io.BytesIO(image_bytes))

                    # 获取图片的EXIF数据
                    try:
                        exif = pil_image.getexif()
                        if exif is not None:
                            # 处理图片方向
                            orientation = exif.get(274)  # 274是方向标签的ID
                            if orientation is not None:
                                # 根据EXIF方向信息进行旋转
                                if orientation == 3:
                                    pil_image = pil_image.rotate(180, expand=True)
                                elif orientation == 6:
                                    pil_image = pil_image.rotate(270, expand=True)
                                elif orientation == 8:
                                    pil_image = pil_image.rotate(90, expand=True)
                    except:
                        pass  # 如果没有EXIF数据，就保持原样

                    # 检查页面旋转信息
                    page_rotation = page.rotation
                    if page_rotation != 0:
                        pil_image = pil_image.rotate(-page_rotation, expand=True)

                    # 生成图片文件名
                    image_name = f"page_{page_num + 1}_img_{img_index + 1}.{image_ext}"
                    image_path = img_base_path + '/' + image_name

                    # 保存修正后的图片
                    if image_ext.lower() == 'jpg' or image_ext.lower() == 'jpeg':
                        pil_image.save(image_path, 'JPEG', quality=100, optimize=False, subsampling=0)
                    else:
                        pil_image.save(image_path)

                    image_count += 1
                    logger.info(f"已保存图片: {image_name}")
                    img_dmc_id = self.upload_file(image_name, image_path)
                    img_dmc_ids.append(img_dmc_id)
                except Exception as e:
                    logger.info(f"处理图片时出错 (页面 {page_num + 1}, 图片 {img_index + 1}): {str(e)}")
                    # 如果PIL处理失败，保存原始图片
                    image_path = img_base_path + '/' + f"page_{page_num + 1}_img_{img_index + 1}_original.{image_ext}"
                    with open(image_path, "wb") as image_file:
                        image_file.write(image_bytes)
                    img_dmc_id = self.upload_file(f"page_{page_num + 1}_img_{img_index + 1}_original.{image_ext}", image_path)
                    img_dmc_ids.append(img_dmc_id)

        pdf_document.close()
        return img_dmc_ids

