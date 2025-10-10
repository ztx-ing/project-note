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







# # iam地址
# iam_url = 'https://iam-test.digiwincloud.com.cn'
# iam_token_analyze = '/api/iam/v2/identity/token/analyze'
# app_token = 'eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9.eyJpZCI6IktNTyIsImluc2lkZSI6ZmFsc2UsInNpZCI6NDE0OTY0Mjg1NzUxODcyfQ.I5o36L7rqOMRQuT8gFHs-uq4vqVwJER1FSQyymGNVSU'
# app_secret = '/D2JlU0eCgcjKNWPuU2E8RrSyLI4fNeynfHvbwzb9nU='
# api_key = 'l7abpEISujPOAbWS44afhC/7cvakW76z7SLbhcRiOzxgYvoUy+HQi1WGlTnlyQ2b/l4jFZ90NzMPqqFxTyVY5LtBG0shPDq/r1HDT2tterGiKO+LL0jNgwT+deFo1rLimIim3ZIJIteIwLPNsxHNycjU6NkU2FEXv3+LKqv0t8abymQvPsz1y75GmBfW/NRj3hMhkg+RfXZ1YUDHCoi4C9peY4OcLOut17g5IlUP+PNTPO+eDipw1wQZD4X9xe3On5FMCBuv2FjTVjNIJVyEkHl97H9Ilf/BNoeiEZyeFhM='
#
