import operator

from collections.abc import Generator
from contextlib import contextmanager
from typing import Any

from asyncpg.exceptions import StringDataRightTruncationError
from fastapi import FastAPI
from sqlalchemy.exc import DataError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.common.exception import errors
from backend.common.pagination import PageData, paging_data
from backend.core.conf import settings
from backend.plugin.api_key.crud import api_key_dao
from backend.plugin.api_key.crud.crud_api_key_log import api_key_log_dao
from backend.plugin.api_key.schema.api_key import (
    ApiEndpointOption,
    CreateApiKeyDetail,
    CreateApiKeyParam,
    GetApiKeyDetail,
    GetApiKeyLogDetail,
    GetApiKeyScopeOptions,
    McpServerOption,
    McpToolOption,
    UpdateApiKeyParam,
)
from backend.plugin.api_key.service.access_service import is_api_key_mutation
from backend.plugin.api_key.utils.key_ops import generate_api_key, hash_api_key
from backend.plugin.api_key.utils.scope import iter_mcp_routes


@contextmanager
def _handle_input_overflow() -> Generator[None, None, None]:
    """将字符串超长和整数参数溢出转换为请求错误"""
    try:
        yield
    except DataError as exc:
        error = exc.driver_exception
        if not isinstance(error, StringDataRightTruncationError) and not isinstance(error.__cause__, OverflowError):
            raise
        raise errors.RequestError(msg='请求参数超出数据库字段允许的范围') from exc


def _build_api_options(app: FastAPI) -> list[ApiEndpointOption]:
    """
    获取可授权的 API 接口列表

    :param app: FastAPI 应用
    :return:
    """
    v1 = settings.FASTAPI_API_V1_PATH.rstrip('/')
    apis: list[ApiEndpointOption] = []
    for path, item in (app.openapi().get('paths') or {}).items():
        if not path.startswith(f'{v1}/') or path.startswith(f'{v1}/auth/'):
            continue
        for method, operation in item.items():
            if is_api_key_mutation(method=method.upper(), path=path):
                continue
            if method.lower() not in ('get', 'post', 'put', 'patch', 'delete', 'head', 'options') or not isinstance(
                operation, dict
            ):
                continue
            apis.append(
                ApiEndpointOption(
                    method=method.upper(),
                    path=path,
                    tag=(operation.get('tags') or ['未分组'])[0],
                    summary=operation.get('summary') or '',
                )
            )
    return sorted(apis, key=operator.attrgetter('tag', 'path', 'method'))


def _find_fastmcp(asgi_app: Any) -> Any:
    """
    从 ASGI 应用及其中间件中查找 FastMCP 实例

    :param asgi_app: MCP 路由对应的 ASGI 应用
    :return:
    """
    current = asgi_app
    seen: set[int] = set()
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        state = getattr(current, 'state', None)
        server = getattr(state, 'fastmcp_server', None) if state is not None else None
        if server is not None and hasattr(server, 'list_tools'):
            return server
        if hasattr(current, 'list_tools') and hasattr(current, 'http_app'):
            return current
        current = getattr(current, 'app', None)
    return None


async def _build_internal_mcp_options(app: FastAPI) -> list[McpServerOption]:
    """
    获取内部 MCP 服务及其工具列表

    :param app: FastAPI 应用
    :return:
    """
    result: list[McpServerOption] = []
    for route in sorted(iter_mcp_routes(app), key=operator.attrgetter('path')):
        target = route.path.rstrip('/')
        server = _find_fastmcp(route.app)
        label = getattr(server, 'name', '') or route.name or target
        tools: list[McpToolOption] = []
        if server is not None:
            try:
                raw_tools = await server.list_tools()
                tools = [
                    McpToolOption(name=tool.name, description=getattr(tool, 'description', None) or '')
                    for tool in raw_tools
                ]
                tools.sort(key=operator.attrgetter('name'))
            except Exception:
                tools = []
        result.append(McpServerOption(target=target, label=label, endpoint=route.path, tools=tools))
    return result


