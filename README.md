# KZ VLLM Test & Eval Framework

<p align="center">
  <strong>多模态大模型推理&评估一体框架</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Version-1.0.0-blue.svg" alt="Version">
  <img src="https://img.shields.io/badge/Python-3.8+-green.svg" alt="Python">
</p>

<p align="center">
  <i>基于凯众项目示例 | 可能有bug 请自行解决</i>
</p>

---

## 📋 Roadmap

| 模块 | 状态 | 描述 |
|:---:|:---:|:---|
| `/model` | 🚧 开发中 | 支持线上API直接调用; 支持远程服务器config配置调用 |
| `/tests` | 📝 计划中 | 单元测试; 集成测试 |
| `/tools` | 📝 计划中 | SDK调用 / Web调用 |
| `/doc` | 📝 计划中 | 文档生成 |
| `/其他` | 📝 计划中 | 整合 MLLM-Optimize 训练框架（其目前只实现基础trl sft训练）|

---

## 📁 项目结构

```
KZ_vllm_test&eval_ready2pro/
├── config/                     # 配置文件目录
│   └── default.yaml            # 默认配置
├── data/                       # 数据目录
│   ├── raw/                    # 原始数据
│   │   └── raw_xlsx/           # 原始xlsx文件
│   └── processed/              # 处理后数据
│       └── raw_xlsx/           # 构建的数据集
│           ├── images/         # 提取的图片
│           └── dataset/        # dataset.jsonl
├── prompts/                    # Prompt模板
│   ├── raw_prompts/            # 原始prompt
│   └── example_prompts/        # 示例prompt
├── src/                        # 源代码
│   ├── dataset/                # 数据处理模块
│   │   ├── xlsx_extractor.py   # XLSX解析器
│   │   ├── dataset_builder.py  # 数据集构建器
│   │   └── prompt_manager.py   # Prompt管理器
│   ├── vllm_inference/         # 推理模块
│   │   ├── engine.py           # 引擎基类
│   │   ├── vllm_engine.py      # vLLM实现
│   │   └── batch_runner.py     # 批量推理
│   ├── evaluator/              # 评估模块
│   │   ├── base.py             # 评估器基类
│   │   ├── json_evaluator.py   # JSON评估器
│   │   └── report_generator.py # 报告生成器
│   └── utils/                  # 工具模块
│       ├── logger.py           # 日志系统
│       ├── config.py           # 配置管理
│       └── checkpoint.py       # 断点续传
├── scripts/                    # 入口脚本
│   ├── build_dataset.py        # 数据集构建 (raw -> processed)
│   └── run_inference.py        # 推理入口 (processed -> outputs)
├── outputs/                    # 输出目录
│   └── {timestamp}_{model}_{prompt}/
│       ├── checkpoints/        # 断点续传文件
│       ├── results/            # 推理结果
│       └── logs/               # 运行日志和配置
├── logs/                       # 全局日志目录
└── tests/                      # 单元测试
```

---

## 🚀 快速开始

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

### 2. 准备数据

将原始xlsx文件（客户图纸-分图JSON.xlsx）放入 `data/raw/raw_xlsx/` 目录。

### 3. 配置

编辑 `config/default.yaml`:

```yaml
# 数据集配置
dataset:
  input_xlsx: data/raw/raw_xlsx/客户图纸-分图JSON.xlsx
  output_dir: data/processed/raw_xlsx/dataset
  prompt_dir: prompts/example_prompts
  sample_rate: 50

# 模型配置
current_model: qwen3-8B-instruct
use_lora: false

# GPU配置
gpu:
  ids: [0]
  tensor_parallel_size: 1
```

### 4. 构建数据集

```bash
python scripts/build_dataset.py
```

此命令会：
- 从 `data/raw/` 读取原始xlsx文件
- 提取图片到 `data/processed/raw_xlsx/images/`
- 生成数据集到 `data/processed/raw_xlsx/dataset/`

### 5. 运行推理

