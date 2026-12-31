import sqlalchemy as sa

from backend.common.enums import StatusType
from backend.common.log import log
from backend.database.db import async_db_session
from backend.plugin.api_key.crud import api_key_dao
from backend.plugin.api_key.model import ApiKey, ApiKeyLog
from backend.utils.timezone import timezone


async def record_api_key_usage(
    *,
    key_id: int,
    key_name: str,
    user_id: int,
    category: str,
    method: str,
    path: str,
    status_code: int,
    status: int,
    cost_time: float,
    tool_name: str | None = None,
    msg: str | None = None,
    ip: str | None = None,
    user_agent: str | None = None,
) -> None:
    """落一条使用日志并累计调用次数；写日志失败只记告警，绝不阻断业务请求"""
    try:
        now = timezone.now()
        async with async_db_session.begin() as db:
            db.add(
                ApiKeyLog(
                    api_key_id=key_id,
                    key_name=key_name[:64],
                    user_id=user_id,
                    category=category,
                    method=method[:16],
                    path=path[:512],
                    tool_name=tool_name[:255] if tool_name else None,
                    status_code=status_code,
                    status=status,
                    msg=msg[:1000] if msg else None,
                    cost_time=cost_time,
                    ip=ip[:64] if ip else None,
                    user_agent=user_agent[:500] if user_agent else None,
                )
            )
            await db.execute(
                sa.update(ApiKey)
                .where(ApiKey.id == key_id, ApiKey.deleted == 0)
                .values(last_used_time=now, call_count=sa.func.coalesce(ApiKey.call_count, 0) + 1)
            )
    except Exception as exc:
        log.warning(f'API Key 使用日志写入失败（key_id={key_id}）：{exc}')


async def load_api_key_snapshot(token: str) -> dict | None:
    """加载已验证 Key 的范围快照（脱离会话使用）；无效/停用/过期或查询异常返回 None，交由认证中间件处理"""
    try:
        async with async_db_session() as db:
            row = await api_key_dao.get_by_key(db, token)
            if row is None or row.status == StatusType.disable:
                return None
            if row.expire_time is not None and row.expire_time < timezone.now():
                return None
            return {
                'id': row.id,
                'user_id': row.user_id,
                'name': row.name,
                'scope_mode': row.scope_mode,
                'api_scope': row.api_scope or [],
                'mcp_scope': row.mcp_scope or [],
            }
    except Exception:
        return None