class ApiKeyService:
    """API Key 服务类"""

    @staticmethod
    async def get(*, db: AsyncSession, user_id: int, is_superuser: bool, pk: int) -> GetApiKeyDetail:
        """
        获取 API Key 详情

        :param db: 数据库会话
        :param user_id: 当前用户 ID
        :param is_superuser: 当前用户是否为超级管理员
        :param pk: API Key ID
        :return:
        """
        with _handle_input_overflow():
            api_key = await api_key_dao.get(db, pk, None if is_superuser else user_id)
        if not api_key:
            raise errors.NotFoundError(msg='API Key 不存在')
        return GetApiKeyDetail.model_validate(api_key)

    @staticmethod
    async def get_list(
        *,
        db: AsyncSession,
        user_id: int,
        is_superuser: bool,
        name: str | None = None,
        status: int | None = None,
    ) -> PageData[GetApiKeyDetail]:
        """
        获取 API Key 分页列表

        :param db: 数据库会话
        :param user_id: 当前用户 ID
        :param is_superuser: 当前用户是否为超级管理员
        :param name: API Key 名称
        :param status: API Key 状态
        :return:
        """
        stmt = await api_key_dao.get_select(None if is_superuser else user_id, name, status)
        with _handle_input_overflow():
            page_data = await paging_data(db, stmt)
        return PageData[GetApiKeyDetail].model_validate(page_data)

    @staticmethod
    async def create(*, db: AsyncSession, user_id: int, obj: CreateApiKeyParam) -> CreateApiKeyDetail:
        """
        创建 API Key

        :param db: 数据库会话
        :param user_id: 所属用户 ID
        :param obj: 创建 API Key 参数
        :return:
        """
        token = generate_api_key()
        masked = f'{token[:8]}********{token[-4:]}'
        with _handle_input_overflow():
            api_key = await api_key_dao.create(db, user_id, hash_api_key(token), masked, obj)
        return CreateApiKeyDetail.model_validate(api_key).model_copy(update={'key': token})

    @staticmethod
    async def update(*, db: AsyncSession, user_id: int, is_superuser: bool, pk: int, obj: UpdateApiKeyParam) -> int:
        """
        更新 API Key

        :param db: 数据库会话
        :param user_id: 当前用户 ID
        :param is_superuser: 当前用户是否为超级管理员
        :param pk: API Key ID
        :param obj: 更新 API Key 参数
        :return:
        """
        with _handle_input_overflow():
            count = await api_key_dao.update(db, pk, None if is_superuser else user_id, obj)
        if not count:
            raise errors.NotFoundError(msg='API Key 不存在')
        return count

    @staticmethod
    async def update_status(*, db: AsyncSession, user_id: int, is_superuser: bool, pk: int) -> int:
        """
        切换 API Key 状态

        :param db: 数据库会话
        :param user_id: 当前用户 ID
        :param is_superuser: 当前用户是否为超级管理员
        :param pk: API Key ID
        :return:
        """
        with _handle_input_overflow():
            count = await api_key_dao.toggle_status(db, pk, None if is_superuser else user_id)
        if not count:
            raise errors.NotFoundError(msg='API Key 不存在')
        return count

    @staticmethod
    async def get_logs(
        *,
        db: AsyncSession,
        user_id: int,
        is_superuser: bool,
        api_key_id: int | None = None,
        category: str | None = None,
        status: int | None = None,
        keyword: str | None = None,
    ) -> PageData[GetApiKeyLogDetail]:
        """
        获取 API Key 使用日志分页列表

        :param db: 数据库会话
        :param user_id: 当前用户 ID
        :param is_superuser: 当前用户是否为超级管理员
        :param api_key_id: API Key ID
        :param category: 调用类别
        :param status: 调用结果
        :param keyword: API Key 名称、请求路径或工具名称的搜索关键字
        :return:
        """
        stmt = await api_key_log_dao.get_select(
            user_id=None if is_superuser else user_id,
            api_key_id=api_key_id,
            category=category,
            status=status,
            keyword=keyword,
        )
        with _handle_input_overflow():
            page_data = await paging_data(db, stmt)
        return PageData[GetApiKeyLogDetail].model_validate(page_data)

    @staticmethod
    async def get_scope_options(*, app: FastAPI) -> GetApiKeyScopeOptions:
        """
        获取 API Key 权限范围可选项

        :param app: FastAPI 应用
        :return:
        """
        return GetApiKeyScopeOptions(apis=_build_api_options(app), internal_mcps=await _build_internal_mcp_options(app))

    @staticmethod
    async def delete(*, db: AsyncSession, user_id: int, is_superuser: bool, pks: list[int]) -> int:
        """
        批量删除 API Key

        :param db: 数据库会话
        :param user_id: 当前用户 ID
        :param is_superuser: 当前用户是否为超级管理员
        :param pks: API Key ID 列表
        :return:
        """
        ids = list(dict.fromkeys(pks))
        with _handle_input_overflow():
            count = await api_key_dao.delete(db, ids, None if is_superuser else user_id)
        if count != len(ids):
            raise errors.NotFoundError(msg='API Key 不存在')
        return count


api_key_service = ApiKeyService()
