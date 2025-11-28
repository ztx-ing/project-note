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

            # 1. 特殊标题合并逻辑
            if is_special_title(content) and page_idx > 3:
                page_idx_list = [str(page_idx)]
                title_number = get_title_number(content)
                merged = [content]
                i += 1
                while i < n:
                    next_content = data[i].get("content", "")
                    next_page_idx = int(data[i].get("page_idx", "0"))
                    next_num_match = is_main_number(next_content)
                    next_number = get_number(next_content) if next_num_match else None

                    # 如果是 title_number.x，如6.1、6.2，合并
                    if next_num_match and next_number and next_number.startswith(f"{title_number}."):
                        merged.append(next_content)
                        page_idx_list.append(str(next_page_idx))
                        i += 1
                        # 如果遇到主编号（如7），则停止
                    elif next_num_match and next_number == str(int(title_number) + 1):
                        break
                    else:
                        # 不是编号内容，合并
                        merged.append(next_content)
                        page_idx_list.append(str(next_page_idx))
                        i += 1
                technical_protocol_data.append({
                    "id": str(idx),
                    "content": "\n".join(merged),
                    "page_idx": list(dict.fromkeys(page_idx_list))
                })
                idx += 1
                continue

            # 2. 主编号合并逻辑（如"2","4.5"等）
            num_match = is_main_number(content)
            caption = data[i].get("caption", "")
            footnote = data[i].get("footnote", "")
            caption = str(caption or '')
            footnote = str(footnote or '')
            is_atta, num = is_attachment(content, caption,footnote)
            if num_match and page_idx > 0 and not is_atta:
                page_idx_list = [str(page_idx)]
                this_number = get_number(content)
                merged = [content]
                i += 1
                while i < n:
                    next_content = data[i].get("content", "")
                    next_page_idx = int(data[i].get("page_idx", "0"))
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
                    merged.append(next_content)
                    page_idx_list.append(str(next_page_idx))

                    i += 1
                technical_protocol_data.append({
                    "id": str(idx),
                    "content": "\n".join([item for item in merged if item is not None]),
                    "page_idx": list(dict.fromkeys(page_idx_list))
                })
                idx += 1
                continue

            # 3.附件分割处理逻辑

            if is_atta and num > 0 and page_idx > 3:
                page_idx_list = [str(page_idx)]
                content_ = caption+content+footnote
                merged = [content_]
                i += 1
                while i < n:
                    next_content = data[i].get("content", "")
                    next_page_idx = int(data[i].get("page_idx", "0"))
                    next_caption = str(data[i].get("caption", "") or "")
                    next_footnote = str(data[i].get("footnote", "") or "")
                    next_is_atta, next_num = is_attachment(next_content, next_caption, next_footnote)
                    if next_num == num+1:
                        break
                    next_content_ = next_caption + next_content + next_footnote
                    merged.append(next_content_)
                    page_idx_list.append(str(next_page_idx))
                    i += 1
                technical_protocol_data.append({
                    "id": str(idx),
                    "content": "\n".join([item for item in merged if item is not None]),
                    "page_idx": list(dict.fromkeys(page_idx_list))
                })
                idx += 1
                continue
            # 其他情况，直接略过
            i += 1

    except Exception as e:
        print(e)
        print(traceback.format_exc())
        technical_protocol_data = []

    technical_protocol_data_new = []
    for item in technical_protocol_data:
        content = item.get("content", "")
        # 使用正则提取content中的标题格式 x.x.x.x
        title_pattern = r'^(\d+(?:\.\d+)*)'
        title_match = re.search(title_pattern, content)
        parent_title_list = []
        if title_match:
            current_title = title_match.group(1)
            parent_title_list.append(content)
            # 从后往前截取到第一个点，逐级向上查找
            title_parts = current_title.split('.')
            # 从倒数第二级开始向上查找（因为当前级别已经有了）
            for level_idx in range(len(title_parts) - 1, 0, -1):
                parent_title = '.'.join(title_parts[:level_idx])
                found_parent = False
                # 在data中查找包含parent_title且level不为空的内容
                for search_item in technical_protocol_data:
                    search_content = search_item.get("content", "")
                    search_title_match = re.search(title_pattern, search_content.strip())
                    if search_title_match:
                        search_title = search_title_match.group(1)
                        # 确保是精确匹配的父级标题，而不是同级或子级标题
                        if search_title == parent_title:
                            parent_title_list.append(search_content)  # 插入父标题
                            found_parent = True
                            break
                # 如果没有找到当前层级的父标题，停止继续向上查找
                if not found_parent:
                    break
        item['parent_title_list'] = parent_title_list
        technical_protocol_data_new.append(item)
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
