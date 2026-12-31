import operator

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from backend.common.exception import errors
from backend.common.pagination import paging_data
from backend.core.conf import settings
from backend.plugin.api_key.crud import api_key_dao, api_key_log_dao
from backend.plugin.api_key.model import ApiKey
from backend.plugin.api_key.schema.api_key import (
    CreateApiKeyParam,
    UpdateApiKeyParam,
)
from backend.plugin.api_key.utils.key_ops import generate_api_key


def _build_api_options(app: Any) -> list[dict[str, str]]:
    v1 = settings.FASTAPI_API_V1_PATH.rstrip('/')
    apis: list[dict[str, str]] = []
    for path, item in (app.openapi().get('paths') or {}).items():
        if not path.startswith(f'{v1}/') or path.startswith(f'{v1}/auth/'):
            continue
        for method, operation in item.items():
            if method.lower() not in ('get', 'post', 'put', 'patch', 'delete') or not isinstance(operation, dict):
                continue
            apis.append(
                {
                    'method': method.upper(),
                    'path': path,
                    'tag': (operation.get('tags') or ['未分组'])[0],
                    'summary': operation.get('summary') or '',
                }
            )
    return sorted(apis, key=operator.itemgetter('tag', 'path', 'method'))


def _find_fastmcp(asgi_app: Any) -> Any:
    """沿 ASGI 中间件包装链查找 FastMCP 实例（不依赖任何具体业务插件模块）"""
    current, seen, steps = asgi_app, set(), 0
    while current is not None and steps < 10 and id(current) not in seen:
        seen.add(id(current))
        steps += 1
        state = getattr(current, 'state', None)
        server = getattr(state, 'fastmcp_server', None) if state is not None else None
        if server is not None and hasattr(server, 'list_tools'):
            return server
        if hasattr(current, 'list_tools') and hasattr(current, 'http_app'):
            return current
        current = getattr(current, 'app', None)
    return None


async def _build_internal_mcp_options(app: Any) -> list[dict[str, Any]]:
    mount_routes = {
        (getattr(route, 'path', '') or '').rstrip('/'): route
        for route in app.routes
        if (getattr(route, 'path', '') or '').startswith('/mcp/')
    }
    result: list[dict[str, Any]] = []
    for mount_path in sorted(mount_routes):
        route = mount_routes[mount_path]
        server = _find_fastmcp(getattr(route, 'app', None))
        label = getattr(server, 'name', '') or getattr(route, 'name', '') or mount_path
        tools: list[dict[str, str]] = []
        if server is not None:
            try:
                raw_tools = await server.list_tools()
                tools = [
                    {'name': t.name, 'description': (getattr(t, 'description', '') or '')[:200]} for t in raw_tools
                ]
                tools.sort(key=operator.itemgetter('name'))
            except Exception:
                tools = []
        result.append({'target': mount_path, 'label': label, 'endpoint': mount_path, 'enabled': True, 'tools': tools})
    return result


