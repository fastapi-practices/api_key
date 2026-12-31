import hashlib
import secrets

from backend.core.conf import settings


def generate_api_key() -> str:
    """生成 API Key"""
    return f'{settings.API_KEY_GENERATE_PREFIX}{secrets.token_urlsafe(32)}'


def hash_api_key(token: str) -> str:
    """计算用于认证的 API Key 摘要"""
    return hashlib.sha256(token.encode()).hexdigest()
