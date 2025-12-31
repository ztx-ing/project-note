import json
import uuid
import base64
from datetime import datetime
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.backends import default_backend

class AuthorizationUtils:
    def __init__(self):
        self.secret_key = "kai-model-secret".encode("utf-8")
        self.iv = "kai-model-api-iv".encode("utf-8")
        self.backend = default_backend()

    def encrypt(self, data):
        """AES-CBC 加密"""
        raw_bytes = json.dumps(data, separators=(',', ':')).encode("utf-8")
        # PKCS7 填充
        padder = padding.PKCS7(128).padder()
        padded_data = padder.update(raw_bytes) + padder.finalize()

        cipher = Cipher(algorithms.AES(self.secret_key),
                        modes.CBC(self.iv),
                        backend=self.backend)
        encryptor = cipher.encryptor()
        encrypted_bytes = encryptor.update(padded_data) + encryptor.finalize()
        return base64.b64encode(encrypted_bytes).decode("utf-8")

    def create_authorization(self, app_id, params = None):
        """生成加密授权令牌"""
        if not app_id:
            raise ValueError("app_id is required")
        
        data = {
            "appId": app_id,
            "params": params,
            "since": str(uuid.uuid4()),
            "datetime": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }
        return self.encrypt(data)

 

auth_tool = AuthorizationUtils()

token = auth_tool.create_authorization(app_id="kcf")
print("生成的token:", token)