class ApiKeyService:
    """API Key 服务类"""

    @staticmethod
    async def _get(*, db: AsyncSession, user_id: int, is_superuser: bool, pk: int) -> ApiKey:
        """
        获取 API Key

        :param db: 数据库会话
        :param user_id: 用户 ID
        :param is_superuser: 用户超级管理员权限
        :param pk: API Key ID
        :return:
        """
        if not is_superuser:
            api_key = await api_key_dao.get_by_user_id(db, user_id, pk)
        else:
            api_key = await api_key_dao.get(db, pk)
        if not api_key:
            raise errors.NotFoundError(msg='API Key 不存在')

        return api_key

    async def get(self, *, db: AsyncSession, user_id: int, is_superuser: bool, pk: int) -> ApiKey:
        """
        获取 API Key

        :param db: 数据库会话
        :param user_id: 用户 ID
        :param is_superuser: 用户超级管理员权限
        :param pk: API Key ID
        :return:
        """
        return await self._get(db=db, user_id=user_id, is_superuser=is_superuser, pk=pk)

    @staticmethod
    async def get_list(
        *,
        db: AsyncSession,
        user_id: int | None = None,
        is_superuser: bool,
        name: str | None = None,
        status: int | None = None,
    ) -> dict:
        """
        获取 API Key 分页列表

        :param db: 数据库会话
        :param user_id: 用户 ID
        :param is_superuser: 用户超级管理员权限
        :param name: API Key 名称
        :param status: 状态
        :return:
        """
        api_key_select = await api_key_dao.get_select(user_id, is_superuser, name, status)
        page_data = await paging_data(db, api_key_select)

        return page_data

    @staticmethod
    async def create(*, db: AsyncSession, user_id: int, obj: CreateApiKeyParam) -> ApiKey:
        """
        创建 API Key

        :param db: 数据库会话
        :param user_id: 用户 ID
        :param obj: 创建 API Key 参数
        :return:
        """
        api_key = generate_api_key()
        return await api_key_dao.create(db, user_id, api_key, obj)

    async def update(
        self, *, db: AsyncSession, user_id: int, is_superuser: bool, pk: int, obj: UpdateApiKeyParam
    ) -> int:
        """
        更新 API Key

        :param db: 数据库会话
        :param user_id: 用户 ID
        :param is_superuser: 用户超级管理员权限
        :param pk: API Key ID
        :param obj: 更新 API Key 参数
        :return:
        """
        api_key = await self._get(db=db, user_id=user_id, is_superuser=is_superuser, pk=pk)
        if not is_superuser and user_id != api_key.user_id:
            raise errors.AuthorizationError
        return await api_key_dao.update(db, pk, obj)

    async def update_status(self, *, db: AsyncSession, user_id: int, is_superuser: bool, pk: int) -> int:
        """
        切换 API Key 状态

        :param db: 数据库会话
        :param user_id: 用户 ID
        :param is_superuser: 用户超级管理员权限
        :param pk: API Key ID
        :return:
        """
        api_key = await self._get(db=db, user_id=user_id, is_superuser=is_superuser, pk=pk)
        if not is_superuser and user_id != api_key.user_id:
            raise errors.AuthorizationError
        next_status = 0 if api_key.status == 1 else 1
        return await api_key_dao.set_status(db, pk, next_status)

    @staticmethod
    async def get_logs(
        *,
        db: AsyncSession,
        user_id: int | None,
        is_superuser: bool,
        api_key_id: int | None = None,
        category: str | None = None,
        status: int | None = None,
        keyword: str | None = None,
    ) -> dict:
        """分页获取 API Key 使用日志"""
        stmt = api_key_log_dao.get_select(
            user_id=user_id,
            is_superuser=is_superuser,
            api_key_id=api_key_id,
            category=category,
            status=status,
            keyword=keyword,
        )
        return await paging_data(db, stmt)

    @staticmethod
    async def get_scope_options(*, app: Any) -> dict[str, Any]:
        """返回权限范围可选项：OpenAPI 接口目录与自动发现的 MCP 服务（含工具清单）"""
        return {
            'apis': _build_api_options(app),
            'internal_mcps': await _build_internal_mcp_options(app),
        }

    async def delete(self, *, db: AsyncSession, user_id: int, is_superuser: bool, pks: list[int]) -> int:
        """
        批量删除 API Key

        :param db: 数据库会话
        :param user_id: 用户 ID
        :param is_superuser: 用户超级管理员权限
        :param pks: API Key ID 列表
        :return:
        """
        for pk in pks:
            api_key = await self._get(db=db, user_id=user_id, is_superuser=is_superuser, pk=pk)
            if not is_superuser and user_id != api_key.user_id:
                raise errors.AuthorizationError
        return await api_key_dao.delete(db, pks)


api_key_service: ApiKeyService = ApiKeyService()
