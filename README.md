# rag

图纸识别&技术协议识别-代码仓库

## 快速开始

1. 安装doc_recognition conda环境
   ```bash
      conda create -n doc_recognition python==3.10.0
      source activate doc_recognition
   ```

2. 安装项目依赖

   ```bash
      pip install -r requirements.txt
   ```

## 配置

1. 修改config.py相关内容，mac可如下配置, windows请自行配置。app_token和app_secret为indepthAI的授权信息
   ```shell
      # 地址
      export iam_url='https://iam-test.digiwincloud.com.cn'
      # IAM配置    
      export iam_token_analyze='/api/iam/v2/identity/token/analyze'
      export app_token='eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9.eyJpZCI6ImthaS13aXMiLCJzaWQiOjB9.oEndATum-IdLywv_UGbqRziK7PY1TEMI_BY8wDy-CY8'
      export app_secret='QBF4Cj8RaIHUBjUfJraW0V6QPn7HcBqfOvUzLZvulwA='
   ```


