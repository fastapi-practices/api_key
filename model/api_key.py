from datetime import datetime
from typing import Any

import sqlalchemy as sa

from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from backend.common.model import Base, id_key


class ApiKey(Base):
    """用户 API Key 表"""

    __tablename__ = 'sys_api_key'
    __table_args__ = (
        sa.UniqueConstraint('key_hash', 'deleted', name='uk_sys_api_key_key_deleted'),
        {'comment': '用户 API Key 表'},
    )

    id: Mapped[id_key] = mapped_column(init=False)
    user_id: Mapped[int] = mapped_column(sa.BigInteger, index=True, comment='用户 ID')
    name: Mapped[str] = mapped_column(sa.String(64), comment='API Key 名称')
    key_hash: Mapped[str] = mapped_column(sa.String(64), repr=False, comment='API Key 摘要')
    key: Mapped[str] = mapped_column(sa.String(64), comment='脱敏 API Key')
    status: Mapped[int] = mapped_column(default=1, comment='状态（0停用 1正常）')
    expire_time: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True), default=None, comment='过期时间（空表示永不过期）'
    )
    remark: Mapped[str | None] = mapped_column(sa.Text, default=None, comment='备注')
    scope_mode: Mapped[str] = mapped_column(
        sa.String(16), default='all', server_default='all', comment='范围模式（all全部 custom自定义）'
    )
    api_scope: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB, default=None, comment='API 权限范围规则')
    mcp_scope: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB, default=None, comment='MCP 权限范围规则')
    last_used_time: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True), default=None, comment='最近使用时间'
    )
    call_count: Mapped[int] = mapped_column(sa.BigInteger, default=0, server_default='0', comment='累计调用次数')
