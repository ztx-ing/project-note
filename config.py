#! -*- coding: utf-8 -*-
import os

from dotenv import load_dotenv, find_dotenv

load_dotenv(find_dotenv(), verbose=True)
# iam地址
iam_url = os.getenv('iam_url')
iam_token_analyze = '/api/iam/v2/identity/token/analyze'
app_token = os.getenv('app_token')
app_secret = os.getenv('app_secret')
api_key = os.getenv('api_key')

# dmc地址
dmc_url = os.getenv('dmc_url')
dmc_username = os.getenv('dmc_username')
dmc_pwdhash = os.getenv('dmc_pwdhash')
dmc_bucket_cloud = 'KSC'
dmc_login = '/api/dmc/v1/auth/login'
dmc_upload = "/api/dmc/v2/file/{bucket}/upload"
dmc_download = "/api/dmc/v2/file/{bucket}/preview/{fileId}"
dmc_info = "/api/dmc/v2/fileinfo/{bucket}/{fileId}"
dmc_id = os.getenv('dmc_id')
dmc_bucket = os.getenv('dmc_bucket')


# 凯众接口开发环境变量
kz_folder_name = os.getenv('kz_folder_name', "/kai_wis_ai_backend/app/api/tools/kz_tech_pdfparse/input")
kz_batch_switch = os.getenv("kz_batch_switch", False)
kz_file_limit_size = os.getenv("kz_file_limit_size", 50 * 1024 * 1024)
kz_heartbeat_interval = os.getenv("kz_heartbeat_interval", 10)
kz_batch_stream_size = os.getenv("kz_batch_stream_size", 10)
kz_output_dir = os.getenv("kz_output_dir", "/home/develop/DocumentParse/MinerU/output")
kz_vl_model = os.getenv("kz_vl_model", "http://172.16.30.190:8000/v1")
kz_tech_model = os.getenv("kz_tech_model", "http://172.16.30.191:8001/v1")
kz_parse_url = os.getenv("kz_parse_url", "http://222.190.136.170:18006/file_parse")
kz_img_temp_path = os.getenv("kz_img_temp_path", '/kai_wis_ai_backend/app/api/tools/kz_tech_pdfparse/input/img_temp')




# # iam地址
# iam_url = 'https://iam-test.digiwincloud.com.cn'
# iam_token_analyze = '/api/iam/v2/identity/token/analyze'
# app_token = 'eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9.eyJpZCI6IktNTyIsImluc2lkZSI6ZmFsc2UsInNpZCI6NDE0OTY0Mjg1NzUxODcyfQ.I5o36L7rqOMRQuT8gFHs-uq4vqVwJER1FSQyymGNVSU'
# app_secret = '/D2JlU0eCgcjKNWPuU2E8RrSyLI4fNeynfHvbwzb9nU='
# api_key = 'l7abpEISujPOAbWS44afhC/7cvakW76z7SLbhcRiOzxgYvoUy+HQi1WGlTnlyQ2b/l4jFZ90NzMPqqFxTyVY5LtBG0shPDq/r1HDT2tterGiKO+LL0jNgwT+deFo1rLimIim3ZIJIteIwLPNsxHNycjU6NkU2FEXv3+LKqv0t8abymQvPsz1y75GmBfW/NRj3hMhkg+RfXZ1YUDHCoi4C9peY4OcLOut17g5IlUP+PNTPO+eDipw1wQZD4X9xe3On5FMCBuv2FjTVjNIJVyEkHl97H9Ilf/BNoeiEZyeFhM='
#
