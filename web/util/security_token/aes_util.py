from base64 import b64encode
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad


def encrypt(content):
    key = b'VDiGiWindIgIwInV'
    iv = b'1234567823456789'
    cipher = AES.new(key, AES.MODE_CBC, iv)
    padded_data = pad(content.encode('utf-8'), AES.block_size)
    ciphertext = cipher.encrypt(padded_data)
    return b64encode(ciphertext).decode('utf-8')
