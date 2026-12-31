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
        """
        获取 API Key 使用日志列表查询表达式

        使用 OR 跨字段匹配关键字，其余筛选条件仍需同时满足

        :param user_id: 所属用户 ID，None 表示不限用户
        :param api_key_id: API Key ID
        :param category: 调用类别
        :param status: 调用结果
        :param keyword: API Key 名称、请求路径或工具名称的搜索关键字
        :return:
        """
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
        """
        创建 API Key 使用日志

        :param db: 数据库会话
        :param obj: 创建 API Key 使用日志参数
        :return:
        """
        return await self.create_model(db, obj)


api_key_log_dao = CRUDApiKeyLog(ApiKeyLog)
