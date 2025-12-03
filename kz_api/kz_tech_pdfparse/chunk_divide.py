#chunk_divide.py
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


def is_main_number(content):
    if not isinstance(content, (str, bytes)):
        return None  # 或者返回一个默认值
    # 匹配如 "2", "2.1", "4.5", "4.5.4" 开头（后面可以是空格或字符）
    return re.match(r"^(\d+(\.\d+)*)([\s.])", content)


def get_number(content):
    if not isinstance(content, (str, bytes)):
        return None
        # 获取如 "2", "2.1", "4.5", "4.5.4"
    match = re.match(r"^(\d+(\.\d+)*)", content)
    if match:
        return match.group(1)
    return None


def is_special_title(content):
    if not isinstance(content, (str, bytes)):
        return None
    return "试制样件及阶段性质量要求" in content or "零部件标识" in content or "QUALITY SYSTEMS" in content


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


def chunk_divide(data_json):
    try:
        data = data_json.get("technical_protocol_data")
        technical_protocol_data = []
        i = 0
        n = len(data)
        idx = 0
        while i < n:
            item = data[i]
            content = item.get("content", "")
            page_idx = int(item.get("page_idx", "0"))

            # 提前拿一下 caption / footnote / 附件信息（后面主编号、附件逻辑都要用）
            caption = str(item.get("caption", "") or '')
            footnote = str(item.get("footnote", "") or '')
            is_atta, num = is_attachment(content, caption, footnote)

            # 1. 特殊标题合并逻辑（如“6 试制样件及阶段性质量要求”等）
            if is_special_title(content) and page_idx > 3:
                page_idx_list = [str(page_idx)]
                title_number = get_title_number(content)

                # 内容和原始 item 分开记录
                merged_contents = [content]
                merged_items = [item]

                i += 1
                while i < n:
                    next_item = data[i]
                    next_content = next_item.get("content", "")
                    next_page_idx = int(next_item.get("page_idx", "0"))
                    next_num_match = is_main_number(next_content)
                    next_number = get_number(next_content) if next_num_match else None

                    # 如果是 title_number.x，如6.1、6.2，合并
                    if next_num_match and next_number and next_number.startswith(f"{title_number}."):
                        merged_contents.append(next_content)
                        merged_items.append(next_item)
                        page_idx_list.append(str(next_page_idx))
                        i += 1
                    # 如果遇到主编号（如7），则停止
                    elif next_num_match and next_number == str(int(title_number) + 1):
                        break
                    else:
                        # 不是编号内容，合并
                        merged_contents.append(next_content)
                        merged_items.append(next_item)
                        page_idx_list.append(str(next_page_idx))
                        i += 1

                # 从 merged_items 中抽取 img/table dmc 列表（按出现顺序）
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

            # 2. 主编号合并逻辑（如 "2", "4.5" 等）
            num_match = is_main_number(content)
            if num_match and page_idx > 0 and not is_atta:
                page_idx_list = [str(page_idx)]
                this_number = get_number(content)

                merged_contents = [content]
                merged_items = [item]

                i += 1
                while i < n:
                    next_item = data[i]
                    next_content = next_item.get("content", "")
                    next_page_idx = int(next_item.get("page_idx", "0"))
                    next_num_match = is_main_number(next_content)
                    next_number = get_number(next_content) if next_num_match else None

                    # 如果遇到下级编号，且属于当前主编号，则停止
                    if next_num_match and next_number and next_number != this_number and next_number.startswith(
                            this_number + "."):
                        break
                    # 如果遇到其他主编号，停止
                    if next_num_match and next_number != this_number:
                        break

                    # 合并内容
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

            # 3. 附件分割处理逻辑
            if is_atta and num > 0 and page_idx > 3:
                page_idx_list = [str(page_idx)]
                content_ = caption + content + footnote

                merged_contents = [content_]
                merged_items = [item]

                i += 1
                while i < n:
                    next_item = data[i]
                    next_content = next_item.get("content", "")
                    next_page_idx = int(next_item.get("page_idx", "0"))
                    next_caption = str(next_item.get("caption", "") or "")
                    next_footnote = str(next_item.get("footnote", "") or "")
                    next_is_atta, next_num = is_attachment(next_content, next_caption, next_footnote)
                    if next_num == num + 1:
                        break
                    next_content_ = next_caption + next_content + next_footnote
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

            # 其他情况，直接略过
            i += 1

    except Exception as e:
        print(e)
        print(traceback.format_exc())
        technical_protocol_data = []

    # ====== parent_title_list 处理：去掉本级标题，并将其放到前面 ======
    technical_protocol_data_new = []
    title_pattern = r'^(\d+(?:\.\d+)*)'

    # 先把所有标题映射出来，方便快速查父标题
    title_to_content = {}
    for item in technical_protocol_data:
        content = item.get("content", "")
        m = re.match(title_pattern, content.strip())
        if m:
            title_to_content[m.group(1)] = content

    for item in technical_protocol_data:
        content = item.get("content", "")
        m = re.match(title_pattern, content.strip())
        parent_title_list = []

        if m:
            current_title = m.group(1)
            parts = current_title.split('.')

            # 从父级开始查（不包含自己）
            for level_idx in range(len(parts) - 1, 0, -1):
                parent_title = ".".join(parts[:level_idx])
                if parent_title in title_to_content:
                    parent_title_list.append(title_to_content[parent_title])
                else:
                    break

        # ==== 按需求：把 parent_title_list 放在最前 ====
        ordered_item = {
            "id": item.get("id"),
            "content": item.get("content"),
            "page_idx": item.get("page_idx"),
            "parent_title_list": parent_title_list,  # 放最前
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
