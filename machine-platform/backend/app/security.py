import base64
import os
from datetime import datetime, timedelta
from typing import Optional

import bcrypt
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from jose import JWTError, jwt

from app.config import settings


# ─── 密码哈希（直接使用 bcrypt，不经 passlib）──────────────
def hash_password(plain: str) -> str:
    return bcrypt.hashpw(plain.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))
    except Exception:
        return False


# ─── AES-256-GCM 加解密 SSH 密码 ──────────────────────────
def _get_aes_key() -> bytes:
    key_b64 = settings.ENCRYPTION_KEY
    key = base64.b64decode(key_b64)
    # 确保是 32 字节
    if len(key) < 32:
        key = key.ljust(32, b"\x00")
    return key[:32]


def encrypt_password(plain: str) -> str:
    """返回 base64(nonce + ciphertext) 字符串"""
    key = _get_aes_key()
    aesgcm = AESGCM(key)
    nonce = os.urandom(12)
    ct = aesgcm.encrypt(nonce, plain.encode("utf-8"), None)
    return base64.b64encode(nonce + ct).decode("utf-8")


def decrypt_password(enc: str) -> str:
    """解密 base64(nonce + ciphertext) 字符串"""
    key = _get_aes_key()
    aesgcm = AESGCM(key)
    raw = base64.b64decode(enc)
    nonce, ct = raw[:12], raw[12:]
    return aesgcm.decrypt(nonce, ct, None).decode("utf-8")


# ─── JWT ──────────────────────────────────────────────────
def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    expire = datetime.utcnow() + (expires_delta or timedelta(minutes=settings.JWT_EXPIRE_MINUTES))
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def decode_token(token: str) -> Optional[dict]:
    try:
        return jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
    except JWTError:
        return None