```bash
# 使用默认配置
python scripts/run_inference.py

# 指定模型
python scripts/run_inference.py --model qwen3-8B-instruct

# 禁用LoRA
python scripts/run_inference.py --no-lora

# 禁用断点续传
python scripts/run_inference.py --no-resume

# 指定采样率
python scripts/run_inference.py -s 100
```

---

## 📂 输出目录结构

每次推理会在 `outputs/` 下生成独立目录：

```
outputs/{timestamp}_{model}_{prompt}/
├── checkpoints/                    # 断点续传文件
│   └── checkpoint_*.json
├── results/                        # 推理结果
│   ├── inference_results.xlsx      # 评估报告Excel
│   └── inference_results_*.json    # 推理结果JSON
└── logs/                           # 本次运行日志和配置
    ├── run.log                     # 完整运行日志
    ├── config_snapshot.yaml        # 配置快照
    └── run_summary.json            # 运行摘要
```

### 输出示例

```
outputs/
├── 20260417_143000_qwen3-8B-instruct_example_prompts/
├── 20260417_150000_qwen3.5-27B_example_prompts/
└── 20260417_160000_qwen3-8B-instruct_lora_example_prompts/
```

---

## ✨ 核心功能

### 🔧 模块化架构

| 模块 | 功能 |
|:---|:---|
| **数据处理模块** | 支持WPS和标准Excel格式的图片提取 |
| **推理引擎模块** | 抽象接口设计，支持扩展其他推理引擎 |
| **评估模块** | 字段级精确匹配，多维度评估报告 |

### 🛠️ 工程化能力

- **日志系统**: 彩色控制台输出 + 文件日志 + 运行日志
- **配置管理**: YAML格式，支持配置快照
- **断点续传**: 自动保存进度，支持恢复
- **运行追溯**: 每次推理保存完整配置和日志

### 📈 可扩展性

- **抽象接口**: 易于扩展新的推理引擎和评估器
- **配置驱动**: 无需修改代码即可切换模型和参数

---

## ⚙️ 配置文件说明

### config_snapshot.yaml

每次推理自动保存的配置快照：

```yaml
run_info:
  timestamp: '2026-04-17T14:45:00'
  config_name: default
  model: qwen3-8B-instruct
  use_lora: false
  sample_rate: 50

gpu:
  ids: [0]
  tensor_parallel_size: 1

inference:
  temperature: 0.2
  top_p: 0.9
  max_tokens: 2048
```

### run_summary.json

运行摘要：

```json
{
  "run_time": "2026-04-17T14:50:00",
  "model": "qwen3-8B-instruct",
  "use_lora": false,
  "metrics": {
    "total_items": 100,
    "inference_success_rate": "98.00%",
    "json_parse_success_rate": "95.00%",
    "field_match_rate": "87.50%"
  }
}
```

---

## 📊 支持的图纸类型

| 类型 | 说明 |
|:---|:---|
| 产品-横剖图 | 缓冲块径向横剖面图 |
| 产品-竖剖图 | 缓冲块轴向剖面图 |
| 产品-控制点 | 静态曲线控制点 |
| 产品-工装图 | 减震器工装总成图 |
| 产品-刻字信息 | 产品刻字信息 |

---

## 🔄 工作流程

```
┌─────────────────┐     build_dataset.py      ┌─────────────────┐
│   data/raw/     │  ───────────────────────▶ │ data/processed/ │
│   (原始xlsx)    │                           │ (images+jsonl)  │
└─────────────────┘                           └─────────────────┘
                                                      │
                                                      │ run_inference.py
                                                      ▼
                                              ┌─────────────────┐
                                              │    outputs/     │
                                              │ {时间戳}_{模型}_│
                                              │ {prompt文件夹}/ │
                                              │  ├─checkpoints/ │
                                              │  ├─results/     │
                                              │  └─logs/        │
                                              └─────────────────┘
```

---



<p align="center">
  Made with ❤️ by KZ Team ShiZhan BlackCube
</p>
