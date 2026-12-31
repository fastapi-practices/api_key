from typing import Literal

from backend.common.context import ctx
from backend.common.enums import StatusType
from backend.common.exception import errors
from backend.common.log import log
from backend.database.db import async_db_session
from backend.plugin.api_key.crud import api_key_dao
from backend.plugin.api_key.crud.crud_api_key_log import api_key_log_dao
from backend.plugin.api_key.model import ApiKey
from backend.plugin.api_key.schema.api_key import CreateApiKeyLogParam
from backend.plugin.api_key.utils.key_ops import hash_api_key
from backend.utils.timezone import timezone


async def authenticate_api_key(*, token: str) -> ApiKey:
    """校验密钥、有效期和归属用户状态"""
    async with async_db_session() as db:
        api_key = await api_key_dao.get_by_key_hash(db, hash_api_key(token))
    if not api_key:
        raise errors.AuthorizationError(msg='API Key 无效')
    if api_key.status != StatusType.enable:
        raise errors.AuthorizationError(msg='API Key 已被禁用')
    if api_key.expire_time is not None and api_key.expire_time <= timezone.now():
        raise errors.AuthorizationError(msg='API Key 已过期')
    return api_key


async def record_api_key_usage(
    *,
    api_key: ApiKey,
    category: Literal['api', 'internal_mcp'],
    method: str,
    path: str,
    tool_names: list[str],
    status_code: int,
    reason: str | None,
    cost_time: float,
    ip: str | None,
    user_agent: str | None,
) -> None:
    """独立事务保存使用日志和调用次数，写入失败不影响业务响应"""
    try:
        error = ctx.request_exception
        if error and not reason:
            status_code = error.code or status_code
            reason = error.msg
        obj = CreateApiKeyLogParam(
            api_key_id=api_key.id,
            key_name=api_key.name,
            user_id=api_key.user_id,
            category=category,
            method=method[:16],
            path=path[:512],
            tool_name=', '.join(tool_names)[:255] or None,
            status_code=status_code,
            status=StatusType.disable if error or status_code >= 400 else StatusType.enable,
            msg=reason,
            cost_time=cost_time,
            ip=ip[:64] if ip else None,
            user_agent=user_agent[:512] if user_agent else None,
        )

        async with async_db_session.begin() as db:
            await api_key_log_dao.create(db, obj)
            await api_key_dao.record_usage(db, api_key.id)
    except Exception as exc:
        log.warning('API Key {} 使用日志写入失败：{}', api_key.id, type(exc).__name__)
