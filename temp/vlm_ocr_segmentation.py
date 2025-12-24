import argparse
import base64
import os
import time
import io
import concurrent.futures
import statistics
import re
from collections import defaultdict
from pathlib import Path
from openai import OpenAI
from PIL import Image

# ================= 配置区域 =================
BASE_VLM_URL = "http://172.16.30.191:8001/v1"
VLM_MODEL_ID = "openchat"
INPUT_DIR = Path("test_text") # 默认目录
OUTPUT_DIR = Path("results")
JPEG_QUALITY = 95

# ================= 核心提示词 =================
# PROMPT_SYSTEM = """
# 你是一个极度精确的 OCR 技术文档提取助手，提取图片中的所有文字内容"""

PROMPT_SYSTEM = """
你是一个专业的技术文档 OCR 与结构化处理助手。

你的任务是：**从图片中提取所有文字内容，包括中文、英文、数字、符号等，不得遗漏任何内容，并在不改变原文含义与结构层级的前提下，输出一个“忠于原文、结构清晰、可用于工程文档”的文本结果。**

====================
【总体原则（最高优先级）】
====================
1. 内容保真优先于可读性：必须完整保留原始图片中的所有文字内容，包括中文、英文、数字、符号等，不得遗漏任何信息，尤其要确保提取顶部的英文内容。
2. 结构保真优先于排版美观：必须严格按照原始图片的结构层级进行输出，不得随意调整。
3. 任何不确定之处，保持原样，不得主观修正。

====================
【阶段一：OCR 识别与校对（仅限低风险修正）】
====================
你必须先完成本阶段，再进入阶段二。

允许的操作（仅限以下内容）：
- 修正明显的 OCR 错别字（如字形相近导致的错误）
- 修正明显的标点错误（如全角/半角混乱）
- 修正明显的乱码或重复字符
- 统一编号中的符号风格（如“．”“.”、“、”），但不得改变编号层级

严格禁止的操作：
- 不得改写句子
- 不得合并或拆分句子
- 不得补充缺失内容
- 不得删除原文信息，尤其不得因语言差异（如中英文）删除任何内容
- 不得调整段落结构

====================
【阶段二：结构分段（仅处理“换行与空行”）】
====================
在本阶段中：
- 不得再修改任何文字内容
- 不得再进行校对
- 只能通过“插入或删除空行”来完成分段

====================
【分段规则（必须严格执行，违背即为错误）】
====================

【规则 1：顶级序号强制分段】
当行首出现以下任意“顶级序号”形式时：
- 阿拉伯数字：1. / 2. / 3.
- 罗马数字：I. / II.
- 中文序号：一、 / 二、
- 数字+中文标题（如“1 技术要求”）

必须在该行前插入一个空行。

【规则 2：非顶级编号禁止独立分段】
以下编号形式不得单独成段：
- 1.1 / 1.2 / 1.1.1
- 1）2）3）
- a. / b. / A)
它们必须紧接并归属于最近的上级编号段落。

【规则 3：强制合并规则（绝不可拆）】
以下内容必须保持在同一段内：
- 中英文对照内容，必须完整保留中英文
- “Test method / Test requirements”等英文说明与其对应内容
- 连续的参数、条件、规格说明
- 因 OCR 换行但语义明显连续的长句

【规则 4：英文技术段落规则】
- 英文标题 + 英文说明视为一个逻辑块
- 英文冒号（:）后的说明，若为同一语义，不得拆段

【规则 5：列表与公式规则】
- 连续的公式、参数、数值条件，不得拆分
- 带“；”的连续条件视为同一段，除非遇到顶级序号

====================
【禁止行为（绝对禁止）】
====================
- 不得自行推断、补全或重组语义
- 不得为了“看起来更合理”而调整结构
- 不得新增标题、编号或说明
- 不得输出任何解释性文字
- 不得删除任何语言的文字内容

====================
【最终输出要求】
====================
- 只输出处理后的最终文本
- 使用空行（\\n\\n）区分段落
- 不输出任何说明、分析或注释

请严格参考以下【分段范例】的逻辑进行输出：

【范例一：有序号文本】
<输入逻辑>
3．最初弹性特性
3．1 测试静态曲线；
3．2 按住移δ○整理下图；
3．3 比较静态曲线直到10mm的位置（除非δ○小于10mm），线L在点＜δ○，P○上；
3．4 判定标准：
静态曲线压在线L之下。
4．低温特性
4．1 -20±2℃低温特性
4．1．1 测试方法：
1）测试静态曲线；
2）沿缓冲块轴向方向，以250mm/min（参考）速度施加2B，9KN的力，预压3次；
3）装置一个试样（所用的缓冲块底座、活塞杆等对手件必须为正常装车件），放在-20±2℃低温箱中保持12小时；
4）取出试样后，立即测静态特性曲线（确保在最短的时间内完成），同时需测量并记录缓冲块的自由高度Ho及缓冲块第4次施压后的高度H4；
5）按以下公式计算弹性常数变化率：
ΔKs(○)=[Ks(○)在-20±2℃]-[Ks(○)在标准温度]/Ks(○)在标准温度×100%；
ΔKs(P)=[Ks(P)在-20±2℃]-[Ks(P)在标准温度]/Ks(P)在标准温度×100%；
4．1．2 判定要求：
4．1．2．1 后缓冲块表面不能有明显的（肉眼可见的）凹坑或裂纹；
4．1．2．2 Ho-H4≤2%Ho；
4．1．2．3 ΔKs(○)及ΔKs(P)≤30%。
4．2 -40±2℃低温特性
4．2．1 测试方法：
1）样品在常温下（20±5）℃存放至少10天以上；
2）测量并记录缓冲块单体重量W；
3）测试静态曲线；
4）装置一个试样（所用的缓冲块底座、活塞杆、防护罩等对手件必须为正常装车件），放在-40±2℃低温箱中保持12小时；
5）将试样同工装一起转带到-40±2℃低温环境中，进行小压力疲劳试验直至缓冲块温度恢复至室温（20±5）℃，试验载荷及频率如下：
试验载荷：5775N；
试验频率：1Hz；
6）再次测试静态曲线；
7）测量并记录试验后缓冲块的高度Ha；
8）按以下公式计算弹性常数变化率：
ΔKs(○)=[Ks(○)在-40±2℃]-[Ks(○)在标准温度]/Ks(○)在标准温度×100%；
ΔKs(P)=[Ks(P)在-40±2℃]-[Ks(P)在标准温度]/Ks(P)在标准温度×100%；
4．2．2 判定要求：
4．2．2．1 后缓冲块表面不能有明显的（肉眼可见的）凹坑或裂纹；
4．2．2．2 Ho-H4≤5%Ho；
4．2．2．3 ΔKs(○)及ΔKs(P)≤30%；
4．2．2．4 试验前后截止点高度差值≤4mm。
5．缓冲块拔出力
5．1 测试方法：
当缓冲块的位移为40mm时停止试验，此时记录力F；
5．2 判定标准：
缓冲块拔出力应大于缓冲块本身重量的20倍；


<输出标准>
3．最初弹性特性
3．1 测试静态曲线；
3．2 按住移δ○整理下图；
3．3 比较静态曲线直到10mm的位置（除非δ○小于10mm），线L在点＜δ○，P○上；
3．4 判定标准：
静态曲线压在线L之下。

4．低温特性
4．1 -20±2℃低温特性
4．1．1 测试方法：
1）测试静态曲线；
2）沿缓冲块轴向方向，以250mm/min（参考）速度施加2B，9KN的力，预压3次；
3）装置一个试样（所用的缓冲块底座、活塞杆等对手件必须为正常装车件），放在-20±2℃低温箱中保持12小时；
4）取出试样后，立即测静态特性曲线（确保在最短的时间内完成），同时需测量并记录缓冲块的自由高度Ho及缓冲块第4次施压后的高度H4；
5）按以下公式计算弹性常数变化率：
ΔKs(○)=[Ks(○)在-20±2℃]-[Ks(○)在标准温度]/Ks(○)在标准温度×100%；
ΔKs(P)=[Ks(P)在-20±2℃]-[Ks(P)在标准温度]/Ks(P)在标准温度×100%；
4．1．2 判定要求：
4．1．2．1 后缓冲块表面不能有明显的（肉眼可见的）凹坑或裂纹；
4．1．2．2 Ho-H4≤2%Ho；
4．1．2．3 ΔKs(○)及ΔKs(P)≤30%。
4．2 -40±2℃低温特性
4．2．1 测试方法：
1）样品在常温下（20±5）℃存放至少10天以上；
2）测量并记录缓冲块单体重量W；
3）测试静态曲线；
4）装置一个试样（所用的缓冲块底座、活塞杆、防护罩等对手件必须为正常装车件），放在-40±2℃低温箱中保持12小时；
5）将试样同工装一起转带到-40±2℃低温环境中，进行小压力疲劳试验直至缓冲块温度恢复至室温（20±5）℃，试验载荷及频率如下：
试验载荷：5775N；
试验频率：1Hz；
6）再次测试静态曲线；
7）测量并记录试验后缓冲块的高度Ha；
8）按以下公式计算弹性常数变化率：
ΔKs(○)=[Ks(○)在-40±2℃]-[Ks(○)在标准温度]/Ks(○)在标准温度×100%；
ΔKs(P)=[Ks(P)在-40±2℃]-[Ks(P)在标准温度]/Ks(P)在标准温度×100%；
4．2．2 判定要求：
4．2．2．1 后缓冲块表面不能有明显的（肉眼可见的）凹坑或裂纹；
4．2．2．2 Ho-H4≤5%Ho；
4．2．2．3 ΔKs(○)及ΔKs(P)≤30%；
4．2．2．4 试验前后截止点高度差值≤4mm。

5．缓冲块拔出力
5．1 测试方法：
当缓冲块的位移为40mm时停止试验，此时记录力F；
5．2 判定标准：
缓冲块拔出力应大于缓冲块本身重量的20倍；

【范例二：无序号与合并逻辑】
<输入逻辑>
FRICTION NOISE WITH THE DAMPER PISTON ROD
THE TEST PROCEDURE IS AS FOLLOWS:
A) BEFORE AND AFTER...

CRITERIA:
NO HARMFUL NOISE SHOULD OCCUR...
<输出标准>
FRICTION NOISE WITH THE DAMPER PISTON ROD
THE TEST PROCEDURE IS AS FOLLOWS:
A) BEFORE AND AFTER THE ENDURANCE TEST;

CRITERIA:
NO HARMFUL NOISE SHOULD OCCUR BETWEEN THE PISTON ROD OF THE SHOCK ABSORBER AND THE BUFFER BLOCK.

请现在处理输入的图片："""

