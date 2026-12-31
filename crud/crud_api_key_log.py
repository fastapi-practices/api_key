from typing import Any

import sqlalchemy as sa

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy_crud_plus import CRUDPlus

from backend.plugin.api_key.model import ApiKeyLog
from backend.plugin.api_key.schema.api_key import CreateApiKeyLogParam


class CRUDApiKeyLog(CRUDPlus[ApiKeyLog]):
    """API Key 使用日志数据库操作类"""

    async def get_select(
        self,
        *,
        user_id: int | None,
        api_key_id: int | None,
        category: str | None,
        status: int | None,
        keyword: str | None,
    ) -> sa.Select:
        """构建分页查询，用 OR 匹配名称、路径和工具名"""
        filters: dict[str, Any] = {'deleted': 0}
        if user_id is not None:
            filters['user_id'] = user_id
        if api_key_id is not None:
            filters['api_key_id'] = api_key_id
        if category:
            filters['category'] = category
        if status is not None:
            filters['status'] = status
        stmt = await self.select_order('id', 'desc', **filters)
        if keyword:
            stmt = stmt.where(
                sa.or_(
                    self.model.key_name.icontains(keyword, autoescape=True),
                    self.model.path.icontains(keyword, autoescape=True),
                    self.model.tool_name.icontains(keyword, autoescape=True),
                )
            )
        return stmt

    async def create(self, db: AsyncSession, obj: CreateApiKeyLogParam) -> ApiKeyLog:
        """创建 API Key 使用日志"""
        return await self.create_model(db, obj)


api_key_log_dao = CRUDApiKeyLog(ApiKeyLog)
