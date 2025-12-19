import json
import re
import traceback


def is_attachment(content, caption, footnote):
    has_kw_con = bool(re.search(r'附[件表录册]', content, re.I))
    has_kw_cap = bool(re.search(r'附[件表录册]', caption, re.I))
    has_kw_foo = bool(re.search(r'附[件表录册]', footnote, re.I))
    has_kw = has_kw_cap or has_kw_con or has_kw_foo
    m_caption = re.search(r'附[件表录册][:：\-_\s]*(?:[(\[]?(\d+)[)\]]?)', caption, re.I)
    m_footnote = re.search(r'附[件表录册][:：\-_\s]*(?:[(\[]?(\d+)[)\]]?)', footnote, re.I)
    m = m_caption or m_footnote

    return has_kw, int(m.group(1)) if m else 0


def is_main_number_with_level(content, item):
    """
    根据编号类型和 text_level 综合判定
    
    判定规则：
    1. 多级编号（如 5.2.2.1）：直接判定为标题，不依赖 text_level
    2. 单级编号（如 1 / 11）：必须有 text_level 才判定为标题
    3. 其他情况：判定为正文
    
    支持的格式：
    - 1 文本 | 1. 文本 | 1.2 文本 | 1.2. 文本（编号后有空格）
    - 1文本 | 11文本 | 1.2文本 | 11.1.2文本（编号后直接跟中文字符，无空格）
    
    :param content: 内容文本
    :param item: 完整的 item 字典
    :return: 匹配结果（如果是标题则返回 Match 对象，否则返回 None）
    """
    if not isinstance(content, (str, bytes)):
        return None
    

    num_match = re.match(r"^(\d+(?:\.\d+)*)\.?(?:\s+|(?=[\u4e00-\u9fa5]))", content)
    if not num_match:
        return None
    
    # 获取编号部分
    number_part = num_match.group(1)  # 如 "1", "11", "5.2.2.1", "11.1.2"
    
    # 确保编号后面还有内容（不能只有编号）
    match_end = num_match.end()
    remaining_content = content[match_end:].strip() if match_end < len(content) else ""
    
    # 如果是中文直接跟在编号后面的情况，remaining_content 可能为空
    # 需要检查编号后面是否直接跟着中文
    if not remaining_content:
        # 检查是否是 "11中文" 或 "1.2中文" 这种情况
        full_match = re.match(r"^(\d+(?:\.\d+)*)\.?([\u4e00-\u9fa5].*)$", content)
        if not full_match:
            return None
    
    # 第二步：区分多级编号和单级编号 加入单级编号的逻辑
    # 多级编号：包含至少一个点（如 "1.1", "5.2.2.1", "11.1.2"）
    # 单级编号：不包含点（如 "1", "2", "11"）
    is_multilevel = '.' in number_part
    
    # 第三步：根据编号类型判定
    if is_multilevel:
        # 多级编号：直接判定为标题，不依赖 text_level
        return num_match
    else:
        # 单级编号：必须有 text_level 才判定为标题
        text_level = item.get("text_level")
        if text_level is not None and str(text_level).strip() != "":
            return num_match  # 有 text_level，判定为标题
        else:
            return None  # 无 text_level，判定为正文


def is_main_number(content):
    """
    保留原有的简单正则匹配（用于前置页检测）
    支持编号后有空格或直接跟中文的情况
    """
    if not isinstance(content, (str, bytes)):
        return None
    # 匹配如 "2", "11", "2.1", "11.1.2" 开头
    # 后面可以是空格、点号，或直接跟中文字符
    return re.match(r"^(\d+(?:\.\d+)*)([\s.]|(?=[\u4e00-\u9fa5]))", content)


def get_number(content):
    if not isinstance(content, (str, bytes)):
        return None
    # 获取如 "2", "2.1", "4.5", "4.5.4"
    match = re.match(r"^(\d+(\.\d+)*)", content)
    if match:
        return match.group(1)
    return None


def get_title_number(content):
    # 匹配如 "6 试制样件及阶段性质量要求"
    match = re.match(r"^(\d+)\s", content)
    # '12. QUALITY SYSTEMS '
    match_ = re.match(r"^(\d+)\.\s+(.+)$", content)
    if match:
        res = match.group(1)
    if match_:
        res = match_.group(1)
    if match or match_:
        return res
    return None


def _safe_join_list(data):
    """安全地将列表转换为字符串"""
    if isinstance(data, list):
        return " ".join(str(x) for x in data if x)
    return str(data) if data else ""


