import cv2
import numpy as np
from PIL import Image
import img2pdf
import os
import traceback


class SmartImageSplitter:
    """
    智能长图切分器
    功能：
    1. 自动分页，严格遵守最大高度限制
    2. 绝不切分表格和图片（除非它们本身高度超过了页面最大高度）
    3. 可以在文本行之间进行切分
    """

    def __init__(self):
        pass

    def split_long_image(self, image_path, output_pdf_path,
                         min_page_height=800,
                         max_page_height=2000,
                         absolute_max_height=2000,  # 严格限制最大高度
                         content_safety_margin=30,
                         standardize_width=True,
                         target_width=None):
        """
        智能切分长图并生成PDF
        """
        try:
            # 1. 加载图像
            pil_img, cv_img, height, width = self._load_image(image_path)

            # 2. 快速内容分析
            content_analysis = self._analyze_content_fast(cv_img)

            # 3. 智能切分（严格高度限制 + 表格保护）
            split_positions = self._find_split_positions_strict(
                cv_img, content_analysis,
                min_page_height, max_page_height,
                absolute_max_height,
                content_safety_margin
            )

            # 4. 构建页面边界
            page_boundaries = self._build_page_boundaries(
                split_positions, height, min_page_height
            )

            # 5. 执行切分并生成PDF
            success = self._execute_split_and_pdf(
                pil_img, page_boundaries, output_pdf_path, width,
                standardize_width, target_width
            )

            return success

        except Exception as e:
            print(f"\n✗ 处理失败: {e}")
            traceback.print_exc()
            return False

    def _load_image(self, image_path):
        """加载图像"""
        if not os.path.exists(image_path):
            raise FileNotFoundError(f"文件不存在: {image_path}")

        pil_img = Image.open(image_path)

        if pil_img.mode != 'RGB':
            pil_img = pil_img.convert('RGB')

        cv_img = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)
        height, width = cv_img.shape[:2]

        return pil_img, cv_img, height, width

    def _analyze_content_fast(self, cv_img):
        """
        内容分析
        """
        height, width = cv_img.shape[:2]

        # 如果图片太大，降采样后分析
        scale = 1.0
        if width > 2000:
            scale = 2000 / width
            new_width = int(width * scale)
            new_height = int(height * scale)
            cv_img_small = cv2.resize(cv_img, (new_width, new_height))
        else:
            cv_img_small = cv_img

        gray = cv2.cvtColor(cv_img_small, cv2.COLOR_BGR2GRAY)

        # 1. 快速检测表格 (形态学 + 膨胀连接)
        table_regions = self._detect_tables_fast(gray, scale)

        # 2. 快速检测图片
        image_regions = self._detect_images_fast(cv_img_small, gray, scale)

        # 3. 检测横线
        horizontal_lines = self._detect_horizontal_lines_fast(gray, scale)

        # 4. 快速计算行空白比例 (用于判断是否切断了文字)
        row_white_ratio = self._calculate_row_white_ratio_fast(gray)

        # 5. 调整到原始尺寸
        if scale != 1.0:
            row_white_ratio = self._resize_row_ratio(row_white_ratio, height)

        return {
            'height': height,
            'width': width,
            'table_regions': table_regions,
            'image_regions': image_regions,
            'horizontal_lines': horizontal_lines,
            'row_white_ratio': row_white_ratio
        }

    def _resize_row_ratio(self, row_ratio, target_height):
        """将行白度比例调整到目标高度"""
        current_height = len(row_ratio)
        if current_height == target_height:
            return row_ratio
        indices = np.linspace(0, current_height - 1, target_height)
        resized = np.interp(indices, np.arange(current_height), row_ratio)
        return resized

    def _detect_tables_fast(self, gray, scale=1.0):
        """
        快速表格检测
        使用形态学操作，并加强了膨胀以连接断开的线条
        """
        height, width = gray.shape
        tables = []

        # 二值化
        _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

        # 动态核大小
        h_size = max(30, int(width / 25))
        v_size = max(30, int(width / 25))

        # 检测线条
        h_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (h_size, 1))
        v_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, v_size))

        h_lines = cv2.morphologyEx(binary, cv2.MORPH_OPEN, h_kernel)
        v_lines = cv2.morphologyEx(binary, cv2.MORPH_OPEN, v_kernel)

        # 合并
        table_lines = cv2.bitwise_or(h_lines, v_lines)

        # 关键：强力膨胀连接断点
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
        table_mask = cv2.dilate(table_lines, kernel, iterations=3)

        # 查找轮廓
        contours, _ = cv2.findContours(table_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        for contour in contours:
            x, y, w, h = cv2.boundingRect(contour)

            # 过滤条件
            if w > width * 0.15 and h > height * 0.015:
                # 验证内部线条密度
                roi = table_lines[y:y + h, x:x + w]
                line_density = np.sum(roi > 0) / (w * h)

                if line_density > 0.001:
                    tables.append({
                        'top': int(y / scale),
                        'bottom': int((y + h) / scale),
                        'left': int(x / scale),
                        'right': int((x + w) / scale)
                    })

        # 合并重叠区域
        tables = self._merge_overlapping_regions(tables, margin=40)
        return tables

    def _detect_images_fast(self, color_img, gray, scale=1.0):
        """快速图片检测"""
        height, width = gray.shape
        images = []

        edges = cv2.Canny(gray, 50, 150)
        block_h, block_w = 150, 150

        for y in range(0, height - block_h, block_h):
            for x in range(0, width - block_w, block_w):
                block_edges = edges[y:y + block_h, x:x + block_w]
                edge_density = np.sum(block_edges > 0) / (block_h * block_w)

                if edge_density > 0.12:
                    images.append({
                        'top': int(y / scale),
                        'bottom': int((y + block_h) / scale),
                        'left': int(x / scale),
                        'right': int((x + block_w) / scale)
                    })

        images = self._merge_overlapping_regions(images, margin=30)
        images = [img for img in images if (img['bottom'] - img['top']) > 40]
        return images

    def _detect_horizontal_lines_fast(self, gray, scale=1.0):
        """快速检测横线"""
        height, width = gray.shape
        _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        h_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (width // 20, 1))
        h_lines = cv2.morphologyEx(binary, cv2.MORPH_OPEN, h_kernel)
        contours, _ = cv2.findContours(h_lines, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        lines = []
        for contour in contours:
            x, y, w, h = cv2.boundingRect(contour)
            if w > width * 0.25:
                lines.append({
                    'y': int((y + h // 2) / scale),
                    'x': int(x / scale),
                    'length': int(w / scale)
                })
        return lines

    def _calculate_row_white_ratio_fast(self, gray):
        """快速计算行空白比例"""
        row_mean = np.mean(gray, axis=1)
        row_white_ratio = row_mean / 255.0
        return row_white_ratio

    def _merge_overlapping_regions(self, regions, margin=30):
        """合并重叠区域"""
        if not regions:
            return []
        regions.sort(key=lambda x: x['top'])
        merged = []
        current = regions[0].copy()
        for next_reg in regions[1:]:
            if next_reg['top'] < current['bottom'] + margin:
                current['bottom'] = max(current['bottom'], next_reg['bottom'])
                current['left'] = min(current['left'], next_reg.get('left', current['left']))
                current['right'] = max(current['right'], next_reg.get('right', current['right']))
            else:
                merged.append(current)
                current = next_reg.copy()
        merged.append(current)
        return merged

    def _find_split_positions_strict(self, cv_img, analysis,
                                     min_page_height, max_page_height,
                                     absolute_max_height,
                                     safety_margin):
        """
        严格切分算法
        1. 绝对不切分表格/图片（除非超大）
        2. 绝对不超过 absolute_max_height
        3. 优先在横线切分，其次在文本行间隙切分
        """
        height = analysis['height']
        row_white_ratio = analysis['row_white_ratio']

        # 构建安全掩膜 (True=可切, False=不可切)
        # 默认全部可切
        is_row_safe = np.ones(height, dtype=bool)

        # 标记表格和图片区域为不可切
        def mark_unsafe(regions, margin):
            for r in regions:
                t = max(0, r['top'] - margin)
                b = min(height, r['bottom'] + margin)
                is_row_safe[t:b] = False

        mark_unsafe(analysis['table_regions'], margin=40)
        mark_unsafe(analysis['image_regions'], margin=30)

        # 标记文本行内容为不可切 防止切断文字
        # 如果某一行太黑white_ratio < 0.95，则认为是文字行，不建议切分
        # 这样就实现了 "necessary split between text" 只在白行切分
        for y in range(height):
            if y < len(row_white_ratio) and row_white_ratio[y] < 0.95:
                is_row_safe[y] = False

        # 2. 识别优先切分线 (横线)
        priority_cuts = []
        page_width = analysis['width']
        for line in analysis['horizontal_lines']:
            y = line['y']
            in_table = False
            for t in analysis['table_regions']:
                if t['top'] <= y <= t['bottom']:
                    in_table = True
                    break

            if not in_table and line['length'] > page_width * 0.5:
                priority_cuts.append(y)

        # 构建保护区域列表 用于跳过逻辑
        protected_regions = []
        for table in analysis['table_regions']:
            protected_regions.append({
                'type': 'table',
                'top': max(0, table['top'] - 40),
                'bottom': min(height, table['bottom'] + 40)
            })
        for image in analysis['image_regions']:
            protected_regions.append({
                'type': 'image',
                'top': max(0, image['top'] - 30),
                'bottom': min(height, image['bottom'] + 30)
            })
        protected_regions.sort(key=lambda x: x['top'])

        # 贪婪切分循环
        split_points = []
        current_y = 0

        while current_y < height:
            # 理想切分点
            ideal_y = current_y + max_page_height
            # 绝对红线 (Hard Limit)
            hard_limit_y = current_y + absolute_max_height

            if ideal_y >= height:
                break

            # 从最小页高开始，到红线结束
            search_start = min(height, hard_limit_y)
            search_end = current_y + min_page_height

            if search_start <= search_end:
                break

            found_cut = -1

            # 检查是否有保护区域挡住了红线
            blocking_region = None
            for region in protected_regions:
                # 如果保护区域跨越了 hard_limit_y
                if region['top'] < hard_limit_y and region['bottom'] > hard_limit_y:
                    blocking_region = region
                    break

            if blocking_region:
                # 尝试在保护区域上方切分
                pre_cut_y = blocking_region['top']

                if pre_cut_y > search_end:
                    # 在上方寻找最佳切点
                    # 找横线
                    for cut_y in sorted(priority_cuts, reverse=True):
                        if search_end <= cut_y <= pre_cut_y:
                            found_cut = cut_y
                            break
                    # 找安全行 (文本间隙)
                    if found_cut == -1:
                        safe_indices = np.where(is_row_safe[search_end:pre_cut_y])[0]
                        if len(safe_indices) > 0:
                            found_cut = search_end + safe_indices[-1]

                    # 3. 实在找不到，就在保护区域紧贴着上方切
                    if found_cut == -1:
                        found_cut = pre_cut_y

                else:
                    # 在红线之前找一个空白的地方切
                    force_search_start = hard_limit_y
                    force_search_end = max(current_y + min_page_height, int(hard_limit_y - max_page_height * 0.2))

                    best_y = force_search_start
                    max_white = -1

                    for y in range(force_search_end, force_search_start):
                        if y < len(row_white_ratio):
                            if row_white_ratio[y] > max_white:
                                max_white = row_white_ratio[y]
                                best_y = y
                    found_cut = best_y

            else:
                # 没有挡路，正常寻找切点
                # 找横线
                for cut_y in sorted(priority_cuts, reverse=True):
                    if search_end <= cut_y <= search_start:
                        found_cut = cut_y
                        break

                # 找安全行 (文本间隙)
                if found_cut == -1:
                    safe_indices = np.where(is_row_safe[search_end:search_start])[0]
                    if len(safe_indices) > 0:
                        found_cut = search_end + safe_indices[-1]

                # 兜底：强制切分 (找最白的地方)
                if found_cut == -1:
                    emergency_start = max(search_end, int(search_start - max_page_height * 0.15))
                    best_y = search_start
                    max_white = -1
                    for y in range(emergency_start, search_start):
                        if y < len(row_white_ratio) and row_white_ratio[y] > max_white:
                            max_white = row_white_ratio[y]
                            best_y = y
                    found_cut = best_y

            split_points.append(found_cut)
            current_y = found_cut

        return split_points

    def _build_page_boundaries(self, split_positions, height, min_page_height):
        """构建页面边界"""
        boundaries = []
        if not split_positions:
            return [(0, height)]

        boundaries.append((0, split_positions[0]))
        for i in range(len(split_positions) - 1):
            boundaries.append((split_positions[i], split_positions[i + 1]))
        boundaries.append((split_positions[-1], height))
        return boundaries

    def _execute_split_and_pdf(self, pil_img, boundaries, output_path, width,
                               standardize_width=True, target_width=None):
        """执行分割并生成PDF"""
        temp_images = []
        try:
            output_dir = os.path.dirname(output_path)
            if output_dir and not os.path.exists(output_dir):
                os.makedirs(output_dir)

            if os.path.exists(output_path):
                try:
                    with open(output_path, 'ab'):
                        pass
                    os.remove(output_path)
                except PermissionError:
                    base, ext = os.path.splitext(output_path)
                    counter = 1
                    while os.path.exists(f"{base}_{counter}{ext}"):
                        counter += 1
                    output_path = f"{base}_{counter}{ext}"

            if target_width is None:
                target_width = width

            for idx, (start_y, end_y) in enumerate(boundaries):
                page_img = pil_img.crop((0, start_y, width, end_y))
                page_img = self._remove_black_borders(page_img)

                if standardize_width:
                    page_img = self._standardize_page_width(page_img, target_width)

                temp_path = f"temp_page_{idx:03d}.jpg"
                page_img.convert("RGB").save(temp_path, "JPEG", quality=95)
                temp_images.append(temp_path)

            with open(output_path, "wb") as f:
                f.write(img2pdf.convert(temp_images))

            for temp_file in temp_images:
                if os.path.exists(temp_file): os.remove(temp_file)
            return True

        except Exception as e:
            print(f"✗ 生成PDF失败: {e}")
            traceback.print_exc()
            for temp_file in temp_images:
                if os.path.exists(temp_file): os.remove(temp_file)
            return False

    def _remove_black_borders(self, pil_img, black_thresh=40):
        """去除黑边"""
        img_array = np.array(pil_img)
        height, width = img_array.shape[:2]
        if len(img_array.shape) == 3:
            gray_cols = np.mean(img_array, axis=(0, 2))
        else:
            gray_cols = np.mean(img_array, axis=0)
        is_black = gray_cols < black_thresh
        non_black_indices = np.where(~is_black)[0]
        if len(non_black_indices) == 0: return pil_img
        left = non_black_indices[0]
        right = non_black_indices[-1] + 1
        return pil_img.crop((left, 0, right, height))

    def _standardize_page_width(self, pil_img, target_width, background_color=(255, 255, 255)):
        """标准化宽度"""
        current_width, current_height = pil_img.size
        if current_width == target_width: return pil_img
        new_img = Image.new('RGB', (target_width, current_height), background_color)
        offset_x = (target_width - current_width) // 2
        new_img.paste(pil_img, (offset_x, 0))
        return new_img


def smart_split_image(image_path, output_pdf=None, **kwargs):
    if output_pdf is None:
        base_name = os.path.splitext(os.path.basename(image_path))[0]
        output_pdf = f"{base_name}_smart.pdf"
    splitter = SmartImageSplitter()
    return splitter.split_long_image(image_path, output_pdf, **kwargs)