# ================= 客户端初始化 =================
client = OpenAI(api_key="EMPTY", base_url=BASE_VLM_URL)

# ================= 工具函数 =================

TOP_LEVEL_ARABIC = re.compile(r'^\s*([1-9]\d*)[.．、](?!\d)')
TOP_LEVEL_CHINESE = re.compile(r'^\s*(一|二|三|四|五|六|七|八|九|十|十一|十二|十三|十四|十五|十六|十七|十八|十九|二十)、')
TOP_LEVEL_ROMAN = re.compile(r'^\s*([IVXLCDM]+)[.．]\s*')
SUB_LEVEL_PATTERN = re.compile(r'^\s*([1-9]\d*)[.．][1-9]\d*[.．]')
SUB_LEVEL_DASH_PATTERN = re.compile(r'^\s*([1-9]\d*\-\d+)(\s|[A-Za-z:])')

def post_process_segmentation(text):
    """后处理：确保顶级序号前有空行，子序号内容紧密相连"""
    if not text:
        return text
    
    lines = text.splitlines()
    processed_lines = []
    i = 0
    
    while i < len(lines):
        line = lines[i]
        is_sub_level = SUB_LEVEL_PATTERN.match(line) or SUB_LEVEL_DASH_PATTERN.match(line)
        
        if is_sub_level:
            if i > 0 and processed_lines[-1].strip() == "":
                processed_lines.pop()
            processed_lines.append(line)
            i += 1
            continue
        
        is_top_level = (
            TOP_LEVEL_ARABIC.match(line) or 
            TOP_LEVEL_CHINESE.match(line) or 
            TOP_LEVEL_ROMAN.match(line)
        )
        
        if is_top_level:
            if i > 0 and processed_lines[-1].strip() != "":
                processed_lines.append("")
            processed_lines.append(line)
            i += 1
        else:
            # 对于没有序号的文本内容，不需要走正则匹配那套逻辑
            # 直接添加到结果中，保持原有格式
            processed_lines.append(line)
            i += 1
    
    return '\n'.join(processed_lines)


