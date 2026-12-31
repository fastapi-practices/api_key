from time import perf_counter
from typing import TYPE_CHECKING

from fastapi.routing import iter_route_contexts
from starlette.requests import Request
from starlette.routing import Match, get_route_path
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from backend.common.context import ctx
from backend.common.dataclasses import RequestException
from backend.common.enums import RequestExceptionKind
from backend.common.exception import errors
from backend.common.response.response_schema import MsgSpecJSONResponse
from backend.plugin.api_key.service.access_service import record_api_key_usage
from backend.plugin.api_key.utils.scope import (
    CATEGORY_API,
    CATEGORY_INTERNAL_MCP,
    check_scope,
    extract_tool_names,
    iter_mcp_routes,
)

if TYPE_CHECKING:
    from backend.plugin.api_key.model import ApiKey

_MAX_MCP_BODY_SIZE = 8 * 1024 * 1024


async def _read_mcp_request(request: Request) -> tuple[list[str], Receive]:
    """限制 JSON-RPC 请求大小，解析成功后向下游重放一次原始请求体"""
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > _MAX_MCP_BODY_SIZE:
            raise errors.RequestError(code=413, msg='MCP 请求体过大')
        body.extend(chunk)

    try:
        names = extract_tool_names(bytes(body))
    except (TypeError, ValueError, RecursionError) as exc:
        raise errors.RequestError(msg='MCP 请求格式无效') from exc

    async def replay_receive() -> Message:
        nonlocal body
        if body:
            chunk = bytes(body)
            body.clear()
            return {'type': 'http.request', 'body': chunk, 'more_body': False}
        return await request.receive()

    return names, replay_receive


def _resolve_api_template(request: Request, path: str) -> str | None:
    """按路由注册顺序解析实际接口模板，包括嵌套的 FastAPI 路由"""
    for route in iter_route_contexts(request.app.routes):
        if request.method in (getattr(route, 'methods', None) or ()) and route.path_regex.match(path):
            return route.path_format
    return None


class ApiKeyAccessMiddleware:
    """使用已认证的 API Key 检查范围并记录调用，不缓冲响应流"""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        api_key: ApiKey | None = scope.pop('api_key', None)
        if api_key is None:
            await self.app(scope, receive, send)
            return

        started = perf_counter()
        request = Request(scope, receive)
        path = get_route_path(scope)
        method = request.method
        target = next(
            (route.path.rstrip('/') for route in iter_mcp_routes(request.app) if route.matches(scope)[0] == Match.FULL),
            None,
        )
        category = CATEGORY_INTERNAL_MCP if target or path.startswith('/mcp/') else CATEGORY_API
        route_path = reason = None
        tool_names: list[str] = []
        status_code = 403
        if category == CATEGORY_INTERNAL_MCP:
            if method == 'POST':
                try:
                    tool_names, receive = await _read_mcp_request(request)
                except errors.RequestError as exc:
                    reason = exc.msg
                    status_code = exc.code
        elif api_key.scope_mode == 'custom' and any('{' in rule['path'] for rule in api_key.api_scope or []):
            route_path = _resolve_api_template(request, path)

        reason = reason or check_scope(
            api_key.scope_mode,
            api_key.api_scope,
            api_key.mcp_scope,
            category=category,
            method=method,
            path=path,
            target=target,
            route_path=route_path,
            tool_names=tool_names,
        )

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code
            if message['type'] == 'http.response.start':
                status_code = message['status']
            await send(message)

        try:
            if reason:
                ctx.request_exception = RequestException(
                    kind=RequestExceptionKind.authentication, code=status_code, msg=reason
                )
                response = MsgSpecJSONResponse(
                    content={'code': status_code, 'msg': reason, 'data': None}, status_code=status_code
                )
                await response(scope, receive, send)
                return
            status_code = 500
            await self.app(scope, receive, send_wrapper)
        except Exception:
            status_code = 500
            reason = '服务内部错误'
            raise
        finally:
            await record_api_key_usage(
                api_key=api_key,
                category=category,
                method=method,
                path=path,
                tool_names=tool_names,
                status_code=status_code,
                reason=reason,
                cost_time=round((perf_counter() - started) * 1000, 2),
                ip=request.client.host if request.client else None,
                user_agent=request.headers.get('user-agent'),
            )
