import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import img2pdf
import os
import traceback



class SmartImageSplitter:
    """
    智能图片切分器 - 避免切分表格和图片，支持按下划线切分
    """

    def __init__(self):
        pass

    def split_long_image(self, image_path, output_pdf_path,
                         min_page_height=200,
                         max_page_height=1000,
                         content_safety_margin=30,
                         standardize_width=True,
                         target_width=None):
        """
        参数:
        - image_path: 输入图片路径
        - output_pdf_path: 输出PDF路径
        - min_page_height: 最小页高(像素)
        - max_page_height: 最大页高(像素)
        - content_safety_margin: 内容安全边距
        - standardize_width: 是否标准化页面宽度
        - target_width: 目标宽度，None表示使用最大宽度
        """

        # 1. 加载图像
        pil_img, cv_img, height, width = self._load_image(image_path)

        # 2. 内容分析
        content_analysis = self._analyze_content(cv_img)

        # 3. 检测安全分割位置
        split_positions = self._find_split_positions(
            cv_img, content_analysis,
            min_page_height, max_page_height,
            content_safety_margin
        )

        # 4. 构建页面边界
        page_boundaries = self._build_page_boundaries(
            split_positions, height, min_page_height
        )

        # print(f"   分割为 {len(page_boundaries)} 页")

        # 5. 分析每页宽度，确定标准化目标宽度
        if standardize_width:
            page_widths = []
            for start_y, end_y in page_boundaries:
                # 裁剪页面
                page_img = pil_img.crop((0, start_y, width, end_y))
                # 计算有效内容宽度（去除两侧空白）
                content_width = self._calculate_content_width(page_img)
                page_widths.append(content_width)

            if target_width is None:
                # 使用最大宽度作为目标宽度
                target_width = max(page_widths)
                # print(f"   自动确定目标宽度: {target_width}px")
            # else:
                # print(f"   使用指定目标宽度: {target_width}px")

        # 6. 执行分割并生成PDF
        success = self._execute_split_and_pdf(
            pil_img, page_boundaries, output_pdf_path, width,
            standardize_width=standardize_width,
            target_width=target_width
        )


        return success

    def _load_image(self, image_path):
        """加载图像"""
        if not os.path.exists(image_path):
            raise FileNotFoundError(f"文件不存在: {image_path}")

        # 使用PIL加载并转换为RGB
        pil_img = Image.open(image_path)

        if pil_img.mode in ("RGBA", "LA", "P"):
            # 处理透明或调色板图像
            pil_img = pil_img.convert("RGB")
        else:
            pil_img = pil_img.convert("RGB")

        # 转换为OpenCV格式
        cv_img = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)
        height, width = cv_img.shape[:2]

        return pil_img, cv_img, height, width

    def _calculate_content_width(self, pil_img, white_threshold=220):
        """
        计算页面有效内容宽度（去除两侧空白）
        """
        # 转换为OpenCV格式
        cv_img = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)

        # 转换为灰度
        gray = cv2.cvtColor(cv_img, cv2.COLOR_BGR2GRAY)

        # 计算每列的白色像素比例
        col_white_ratios = np.sum(gray > white_threshold, axis=0) / gray.shape[0]

        # 从左到右找到第一个非白色列
        left = 0
        for i in range(gray.shape[1]):
            if col_white_ratios[i] < 0.95:  # 95%以下认为是内容
                left = max(0, i - 5)  # 保留一点边距
                break

        # 从右到左找到第一个非白色列
        right = gray.shape[1]
        for i in range(gray.shape[1] - 1, -1, -1):
            if col_white_ratios[i] < 0.95:
                right = min(gray.shape[1], i + 5)
                break

        content_width = right - left

        # 如果内容宽度很小，返回原始宽度
        if content_width < gray.shape[1] * 0.3:
            return gray.shape[1]

        return content_width

    def _standardize_page_width(self, pil_img, target_width, background_color=(255, 255, 255)):
        """
        标准化页面宽度，将窄页面填充为指定宽度

        参数:
        - pil_img: PIL图像对象
        - target_width: 目标宽度
        - background_color: 填充背景颜色，默认为白色
        """
        current_width, current_height = pil_img.size

        # 如果当前宽度已经等于目标宽度，直接返回
        if current_width == target_width:
            return pil_img

        # 如果当前宽度大于目标宽度，需要裁剪（通常不会发生）
        if current_width > target_width:
            # 计算居中裁剪位置
            left = (current_width - target_width) // 2
            right = left + target_width
            return pil_img.crop((left, 0, right, current_height))

        # 当前宽度小于目标宽度，创建新图像并居中放置原图
        new_img = Image.new('RGB', (target_width, current_height), background_color)

        # 计算居中放置位置
        left = (target_width - current_width) // 2
        new_img.paste(pil_img, (left, 0))

        return new_img

    def _detect_text_blocks(self, gray, min_w=20, min_h=5):
        """
        检测文本行区域，用于构建禁止切分掩膜
        """
        # 二值化
        _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

        # 水平膨胀，将字符连成行
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (20, 1))
        dilated = cv2.morphologyEx(binary, cv2.MORPH_DILATE, kernel)

        # 查找轮廓
        contours, _ = cv2.findContours(dilated, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        text_blocks = []
        for c in contours:
            x, y, w, h = cv2.boundingRect(c)
            if w > min_w and h > min_h:
                text_blocks.append({
                    'top': y,
                    'bottom': y + h,
                    'left': x,
                    'right': x + w
                })
        return text_blocks

    def _analyze_content(self, cv_img):
        """
        分析图像内容
        返回：内容分析结果
        """
        height, width = cv_img.shape[:2]
        gray = cv2.cvtColor(cv_img, cv2.COLOR_BGR2GRAY)

        analysis = {
            'height': height,
            'width': width,
            'table_regions': self._detect_tables(gray),
            'image_regions': self._detect_images(cv_img, gray),
            'text_regions': self._detect_text_blocks(gray),  # <--- 新增这一行
            'horizontal_lines': self._detect_horizontal_lines(gray),
            'blank_regions': self._detect_blank_regions(gray),
            'content_density': self._calculate_content_density(gray),
            'vertical_density_map': self._calculate_vertical_density(gray),
            'row_white_ratio': self._calculate_row_white_ratio(gray)
        }

        return analysis

    def _detect_tables(self, gray):
        """
        检测表格区域
        结合线检测和区域分析
        """
        height, width = gray.shape
        tables = []

        # 1. 二值化
        _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

        # 2. 检测水平和垂直线
        horizontal_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (40, 1))
        vertical_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, 40))

        horizontal_lines = cv2.morphologyEx(binary, cv2.MORPH_OPEN, horizontal_kernel)
        vertical_lines = cv2.morphologyEx(binary, cv2.MORPH_OPEN, vertical_kernel)

        # 3. 合并表格线
        table_lines = cv2.bitwise_or(horizontal_lines, vertical_lines)

        # 4. 查找表格区域
        contours, _ = cv2.findContours(table_lines, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        for contour in contours:
            x, y, w, h = cv2.boundingRect(contour)

            # 过滤条件：宽度足够，有一定高度，不是整张图
            if (w > width * 0.3 and h > height * 0.05 and
                    w < width * 0.95 and h < height * 0.8):

                # 计算表格线密度
                roi = table_lines[y:y + h, x:x + w]
                line_density = np.sum(roi > 0) / (w * h)

                # 判断是否为表格（线密度较高）
                if line_density > 0.01:  # 调整阈值
                    tables.append({
                        'top': y,
                        'bottom': y + h,
                        'x': x,
                        'w': w,
                        'h': h,
                        'left': x,
                        'right': x + w,
                        'line_density': line_density
                    })

        return tables

    def _detect_horizontal_lines(self, gray, min_length_ratio=0.3):
        """
        检测横线并区分表格/正文
        返回: [{'y':int,'length':int,'thickness':int,'is_table_line':bool}]
        """
        h, w = gray.shape
        min_len = int(w * min_length_ratio)

        # 形态学提取横线
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (min_len // 4, 3))
        bin_img = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C,
                                        cv2.THRESH_BINARY_INV, 35, 10)
        morph = cv2.morphologyEx(bin_img, cv2.MORPH_OPEN, kernel, iterations=1)
        contours, _ = cv2.findContours(morph, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        lines = []
        for c in contours:
            x, y, ww, hh = cv2.boundingRect(c)
            if ww < min_len or hh > 15:
                continue
            line = {
                "y": y + hh // 2,
                "length": ww,
                "thickness": hh,
                "bbox": (x, y, x + ww, y + hh),
                "x": x,
                "end_x": x + ww,
                "is_table_line": False
            }
            lines.append(line)

        return lines

    def _classify_lines(self, lines, tables, images, density_map,
                        table_vertical_map, row_white_ratio, page_width,
                        overlap_ratio=0.6):
        for line in lines:
            y = line["y"]
            bbox = line["bbox"]
            line["is_table_line"] = True
            line["is_separator"] = False

            # 先看是否与表格/图片重叠
            if self._bbox_overlap_regions(bbox, tables, overlap_ratio) or \
                    self._bbox_overlap_regions(bbox, images, overlap_ratio=0.3):
                continue

            vert_density = table_vertical_map.get(y, 0)
            content_density = density_map.get(y, 0)
            upper_blank, lower_blank = self._line_surrounding_blankness(row_white_ratio, y, padding=25)

            looks_like_table = (vert_density > 0.35 or content_density > 0.45)
            looks_like_separator = (
                    line["length"] >= page_width * 0.8 and
                    upper_blank >= 0.85 and
                    lower_blank >= 0.85
            )

            if looks_like_separator and not looks_like_table:
                line["is_table_line"] = False
                line["is_separator"] = True

        return lines

    def _bbox_overlap_regions(self, bbox, regions, overlap_ratio=0.5):
        x1, y1, x2, y2 = bbox
        bb_area = (x2 - x1) * (y2 - y1)
        for r in regions:
            rx1, ry1, rx2, ry2 = r['left'], r['top'], r['right'], r['bottom']
            ix1, iy1 = max(x1, rx1), max(y1, ry1)
            ix2, iy2 = min(x2, rx2), min(y2, ry2)
            if ix1 >= ix2 or iy1 >= iy2:
                continue
            inter = (ix2 - ix1) * (iy2 - iy1)
            if inter / bb_area >= overlap_ratio:
                return True
        return False

    def _detect_images(self, color_img, gray):
        """
        检测图表区域
        """
        height, width = gray.shape
        images = []

        # 使用Canny边缘检测
        edges = cv2.Canny(gray, 50, 150)

        # 查找轮廓
        contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        for contour in contours:
            x, y, w, h = cv2.boundingRect(contour)

            # 过滤太小或太大的区域
            min_area = width * height * 0.005  # 最小面积0.5%
            max_area = width * height * 0.8  # 最大面积80%
            area = w * h

            if min_area < area < max_area and w > 50 and h > 50:
                # 分析区域特征
                roi = color_img[y:y + h, x:x + w]

                # 计算颜色方差（图片颜色变化大）
                color_std = np.std(roi)

                # 计算边缘密度
                roi_edges = edges[y:y + h, x:x + w]
                edge_density = np.sum(roi_edges > 0) / area

                # 判断是否为图片
                if color_std > 20 and edge_density > 0.02:
                    images.append({
                        'top': y,
                        'bottom': y + h,
                        'x': x,
                        'w': w,
                        'h': h,
                        'left': x,
                        'right': x + w,
                        'color_std': color_std,
                        'edge_density': edge_density
                    })

        return images

    def _detect_blank_regions(self, gray, blank_threshold=0.8):
        """
        检测空白区域
        """
        height, width = gray.shape
        blank_regions = []

        # 计算每行的白色像素比例
        row_white_ratios = np.sum(gray > 200, axis=1) / width

        # 检测连续空白区域
        in_blank = False
        blank_start = 0

        for y in range(height):
            if row_white_ratios[y] > blank_threshold and not in_blank:
                in_blank = True
                blank_start = y
            elif row_white_ratios[y] <= blank_threshold and in_blank:
                in_blank = False
                blank_end = y
                blank_height = blank_end - blank_start

                if blank_height > 20:  # 最小空白高度
                    blank_regions.append({
                        'top': blank_start,
                        'bottom': blank_end,
                        'height': blank_height,
                        'white_ratio': np.mean(row_white_ratios[blank_start:blank_end])
                    })

        return blank_regions

    def _calculate_content_density(self, gray, window_size=50):
        """
        计算内容密度图
        """
        height, width = gray.shape
        density_map = []

        for y in range(0, height, window_size // 2):
            window_top = max(0, y - window_size // 2)
            window_bottom = min(height, y + window_size // 2)

            window = gray[window_top:window_bottom, :]
            non_white_ratio = np.sum(window < 200) / window.size

            density_map.append({
                'y': y,
                'density': non_white_ratio
            })

        return density_map

    def _calculate_vertical_density(self, gray, window=25):
        """
        统计每行附近的竖线密度，供横线分类参考
        """
        h, w = gray.shape
        _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, 20))
        vertical = cv2.morphologyEx(binary, cv2.MORPH_OPEN, kernel)
        density = {}
        for y in range(h):
            top = max(0, y - window)
            bottom = min(h, y + window)
            area = vertical[top:bottom, :]
            density[y] = float(np.sum(area > 0)) / max(1, area.size)
        return density

    def _calculate_row_white_ratio(self, gray):
        ratios = np.sum(gray > 200, axis=1) / gray.shape[1]
        return ratios.tolist()

    def _line_surrounding_blankness(self, row_white_ratio, center, padding=25):
        h = len(row_white_ratio)
        top = max(0, center - padding)
        bottom = min(h, center + padding)
        upper = row_white_ratio[top:center] if center > top else [1.0]
        lower = row_white_ratio[center:bottom] if bottom > center else [1.0]
        upper_mean = float(np.mean(upper)) if upper else 1.0
        lower_mean = float(np.mean(lower)) if lower else 1.0
        return upper_mean, lower_mean

    def _find_split_positions(self, cv_img, analysis,
                              min_page_height, max_page_height,
                              safety_margin):
        height = analysis['height']

        # 1. 构建“安全切分掩膜” (True=可切, False=不可切)
        is_row_safe = np.ones(height, dtype=bool)

        # 标记不可切区域
        def mark_unsafe(regions, margin):
            for r in regions:
                t = max(0, r['top'] - margin)
                b = min(height, r['bottom'] + margin)
                is_row_safe[t:b] = False

        # 表格、图片、文本行 为不可切分
        mark_unsafe(analysis['table_regions'], margin=5)
        mark_unsafe(analysis['image_regions'], margin=5)
        mark_unsafe(analysis['text_regions'], margin=2)  # 文本行边缘留2px缓冲

        # 识别高优先级的分割线（如下划线）
        # 只有当分割线位于安全区域（或仅穿过空白）时才有效
        priority_cuts = []
        row_white_ratio = analysis['row_white_ratio']
        page_width = analysis['width']

        # 复用之前的横线分类逻辑，但加上 is_row_safe 校验
        for line in analysis['horizontal_lines']:
            y = line['y']
            # 如果这条线本身就是表格线，跳过
            # 如果这条线所在的行被标记为 unsafe (比如在文本块内部)，也跳过
            # 但注意：横线本身会被识别为文本块，所以这里要特殊处理：
            # 如果是长横线且周围是白的，我们认为它是合法的分割符，强制设为 Safe
            upper_blank, lower_blank = self._line_surrounding_blankness(row_white_ratio, y, padding=10)
            if line['length'] > page_width * 0.6 and upper_blank > 0.9 and lower_blank > 0.9:
                priority_cuts.append(y)
                # 强制标记该行及附近为安全，允许在此切分
                is_row_safe[max(0, y - 5):min(height, y + 5)] = True

        # 3. 开始贪婪切分
        split_points = []
        current_y = 0

        while current_y < height:
            # 理想切分目标：当前位置 + 最大页高
            target_y = current_y + max_page_height

            # 如果剩余部分小于最大页高，直接结束
            if target_y >= height:
                break

            # 在 [current_y + min_page_height, target_y] 范围内寻找最佳切点
            # 搜索方向：从下往上（优先切得长一点）
            search_start = target_y
            search_end = current_y + min_page_height

            found_cut = -1

            # A. 优先查找 priority_cuts (显式分割线)
            for cut_y in sorted(priority_cuts, reverse=True):
                if search_end <= cut_y <= search_start:
                    found_cut = cut_y
                    break

            # B. 如果没找到分割线，查找 mask 为 True 的安全行
            if found_cut == -1:
                # 从 target_y 向上遍历到 search_end
                # 优化：使用 numpy 快速查找
                safe_indices = np.where(is_row_safe[search_end:search_start])[0]
                if len(safe_indices) > 0:
                    # 找到最靠下的安全点 (indices 是相对于 search_end 的偏移)
                    found_cut = search_end + safe_indices[-1]

            # C. 决策
            if found_cut != -1:
                split_points.append(found_cut)
                current_y = found_cut
            else:
                # 紧急情况：范围内全是不可切区域（比如超长表格或超长文本块）
                # 此时只能强行切分，但尽量切在“相对”空白的地方

                # 在 content_density 中找最稀疏的点
                best_emergency_cut = target_y
                min_density = 1.0

                # 限制搜索范围，避免切得太短
                emergency_start = int(current_y + max_page_height * 0.8)
                emergency_end = target_y

                density_map = {d['y']: d['density'] for d in analysis['content_density']}

                for y in range(emergency_start, emergency_end):
                    d = density_map.get(y, 1.0)
                    if d < min_density:
                        min_density = d
                        best_emergency_cut = y

                split_points.append(best_emergency_cut)
                current_y = best_emergency_cut

        return split_points

    def _build_page_boundaries(self, split_positions, height, min_page_height):
        """
        构建页面边界
        """
        if not split_positions:
            return [(0, height)]

        boundaries = []
        last_end = 0

        for split_y in split_positions:
            page_height = split_y - last_end

            if page_height >= min_page_height:
                boundaries.append((last_end, split_y))
                last_end = split_y

        # 添加最后一页
        if last_end < height:
            boundaries.append((last_end, height))

        return boundaries

    def _execute_split_and_pdf(self, pil_img, boundaries, output_path, width,
                               standardize_width=True, target_width=None):
        """
        执行分割并生成PDF
        """
        temp_images = []

        try:
            # 确保输出目录存在
            output_dir = os.path.dirname(output_path)
            if output_dir and not os.path.exists(output_dir):
                os.makedirs(output_dir)

            # 如果没有指定目标宽度，使用原始宽度
            if target_width is None:
                target_width = width

            # 分割图像
            for idx, (start_y, end_y) in enumerate(boundaries):

                # 裁剪页面
                page_img = pil_img.crop((0, start_y, width, end_y))

                # 先去除左右黑色填充条
                page_img = self._remove_black_borders(page_img, black_thresh=40, black_ratio=0.98)

                # 标准化页面宽度
                if standardize_width:
                    page_img = self._standardize_page_width(page_img, target_width, background_color=(255, 255, 255))


                # 保存临时文件（确保RGB）
                temp_path = f"temp_page_{idx:03d}.jpg"
                page_img.convert("RGB").save(temp_path, "JPEG", quality=95, dpi=(150, 150))
                temp_images.append(temp_path)


            # 生成PDF
            with open(output_path, "wb") as f:
                f.write(img2pdf.convert(temp_images))


            # 清理临时文件
            for temp_file in temp_images:
                if os.path.exists(temp_file):
                    os.remove(temp_file)

            return True

        except Exception as e:
            print(f"分割失败: {e}")
            traceback.print_exc()

            # 清理临时文件
            for temp_file in temp_images:
                if os.path.exists(temp_file):
                    os.remove(temp_file)

            return False


    def _remove_black_borders(self, pil_img, black_thresh=40, black_ratio=0.98):
        """
        去除左右两侧接近纯黑的填充条（通常是黑边），返回裁剪后的图像。
        参数:
         - black_thresh: 被视为黑色的灰度阈值（0-255）
         - black_ratio: 一列中黑色像素比例超过此值则认为该列为黑边
        """
        # 转为灰度并用OpenCV处理列统计


        img_rgb = pil_img.convert("RGB")
        gray = cv2.cvtColor(np.array(img_rgb), cv2.COLOR_RGB2GRAY)
        h, w = gray.shape

        # 每列黑像素比例（灰度小于阈值）
        col_black_ratio = np.sum(gray < black_thresh, axis=0) / float(h)

        # 找到最左第一个非黑列
        left = 0
        for i in range(w):
            if col_black_ratio[i] < black_ratio:
                left = max(0, i - 1)
                break
        # 找到最右第一个非黑列
        right = w
        for i in range(w - 1, -1, -1):
            if col_black_ratio[i] < black_ratio:
                right = min(w, i + 1)
                break

        # 如果没有检测到明显黑边，直接返回原图
        if left == 0 and right == w:
            return pil_img

        # 防止误裁剪：裁剪后宽度不能太窄（至少保留原宽的30%）
        if (right - left) < (w * 0.3):
            return pil_img

        # 执行裁剪并返回
        return pil_img.crop((left, 0, right, h))


def smart_split_image(image_path, output_pdf=None, **kwargs):
    if output_pdf is None:
        base = os.path.splitext(os.path.basename(image_path))[0]
        output_pdf = f"{base}_smart.pdf"

    splitter = SmartImageSplitter()

    return splitter.split_long_image(image_path, output_pdf, **kwargs)


