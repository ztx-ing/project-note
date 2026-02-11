#! -*- coding: utf-8 -*-
import os

from dotenv import load_dotenv, find_dotenv

load_dotenv(find_dotenv(), verbose=True)
# iam地址
iam_url = os.getenv('iam_url')
iam_token_analyze = '/api/iam/v2/identity/token/analyze'
app_token = os.getenv('app_token')
iam_app_token = os.getenv('iam_app_token', app_token)  # 如果没有设置iam_app_token，则使用app_token
app_secret = os.getenv('app_secret')
api_key = os.getenv('api_key')
mineru_key = os.getenv('mineru_key')
kai_api_key = "f1eOEqEZjlXlKetI63CHPqaAAWMqjkRX51wGqyogmIPTtkyPcpixds8U0kTpyIcUUklLsVNrcQS0X0rARFhW0Z9vm570HY1G8iQCHElhUcxE0MMDhPn4B4Mwshj9X7F5SCbD4WiwgeuG9LzUEdpVcz4CBpMAkdkEzqxAl8bqVkCwu0ZhAnxe69inoW5z+soHYch5IFUQ+W7UgRL/1Zkm4Q=="



# DMC配置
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
yolo_url=os.getenv('yolo_url')

# 凯众接口开发环境变量
kz_file_limit_size = int(os.getenv('kz_file_limit_size', 10 * 1024 * 1024))  # 默认10MB
kz_heartbeat_interval = int(os.getenv('kz_heartbeat_interval', 10))  # 默认10秒

# AI Service Configuration
AI_REQUEST_TIMEOUT = int(os.getenv('AI_REQUEST_TIMEOUT', 30))  # Default 30 seconds
AI_MAX_RETRIES = int(os.getenv('AI_MAX_RETRIES', 3))  # Default 3 retries
AI_SERVICE_BASE_URL = os.getenv('AI_SERVICE_BASE_URL')  # AI service base URL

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
# kz_vl_model = os.getenv("kz_vl_model", "http://172.16.30.190:8000/v1")
kz_tech_model = os.getenv("kz_tech_model", "http://172.16.30.191:8001/v1")
kz_parse_url = os.getenv("kz_parse_url", "http://47.102.215.110:8000/file_parse")
kz_img_temp_path = os.getenv("kz_img_temp_path", '/kai_wis_ai_backend/app/api/tools/kz_tech_pdfparse/input/img_temp')

redis_host = os.getenv('redis_host')
redis_port = int(os.getenv('redis_port', 6379))

redis_max_connections = int(os.getenv('redis_max_connections',10))
redis_db = int(os.getenv('redis_db',0))
redis_socket_connect_timeout = int(os.getenv('redis_socket_connect_timeout',30))
redis_key_ex_time = int(os.getenv('redis_key_ex_time',30))
redis_password = os.getenv('redis_password')


es_user = os.getenv('es_user')
es_ip = os.getenv('es_ip')
es_password = os.getenv('es_password')
es_port = int(os.getenv('es_port', 9200))  # Default to 9200 if 'es_port' is not set


es_index_name = 'kmo_kai_content_index'
es_service_index_name = 'kmo_kai_service_index'
es_setting = {
    'ip': es_ip,
    'port': es_port,
    'timeout': 3600,
    'index_name': es_index_name,
    'service_index_name': es_service_index_name,
    'user': es_user,
    'password': es_password
}
es_config = "http://{0}:{1}@{2}:{3}".format(es_setting['user'], es_setting['password'],
                                         es_setting['ip'], es_setting['port'])


milvus_host = os.getenv('milvus_host')
milvus_alias = os.getenv('milvus_alias')
milvus_port = os.getenv('milvus_port')
milvus_collection_name = 'kai_wis_collection_new'

mysql_host = os.getenv('mysql_host')
mysql_port = int(os.getenv('mysql_port',3306))
mysql_user = os.getenv('mysql_user')
mysql_password = os.getenv('mysql_password')
mysql_database = os.getenv('mysql_database')


bce_emb_ip = os.getenv('bce_emb_ip')
bce_rerank_ip = os.getenv('bce_rerank_ip')


cloud_model_ip = os.getenv('cloud_model_ip')
ds_model_ip = os.getenv("ds_model_ip")
kai_url = os.getenv("kai_url")
kmo_url = os.getenv("kmo_url")
create_skill_url = "/restful/standard/wis/skill/create"
call_plugin_url = "/restful/standard/wis/plugin/tool/robot/call"
kmo_get_knowledge_base_tree = '/restful/standard/kmo/knowledge/base/tree/info/get'
wis_get_model_params = '/restful/standard/wis/system/dictionary/llm/getDetail/'

area = os.getenv('area')

# 配置RabbitMQ连接参数
rabbitmq_host = os.getenv('rabbitmq_host')
rabbitmq_user = os.getenv('rabbitmq_user')
rabbitmq_password = os.getenv('rabbitmq_password')
rabbitmq_virtual_host = os.getenv('rabbitmq_virtual_host')
rabbitmq_exchange = 'rabbitmq_exchange_kai'
rabbitmq_port = int(os.getenv('rabbitmq_port', 5672))

rabbitmq_kai_upload_excel_queue = 'rabbitmq_kai_upload_excel_queue'
rabbitmq_kai_upload_excel_routing_key = 'rabbitmq_kai_upload_excel_routing_key'

rabbitmq_kai_upload_document_queue = 'rabbitmq_kai_upload_document_queue'
rabbitmq_kai_upload_document_routing_key = 'rabbitmq_kai_upload_document_routing_key'


cloud_intervl_1_5_model_ip = os.getenv('cloud_intervl_1_5_model_ip')
# kz_vl_model_ip = os.getenv("kz_vl_model", "http://123.58.249.102:58003/v1")
kz_vl_model_ip = os.getenv("kz_vl_model", "http://222.190.136.170:18004/digispace2/v1")
# 凯众接口开发环境变量
kz_folder_name = os.getenv('kz_folder_name', "/kai_wis_ai_backend/app/api/tools/kz_tech_pdfparse/input")
kz_batch_switch = os.getenv("kz_batch_switch", False)
kz_batch_stream_size = os.getenv("kz_batch_stream_size", 10)
kz_output_dir = os.getenv("kz_output_dir", "/home/develop/DocumentParse/MinerU/output")
kz_vl_model = os.getenv("kz_vl_model", "http://47.102.215.110:28000/v1")
kz_tech_model = os.getenv("kz_tech_model", "http://172.16.30.191:8001/v1")
kz_parse_url = os.getenv("kz_parse_url", "http://222.190.136.170:18006/file_parse")
kz_img_temp_path = os.getenv("kz_img_temp_path", '/kai_wis_ai_backend/app/api/tools/kz_tech_pdfparse/input/img_temp')
# kz_ocr_url = os.getenv("ocr_service_url","http://172.16.30.194:5001")