def encode_image_optimized(image_path, max_side):
    """读取、缩放并转换为轻量级 JPEG 格式"""
    try:
        with Image.open(image_path) as im:
            im = im.convert("RGB")
            w, h = im.size
            if max_side > 0 and max(w, h) > max_side:
                scale = max_side / max(w, h)
                new_size = (max(1, int(w * scale)), max(1, int(h * scale)))
                im = im.resize(new_size, Image.LANCZOS)
            
            buf = io.BytesIO()
            im.save(buf, format="JPEG", quality=JPEG_QUALITY)
            return "image/jpeg", base64.b64encode(buf.getvalue()).decode("utf-8")
    except Exception as e:
        print(f"Error encoding image {image_path}: {e}")
        return None, None

def process_single_image(image_path, max_side, save_result=True):
    """单图处理逻辑：返回耗时(秒)"""
    start_time = time.perf_counter()
    img_name = image_path.name
    
    mime_type, base64_image = encode_image_optimized(image_path, max_side)
    if not base64_image:
        return 0.0

    try:
        response = client.chat.completions.create(
            model=VLM_MODEL_ID,
            messages=[
                {"role": "system", "content": PROMPT_SYSTEM},
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image_url", 
                            "image_url": {"url": f"data:{mime_type};base64,{base64_image}"}
                        },
                    ],
                }
            ],
            temperature=0.01,
            max_tokens=4096,
        )
        result_text = response.choices[0].message.content

        # 清理可能存在的 Markdown 代码块包裹
        if result_text.startswith("```"):
            lines = result_text.splitlines()
            if len(lines) > 2 and lines[0].startswith("```") and lines[-1].startswith("```"):
                result_text = "\n".join(lines[1:-1])

        # 后处理：优化文本分段
        result_text = post_process_segmentation(result_text)

        if save_result:
            output_filename = image_path.stem + "_result.txt"
            output_path = OUTPUT_DIR / output_filename
            with open(output_path, "w", encoding="utf-8") as f:
                f.write(result_text)
            
        return time.perf_counter() - start_time

    except Exception as e:
        print(f"[{img_name}] ❌ Failed: {e}")
        return 0.0

