import sqlalchemy as sa

from sqlalchemy.sql import Select
from sqlalchemy_crud_plus import CRUDPlus

from backend.plugin.api_key.model import ApiKeyLog


class CRUDApiKeyLog(CRUDPlus[ApiKeyLog]):
    """API Key 使用日志数据库操作类"""

    def get_select(
        self,
        *,
        user_id: int | None,
        is_superuser: bool,
        api_key_id: int | None = None,
        category: str | None = None,
        status: int | None = None,
        keyword: str | None = None,
    ) -> Select:
        """获取使用日志查询表达式（普通用户仅能看本人 Key 的日志）"""
        stmt = sa.select(self.model).where(self.model.deleted == 0)
        if not is_superuser and user_id is not None:
            stmt = stmt.where(self.model.user_id == user_id)
        if api_key_id is not None:
            stmt = stmt.where(self.model.api_key_id == api_key_id)
        if category:
            stmt = stmt.where(self.model.category == category)
        if status is not None:
            stmt = stmt.where(self.model.status == status)
        if keyword:
            like = f'%{keyword}%'
            stmt = stmt.where(
                sa.or_(
                    self.model.key_name.ilike(like),
                    self.model.path.ilike(like),
                    self.model.tool_name.ilike(like),
                )
            )
        return stmt.order_by(self.model.id.desc())


api_key_log_dao: CRUDApiKeyLog = CRUDApiKeyLog(ApiKeyLog)