def _detect_front_cutoff_page(data):
    """
    动态判断"前置页（封面 / 目录等）"截止到哪一页
    1. 先按 page_idx 聚合整页信息：
       - 是否像目录页（目录/目次/TABLE OF CONTENTS/CONTENTS/CONTENT 等）
       - 是否包含编号标题（1 / 1.1 / 4.5.3 等）
       - 是否为某个附件的起始页（附件1 / 附录2 等）
       - 是否包含"第x章"这种章节标题
       - 是否包含真正的标题（有 text_level 的单级编号）
    2. 如果有目录页：
         → 截止到最后一个目录页（但不能包含正文标题页）
    3. 否则，如果有"正文候选页"（编号标题 / 附件 / 第x章）：
         → 截止到第一个正文候选页的前一页
    4. 再否则：
         → 整本书都当前置页
    """
    if not data:
        return -1

    page_info = {}  # page_idx -> flags
    max_page_idx = -1

    for item in data:
        try:
            page_idx = int(item.get("page_idx", "0"))
        except Exception:
            page_idx = 0

        max_page_idx = max(max_page_idx, page_idx)

        # 初始化该页的信息
        info = page_info.setdefault(
            page_idx,
            {
                "has_toc_kw": False,
                "has_main_num": False,
                "has_attach_start": False,
                "has_chapter_kw": False,
                "has_real_title": False,  # 【新增】是否有真正的标题
            },
        )

        content = str(item.get("content", "") or "")

        # ==== 修改：使用 _safe_join_list 处理列表 ====
        caption = _safe_join_list(item.get("caption", []))
        footnote = _safe_join_list(item.get("footnote", []))

        text_all = content + caption + footnote
        upper_all = text_all.upper()

        # ==== 目录页检测 ====
        if (
                "目录" in text_all
                or "目次" in text_all
                or "本文件包含下列内容" in text_all
                or "Content" in upper_all
                or "TABLE OF CONTENTS" in upper_all
                or "CONTENTS" in upper_all
                or "CONTENT" in upper_all
        ):
            info["has_toc_kw"] = True

        # ==== 编号标题检测（1 / 1.1 / 4.5.3 开头） ====
        if is_main_number(content):
            info["has_main_num"] = True

        # 【新增】检测是否为真正的标题（有 text_level 的单级编号）
        if is_main_number_with_level(content, item):
            info["has_real_title"] = True

        # ==== 附件起始检测 ====
        is_atta, num = is_attachment(content, caption, footnote)
        if is_atta and num > 0:
            info["has_attach_start"] = True

        # ==== "第x章"章节标题检测 ====
        if re.search(r"第[一二三四五六七八九十百0-9]+章", text_all):
            info["has_chapter_kw"] = True

    # 收集页号
    toc_pages = [p for p, info in page_info.items() if info["has_toc_kw"]]
    main_pages = [
        p
        for p, info in page_info.items()
        if info["has_main_num"] or info["has_attach_start"] or info["has_chapter_kw"]
    ]
    # 【新增】收集包含真正标题的页面
    real_title_pages = [p for p, info in page_info.items() if info["has_real_title"]]

    # 1）优先用目录页作为前置页结束位置
    if toc_pages:
        front_cutoff = max(toc_pages)
        # 【关键修改】如果目录页之后紧跟着真正的标题页，则前置页截止到目录页
        # 如果目录页和标题页在同一页，则前置页截止到该页的前一页
        if real_title_pages:
            first_real_title_page = min(real_title_pages)
            if first_real_title_page <= front_cutoff:
                # 标题页在目录页范围内或之前，前置页截止到标题页的前一页
                front_cutoff = first_real_title_page - 1
    # 2）否则用"第一个正文候选页前一页"作为前置页结束位置
    elif main_pages:
        front_cutoff = min(main_pages) - 1
    # 3）再否则：整本书都当前置页
    else:
        front_cutoff = max_page_idx

    return front_cutoff if front_cutoff >= 0 else -1