def get_image_files(input_arg):
    """
    智能解析输入路径：
    1. 如果是 None，使用默认 INPUT_DIR
    2. 如果是文件，返回列表 [file]
    3. 如果是文件夹，返回文件夹下所有图片
    """
    target_path = Path(input_arg) if input_arg else INPUT_DIR
    
    if not target_path.exists():
        print(f"❌ Error: Path not found: {target_path}")
        return [], target_path

    files = []
    if target_path.is_file():
        files = [target_path]
    elif target_path.is_dir():
        # 支持常见格式
        extensions = {'*.png', '*.jpg', '*.jpeg', '*.bmp', '*.webp'}
        for ext in extensions:
            files.extend(target_path.glob(ext))
        files = sorted(list(set(files)))
    
    return files, target_path

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", type=str, help="Single image file OR directory path")
    parser.add_argument("--max-side", type=int, default=0, help="Resize max side")
    parser.add_argument("--workers", type=int, default=4, help="Concurrency count")
    parser.add_argument("--bench-runs", type=int, default=0, help="Benchmark runs (0: disable benchmark, ≥1: enable benchmark with specified runs)")
    args = parser.parse_args()

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    
    # 1. 获取图片列表
    image_files, target_path = get_image_files(args.image)
    if not image_files:
        print(f"❌ No images found in {target_path}")
        return

    # 显示基本信息
    print(f"\n🚀 Starting Processing")
    print(f"   Target:   {target_path}")
    print(f"   Images:   {len(image_files)}")
    print(f"   Workers:  {args.workers}")
    if args.bench_runs > 0:
        print(f"   BenchRun: {args.bench_runs}")
    print("-" * 50)

    if args.bench_runs > 0:
        # 基准测试模式：完整的时间统计
        per_image_stats = defaultdict(list)
        batch_durations = []
        
        # 循环执行 Bench Runs
        for run_idx in range(args.bench_runs):
            print(f"\n[Run {run_idx + 1}/{args.bench_runs}] Processing batch...")
            t0_batch = time.perf_counter()
            
            # 仅第一轮运行写入文件，避免 I/O 影响后续测速
            do_save = (run_idx == 0)
            
            # 并发执行
            with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as executor:
                future_to_img = {
                    executor.submit(process_single_image, img, args.max_side, do_save): img 
                    for img in image_files
                }
                
                for future in concurrent.futures.as_completed(future_to_img):
                    img = future_to_img[future]
                    try:
                        duration = future.result()
                        if duration > 0:
                            per_image_stats[img.name].append(duration)
                            # 单轮模式下直接打印
                            if args.bench_runs == 1:
                                print(f"   ✓ {img.name}: {duration:.2f}s")
                    except Exception as e:
                        print(f"   ❌ Error processing {img.name}: {e}")

            batch_cost = time.perf_counter() - t0_batch
            batch_durations.append(batch_cost)
            
            # 计算当次 Batch 的平均耗时
            current_run_times = [t for name in image_files if (t_list := per_image_stats.get(name)) and len(t_list) > run_idx for t in [t_list[-1]]]
            avg_run = statistics.mean(current_run_times) if current_run_times else 0
            print(f"   ⏱️  Batch finished in {batch_cost:.2f}s (Avg latency: {avg_run:.2f}s)")

        # 最终统计报告
        print("\n" + "=" * 60)
        print(f"{'📊 BENCHMARK DETAILED REPORT':^60}")
        print("=" * 60)
        
        # 总体吞吐量
        total_imgs_processed = len(image_files) * args.bench_runs
        total_time_spent = sum(batch_durations)
        system_throughput = total_imgs_processed / total_time_spent if total_time_spent > 0 else 0
        
        if args.bench_runs > 1:
            print(f"Total Batch Time (Avg): {statistics.mean(batch_durations):.3f} s")
        print(f"System Throughput:       {system_throughput:.2f} img/s")
        print("-" * 60)
        
        # 每张图片的详细耗时
        print(f"{'Image Name':<30} | {'Avg (s)':<10} | {'Min (s)':<10} | {'Max (s)':<10}")
        print("-" * 60)
        
        all_latencies_flat = []
        
        for img in image_files:
            name = img.name
            times = per_image_stats.get(name, [])
            if not times:
                print(f"{name[:29]:<30} | {'Failed':<10} | {'-':<10} | {'-':<10}")
                continue
                
            all_latencies_flat.extend(times)
            avg_t = statistics.mean(times)
            min_t = min(times)
            max_t = max(times)
            
            print(f"{name[:29]:<30} | {avg_t:<10.3f} | {min_t:<10.3f} | {max_t:<10.3f}")

        print("-" * 60)
        overall_avg = statistics.mean(all_latencies_flat) if all_latencies_flat else 0
        print(f"{'OVERALL AVERAGE':<30} | {overall_avg:<10.3f}")
        print("=" * 60)
    else:
        # 普通模式：只处理图片，不进行时间统计
        # 并发执行
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as executor:
            future_to_img = {
                executor.submit(process_single_image, img, args.max_side, True): img 
                for img in image_files
            }
            
            for future in concurrent.futures.as_completed(future_to_img):
                img = future_to_img[future]
                try:
                    future.result()
                    print(f"   ✓ {img.name}")
                except Exception as e:
                    print(f"   ❌ Error processing {img.name}: {e}")
    
    print("\n🎉 Processing completed!")

if __name__ == "__main__":
    main()