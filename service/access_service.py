from fastapi import FastAPI

from backend.common.context import ctx
from backend.common.enums import StatusType
from backend.common.exception import errors
from backend.common.log import log
from backend.core.conf import settings
from backend.database.db import async_db_session
from backend.plugin.api_key.crud import api_key_dao
from backend.plugin.api_key.crud.crud_api_key_log import api_key_log_dao
from backend.plugin.api_key.model import ApiKey
from backend.plugin.api_key.schema.api_key import CreateApiKeyLogParam
from backend.plugin.api_key.utils.key_ops import hash_api_key
from backend.plugin.api_key.utils.scope import match_path_pattern, resolve_api_template
from backend.utils.timezone import timezone


def is_api_key_mutation(*, method: str, path: str) -> bool:
    """
    判断请求是否属于受限密钥禁止的管理操作

    :param method: HTTP 请求方法
    :param path: 请求路径
    :return:
    """
    key_path = f'{settings.FASTAPI_API_V1_PATH.rstrip("/")}/sys/api-keys'
    return method not in {'GET', 'HEAD'} and (path == key_path or path.startswith(f'{key_path}/'))


async def authenticate_api_key(*, token: str) -> ApiKey:
    """
    校验 API Key 的状态、有效期和所属用户状态

    :param token: API Key 明文
    :return:
    """
    async with async_db_session() as db:
        api_key = await api_key_dao.get_by_key_hash(db, hash_api_key(token))
    if not api_key:
        raise errors.AuthorizationError(msg='API Key 无效')
    if api_key.status != StatusType.enable:
        raise errors.AuthorizationError(msg='API Key 已被禁用')
    if api_key.expire_time is not None and api_key.expire_time <= timezone.now():
        raise errors.AuthorizationError(msg='API Key 已过期')
    return api_key


def check_scope(*, api_key: ApiKey, app: FastAPI, method: str, path: str) -> None:
    """
    校验 API Key 的接口访问权限

    :param api_key: 已通过认证的 API Key
    :param app: FastAPI 应用
    :param method: HTTP 请求方法
    :param path: 请求路径
    :return:
    """
    if api_key.scope_mode == 'all':
        return
    if api_key.scope_mode != 'custom':
        raise errors.AuthorizationError(msg='API Key 权限范围无效')
    # 禁止通配规则授予密钥管理权限，防止受限密钥自行提权
    if is_api_key_mutation(method=method, path=path):
        raise errors.AuthorizationError(msg='受限 API Key 不能管理密钥')

    rules = api_key.api_scope or []
    route_path = resolve_api_template(app, method, path) if any('{' in rule['path'] for rule in rules) else None
    for rule in rules:
        if rule['method'].upper() in ('*', method) and match_path_pattern(rule['path'], path, route_path=route_path):
            return
    raise errors.AuthorizationError(msg='接口不在该 API Key 的权限范围内')


async def record_api_key_usage(
    *,
    api_key: ApiKey,
    method: str,
    path: str,
    status_code: int,
    reason: str | None,
    cost_time: float,
    ip: str | None,
    user_agent: str | None,
) -> None:
    """
    记录 API Key 使用日志并更新调用统计

    使用独立事务，业务请求回滚时仍保留调用记录

    :param api_key: 已通过认证的 API Key
    :param method: HTTP 请求方法
    :param path: 请求路径
    :param status_code: HTTP 响应状态码
    :param reason: 请求失败原因
    :param cost_time: 请求耗时（毫秒）
    :param ip: 客户端 IP 地址
    :param user_agent: 客户端 User-Agent
    :return:
    """
    try:
        error = ctx.request_exception
        if error and not reason:
            status_code = error.code or status_code
            reason = error.msg
        obj = CreateApiKeyLogParam(
            api_key_id=api_key.id,
            key_name=api_key.name,
            user_id=api_key.user_id,
            method=method[:16],
            path=path[:512],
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
