import hashlib
import secrets

from backend.core.conf import settings


def get_api_key_prefix() -> str:
    """获取 API Key 前缀"""
    prefix = getattr(settings, 'API_KEY_GENERATE_PREFIX', None)
    # 空前缀会使普通 JWT 也被识别为 API Key
    if not isinstance(prefix, str) or not prefix.strip():
        raise ValueError('API_KEY_GENERATE_PREFIX 必须为非空字符串')
    return prefix


def generate_api_key() -> str:
    """生成 API Key"""
    return f'{get_api_key_prefix()}{secrets.token_urlsafe(32)}'


def hash_api_key(token: str) -> str:
    """
    计算 API Key 摘要

    :param token: API Key 明文
    :return:
    """
    return hashlib.sha256(token.encode()).hexdigest()
