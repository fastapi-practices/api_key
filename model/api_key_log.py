import sqlalchemy as sa

from sqlalchemy.orm import Mapped, mapped_column

from backend.common.model import Base, id_key


class ApiKeyLog(Base):
    """API Key 使用日志表"""

    __tablename__ = 'sys_api_key_log'

    id: Mapped[id_key] = mapped_column(init=False)
    api_key_id: Mapped[int] = mapped_column(sa.BigInteger, index=True, comment='API Key ID')
    user_id: Mapped[int] = mapped_column(sa.BigInteger, index=True, comment='归属用户 ID')
    category: Mapped[str] = mapped_column(sa.String(32), comment='调用类别（api / internal_mcp）')
    method: Mapped[str] = mapped_column(sa.String(16), comment='HTTP 方法')
    path: Mapped[str] = mapped_column(sa.String(512), comment='请求路径')
    status_code: Mapped[int] = mapped_column(sa.Integer, comment='响应状态码（含业务状态码）')
    status: Mapped[int] = mapped_column(default=1, comment='调用结果（0失败/拦截 1成功）')
    cost_time: Mapped[float] = mapped_column(default=0.0, comment='请求耗时（ms）')
    key_name: Mapped[str] = mapped_column(sa.String(64), default='', comment='API Key 名称快照')
    tool_name: Mapped[str | None] = mapped_column(sa.String(255), default=None, comment='MCP 工具名')
    msg: Mapped[str | None] = mapped_column(sa.Text, default=None, comment='拦截原因或错误摘要')
    ip: Mapped[str | None] = mapped_column(sa.String(64), default=None, comment='客户端 IP')
    user_agent: Mapped[str | None] = mapped_column(sa.String(512), default=None, comment='User-Agent')
