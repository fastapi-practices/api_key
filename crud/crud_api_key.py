from itertools import batched
from typing import Any

import sqlalchemy as sa

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy_crud_plus import CRUDPlus

from backend.app.admin.model import User
from backend.common.enums import StatusType
from backend.plugin.api_key.model import ApiKey
from backend.plugin.api_key.schema.api_key import CreateApiKeyParam, UpdateApiKeyParam
from backend.utils.timezone import timezone


class CRUDApiKey(CRUDPlus[ApiKey]):
    """API Key 数据库操作类"""

    async def get(self, db: AsyncSession, pk: int, user_id: int | None) -> ApiKey | None:
        """
        获取 API Key

        :param db: 数据库会话
        :param pk: API Key ID
        :param user_id: 所属用户 ID，None 表示不限用户
        :return:
        """
        filters: dict[str, Any] = {'user_id': user_id} if user_id is not None else {}
        return await self.select_model(db, pk, deleted=0, **filters)

    async def get_by_key_hash(self, db: AsyncSession, key_hash: str) -> ApiKey | None:
        """
        通过密钥摘要获取 API Key

        使用 EXISTS 检查所属用户的启用和删除状态，避免依赖尚未过期的用户缓存

        :param db: 数据库会话
        :param key_hash: API Key 摘要
        :return:
        """
        owner = sa.exists().where(User.id == self.model.user_id, User.deleted == 0, User.status == StatusType.enable)
        return await self.select_model_by_column(db, owner, key_hash=key_hash, deleted=0)

    async def get_select(self, user_id: int | None, name: str | None, status: int | None) -> sa.Select:
        """
        获取 API Key 列表查询表达式

        :param user_id: 所属用户 ID，None 表示不限用户
        :param name: API Key 名称
        :param status: API Key 状态
        :return:
        """
        filters: dict[str, Any] = {'deleted': 0}
        if user_id is not None:
            filters['user_id'] = user_id
        if name:
            filters['name__like'] = f'%{name}%'
        if status is not None:
            filters['status'] = status
        return await self.select_order('id', 'desc', **filters)

    async def create(self, db: AsyncSession, user_id: int, key_hash: str, key: str, obj: CreateApiKeyParam) -> ApiKey:
        """
        创建 API Key

        :param db: 数据库会话
        :param user_id: 所属用户 ID
        :param key_hash: API Key 摘要
        :param key: 脱敏后的 API Key
        :param obj: 创建 API Key 参数
        :return:
        """
        return await self.create_model(db, obj, user_id=user_id, key_hash=key_hash, key=key, flush=True)

    async def update(self, db: AsyncSession, pk: int, user_id: int | None, obj: UpdateApiKeyParam) -> int:
        """
        更新 API Key

        :param db: 数据库会话
        :param pk: API Key ID
        :param user_id: 所属用户 ID，None 表示不限用户
        :param obj: 更新 API Key 参数
        :return:
        """
        filters: dict[str, Any] = {'user_id': user_id} if user_id is not None else {}
        return await self.update_model_by_column(db, obj, allow_multiple=True, id=pk, deleted=0, **filters)

    async def toggle_status(self, db: AsyncSession, pk: int, user_id: int | None) -> int:
        """
        切换 API Key 状态

        :param db: 数据库会话
        :param pk: API Key ID
        :param user_id: 所属用户 ID，None 表示不限用户
        :return:
        """
        filters: dict[str, Any] = {'user_id': user_id} if user_id is not None else {}
        return await self.update_model_by_column(
            db, {'status': 1 - self.model.status}, allow_multiple=True, id=pk, deleted=0, **filters
        )

    async def record_usage(self, db: AsyncSession, pk: int) -> int:
        """
        累计 API Key 调用次数并更新最近使用时间

        :param db: 数据库会话
        :param pk: API Key ID
        :return:
        """
        return await self.update_model_by_column(
            db,
            {'last_used_time': timezone.now(), 'call_count': self.model.call_count + 1},
            allow_multiple=True,
            id=pk,
            deleted=0,
        )

    async def delete(self, db: AsyncSession, pks: list[int], user_id: int | None) -> int:
        """
        批量逻辑删除 API Key

        :param db: 数据库会话
        :param pks: API Key ID 列表
        :param user_id: 所属用户 ID，None 表示不限用户
        :return:
        """
        if not pks:
            return 0
        filters: dict[str, Any] = {'user_id': user_id} if user_id is not None else {}
        deleted_time = timezone.now()
        count = 0
        for batch in batched(pks, 100):
            count += await self.delete_model_by_column(
                db,
                allow_multiple=True,
                logical_deletion=True,
                deleted_flag_column='deleted',
                deleted_flag_value=self.model.id,
                deleted_at_column='deleted_time',
                deleted_at_factory=deleted_time,
                id__in=list(batch),
                deleted=0,
                **filters,
            )
        return count


api_key_dao = CRUDApiKey(ApiKey)
