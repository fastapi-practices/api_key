from time import perf_counter
from typing import TYPE_CHECKING

from starlette.requests import Request
from starlette.routing import Match, get_route_path
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from backend.common.exception import errors
from backend.plugin.api_key.service.access_service import check_scope, record_api_key_usage
from backend.plugin.api_key.utils.scope import extract_tool_names, iter_mcp_routes

if TYPE_CHECKING:
    from backend.plugin.api_key.model import ApiKey

_MAX_MCP_BODY_SIZE = 8 * 1024 * 1024


async def _read_mcp_request(request: Request) -> tuple[list[str], Receive]:
    """
    读取 MCP 请求体并提取工具名称

    :param request: FastAPI 请求对象
    :return:
    """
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
        """首次读取时返回已缓存的请求体，后续消息由原接收函数处理"""
        nonlocal body
        if body:
            chunk = bytes(body)
            body.clear()
            return {'type': 'http.request', 'body': chunk, 'more_body': False}
        return await request.receive()

    return names, replay_receive


class ApiKeyAccessMiddleware:
    """API Key 访问控制中间件"""

    def __init__(self, app: ASGIApp) -> None:
        """
        初始化 API Key 访问控制中间件

        :param app: 下游 ASGI 应用
        :return:
        """
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """
        校验 API Key 的访问权限并记录使用日志

        :param scope: ASGI 请求上下文
        :param receive: 接收请求消息的函数
        :param send: 发送响应消息的函数
        :return:
        """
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
        # 旧版 MCP 服务直接注册路由，使用路径中的服务名确定授权范围
        if target is None and path.startswith('/mcp/'):
            target = '/'.join(path.rstrip('/').split('/')[:3])

        tool_names: list[str] = []
        app = self.app
        try:
            if target is not None and method == 'POST':
                tool_names, receive = await _read_mcp_request(request)
            check_scope(
                api_key=api_key,
                app=request.app,
                method=method,
                path=path,
                target=target,
                tool_names=tool_names,
            )
        except errors.BaseExceptionError as exc:
            # 当前中间件位于 ExceptionMiddleware 外层，需显式调用应用的异常处理器
            handler = request.app.exception_handlers[errors.BaseExceptionError]
            app = await handler(request, exc)

        status_code = 500
        reason = None

        async def send_wrapper(message: Message) -> None:
            """
            记录响应状态码并转发 ASGI 消息

            :param message: ASGI 响应消息
            :return:
            """
            nonlocal status_code
            if message['type'] == 'http.response.start':
                status_code = message['status']
            await send(message)

        try:
            await app(scope, receive, send_wrapper)
        except Exception:
            status_code = 500
            reason = '服务内部错误'
            raise
        finally:
            await record_api_key_usage(
                api_key=api_key,
                category='internal_mcp' if target is not None else 'api',
                method=method,
                path=path,
                tool_names=tool_names,
                status_code=status_code,
                reason=reason,
                cost_time=round((perf_counter() - started) * 1000, 2),
                ip=request.client.host if request.client else None,
                user_agent=request.headers.get('user-agent'),
            )
