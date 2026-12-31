from time import perf_counter
from typing import TYPE_CHECKING

from starlette.requests import Request
from starlette.routing import get_route_path
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from backend.common.exception import errors
from backend.plugin.api_key.service.access_service import check_scope, record_api_key_usage

if TYPE_CHECKING:
    from backend.plugin.api_key.model import ApiKey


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

        app = self.app
        try:
            check_scope(api_key=api_key, app=request.app, method=method, path=path)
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
                method=method,
                path=path,
                status_code=status_code,
                reason=reason,
                cost_time=round((perf_counter() - started) * 1000, 2),
                ip=request.client.host if request.client else None,
                user_agent=request.headers.get('user-agent'),
            )
