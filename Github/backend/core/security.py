import base64
import hashlib
import secrets
from core.config import settings


class EncryptionService:
    def __init__(self):
        key = settings.ENCRYPTION_KEY.encode('utf-8')
        self.key = hashlib.sha256(key).digest()
    
    def encrypt(self, value: str) -> str:
        if not value:
            return ""
        key_bytes = self.key[:16]
        encrypted = bytearray()
        for i, char in enumerate(value.encode('utf-8')):
            encrypted.append(char ^ key_bytes[i % len(key_bytes)])
        return base64.urlsafe_b64encode(bytes(encrypted)).decode('utf-8')
    
    def decrypt(self, value: str) -> str:
        if not value:
            return ""
        try:
            key_bytes = self.key[:16]
            decoded = base64.urlsafe_b64decode(value.encode('utf-8'))
            decrypted = bytearray()
            for i, byte in enumerate(decoded):
                decrypted.append(byte ^ key_bytes[i % len(key_bytes)])
            return bytes(decrypted).decode('utf-8')
        except Exception:
            return ""


encryption_service = EncryptionService()