def chunk_divide(data_json):
    try:
        data = data_json.get("technical_protocol_data") or []
        if not data:
            return []

        # ===== 先算出封面/目录等前置页截止到哪一页 =====
        front_cutoff_page = _detect_front_cutoff_page(data)

        technical_protocol_data = []
        i = 0
        n = len(data)
        idx = 0

        while i < n:
            item = data[i]
            content = item.get("content", "")
            try:
                page_idx = int(item.get("page_idx", "0"))
            except Exception:
                page_idx = 0

            caption = _safe_join_list(item.get("caption", []))
            footnote = _safe_join_list(item.get("footnote", []))

            is_atta, num = is_attachment(content, caption, footnote)

            # ===== 0. 封面 / 目录 / 前置页：按"每页合并" =====
            if front_cutoff_page >= 0 and page_idx <= front_cutoff_page:
                current_page = page_idx
                merged_contents = []
                merged_items = []

                # 把同一页、且属于前置页的所有 item 合并为一个 chunk
                while i < n:
                    it = data[i]
                    try:
                        it_page_idx = int(it.get("page_idx", "0"))
                    except Exception:
                        it_page_idx = 0

                    # 一旦换页了，或者超过 front_cutoff_page，就停
                    if it_page_idx != current_page or it_page_idx > front_cutoff_page:
                        break

                    c = it.get("content", "") or ""
                    cap = _safe_join_list(it.get("caption", []))
                    foo = _safe_join_list(it.get("footnote", []))
                    full_content = cap + c + foo

                    if full_content and full_content.strip():
                        merged_contents.append(full_content)
                        merged_items.append(it)

                    i += 1

                # 聚合当前页的图片 / 表格 dmc_id
                img_dmc_id_list = []
                table_dmc_id_list = []
                for it in merged_items:
                    img_id = it.get("img_dmc_id")
                    if img_id:
                        img_dmc_id_list.append(img_id)
                    tbl_id = it.get("table_dmc_id")
                    if tbl_id:
                        table_dmc_id_list.append(tbl_id)

                if merged_contents:
                    technical_protocol_data.append({
                        "id": str(idx),
                        "content": "\n".join(merged_contents),
                        "page_idx": [str(current_page)],
                        "table_dmc_id_list": table_dmc_id_list,
                        "img_dmc_id_list": img_dmc_id_list,
                    })
                    idx += 1

                continue

            # ===== 1. 主编号合并逻辑（如 "2", "4.5" 等） =====
            num_match = is_main_number_with_level(content, item)
            if num_match and page_idx > front_cutoff_page and not (is_atta and num > 0):
                page_idx_list = [str(page_idx)]
                this_number = get_number(content)

                merged_contents = [content]
                merged_items = [item]

                i += 1
                while i < n:
                    next_item = data[i]
                    next_content = next_item.get("content", "")
                    try:
                        next_page_idx = int(next_item.get("page_idx", "0"))
                    except Exception:
                        next_page_idx = 0

                    next_caption = _safe_join_list(next_item.get("caption", []))
                    next_footnote = _safe_join_list(next_item.get("footnote", []))

                    # 检查下一个块的类型
                    next_type = next_item.get("type", "")

                    next_num_match = is_main_number_with_level(next_content, next_item)
                    next_number = get_number(next_content) if next_num_match else None
                    next_is_atta, next_num = is_attachment(next_content, next_caption, next_footnote)

                    # 如果遇到下级编号,且属于当前主编号,则停止
                    if next_num_match and next_number and next_number != this_number and next_number.startswith(
                            this_number + "."):
                        break
                    # 如果遇到其他主编号,停止
                    if next_num_match and next_number != this_number:
                        break

                    # 如果遇到附件的开头,也停止合并
                    if next_is_atta and next_num > 0:
                        break

                    # ===== list类型合并（不判断为标题） =====
                    if next_type == "list":
                        merged_contents.append(next_content)
                        merged_items.append(next_item)
                        page_idx_list.append(str(next_page_idx))
                        i += 1
                        continue

                    merged_contents.append(next_content)
                    merged_items.append(next_item)
                    page_idx_list.append(str(next_page_idx))
                    i += 1

                img_dmc_id_list = []
                table_dmc_id_list = []
                for it in merged_items:
                    img_id = it.get("img_dmc_id")
                    if img_id:
                        img_dmc_id_list.append(img_id)
                    tbl_id = it.get("table_dmc_id")
                    if tbl_id:
                        table_dmc_id_list.append(tbl_id)

                technical_protocol_data.append({
                    "id": str(idx),
                    "content": "\n".join([c for c in merged_contents if c is not None]),
                    "page_idx": list(dict.fromkeys(page_idx_list)),
                    "table_dmc_id_list": table_dmc_id_list,
                    "img_dmc_id_list": img_dmc_id_list,
                })
                idx += 1
                continue

            # ===== 2. 附件分割处理逻辑 =====
            if is_atta and num > 0 and page_idx > front_cutoff_page:
                page_idx_list = [str(page_idx)]
                content_ = caption + "\n" + content + "\n" + footnote

                merged_contents = [content_]
                merged_items = [item]

                i += 1
                while i < n:
                    next_item = data[i]
                    next_content = next_item.get("content", "")
                    try:
                        next_page_idx = int(next_item.get("page_idx", "0"))
                    except Exception:
                        next_page_idx = 0

                    next_caption = _safe_join_list(next_item.get("caption", []))
                    next_footnote = _safe_join_list(next_item.get("footnote", []))

                    next_is_atta, next_num = is_attachment(next_content, next_caption, next_footnote)

                    # 遇到新的附件，停止合并
                    if next_is_atta and next_num > 0 and next_num != num:
                        break

                    # 遇到真正的主编号标题，停止合并
                    if is_main_number_with_level(next_content, next_item):
                        break

                    # list类型合并进来
                    next_type = next_item.get("type", "")
                    if next_type == "list":
                        next_content_ = next_caption + "\n" + next_content + "\n" + next_footnote
                        merged_contents.append(next_content_)
                        merged_items.append(next_item)
                        page_idx_list.append(str(next_page_idx))
                        i += 1
                        continue

                    next_content_ = next_caption + "\n" + next_content + "\n" + next_footnote
                    merged_contents.append(next_content_)
                    merged_items.append(next_item)
                    page_idx_list.append(str(next_page_idx))
                    i += 1

                img_dmc_id_list = []
                table_dmc_id_list = []
                for it in merged_items:
                    img_id = it.get("img_dmc_id")
                    if img_id:
                        img_dmc_id_list.append(img_id)
                    tbl_id = it.get("table_dmc_id")
                    if tbl_id:
                        table_dmc_id_list.append(tbl_id)

                technical_protocol_data.append({
                    "id": str(idx),
                    "content": "\n".join([c for c in merged_contents if c is not None]),
                    "page_idx": list(dict.fromkeys(page_idx_list)),
                    "table_dmc_id_list": table_dmc_id_list,
                    "img_dmc_id_list": img_dmc_id_list,
                })
                idx += 1
                continue

            # 3. 其他情况，直接略过
            i += 1

    except Exception as e:
        print(e)
        print(traceback.format_exc())
        technical_protocol_data = []

    # ====== parent_title_list 处理 ======
    technical_protocol_data_new = []
    title_pattern = r'^(\d+(?:\.\d+)*)'

    # 第一步：构建标题索引（记录每个编号的所有出现位置）
    title_index = {}  # {编号: [(索引位置, 完整内容), ...]}
    for idx, item in enumerate(technical_protocol_data):
        content = item.get("content", "")
        m = re.match(title_pattern, content.strip())
        if m:
            title_num = m.group(1)
            if title_num not in title_index:
                title_index[title_num] = []
            title_index[title_num].append((idx, content))

    # 第二步：为每个条目查找正确的父标题
    for idx, item in enumerate(technical_protocol_data):
        content = item.get("content", "")
        m = re.match(title_pattern, content.strip())
        parent_title_list = []

        if m:
            current_title = m.group(1)
            parts = current_title.split('.')

            # 从最近的父级向上查找
            for level_idx in range(len(parts) - 1, 0, -1):
                parent_title = ".".join(parts[:level_idx])

                # 在 title_index 中查找父编号
                if parent_title in title_index:
                    # 关键修改：找到**当前条目之前**最接近的那个父标题
                    candidates = title_index[parent_title]

                    # 过滤出在当前条目之前的所有父标题候选
                    valid_candidates = [(pos, txt) for pos, txt in candidates if pos < idx]

                    if valid_candidates:
                        # 选择距离当前条目最近的那个
                        closest_parent = max(valid_candidates, key=lambda x: x[0])
                        parent_title_list.append(closest_parent[1])
                    else:
                        # 如果没有找到之前的，说明结构有问题，跳出循环
                        break

        ordered_item = {
            "id": item.get("id"),
            "content": item.get("content"),
            "page_idx": item.get("page_idx"),
            "parent_title_list": parent_title_list,
            "table_dmc_id_list": item.get("table_dmc_id_list", []),
            "img_dmc_id_list": item.get("img_dmc_id_list", []),
        }

        technical_protocol_data_new.append(ordered_item)

    return technical_protocol_data_new


if __name__ == "__main__":
    with open(
            r'D:\my_projects\凯众\两支接口代仓\doc_recognition\doc_recognition\kz_api\kz_tech_pdfparse\技术协议-样本5.json',
            'r',
            encoding='utf-8') as f:
        data_json = json.load(f)
    data = {"technical_protocol_data": data_json}
    a = chunk_divide(data)
    print(a)