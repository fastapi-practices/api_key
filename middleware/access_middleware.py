import time

from typing import Any

from fastapi.security.utils import get_authorization_scheme_param
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from backend.common.context import ctx
from backend.core.conf import settings
from backend.plugin.api_key.service.access_service import (
    load_api_key_snapshot,
    record_api_key_usage,
)
from backend.plugin.api_key.utils.scope import (
    CATEGORY_INTERNAL_MCP,
    check_scope,
    classify_path,
    extract_tool_names,
    internal_mcp_target,
)

_EXCEPTION_CTX_KEYS = (
    '__request_authentication_exception__',
    '__request_http_exception__',
    '__request_validation_exception__',
    '__request_assertion_error__',
    '__request_custom_exception__',
    '__request_unknown_exception__',
)


def _extract_bearer_token(scope: Scope) -> str | None:
    headers = {k.lower(): v.decode('latin-1') for k, v in scope.get('headers', [])}
    authorization = headers.get(b'authorization')
    if not authorization:
        return None
    scheme, token = get_authorization_scheme_param(authorization)
    if scheme.lower() != 'bearer':
        return None
    path = scope.get('path') or ''
    if path in getattr(settings, 'TOKEN_REQUEST_PATH_EXCLUDE', ()):
        return None
    for pattern in getattr(settings, 'TOKEN_REQUEST_PATH_EXCLUDE_PATTERN', ()):
        if pattern.match(path):
            return None
    return token


def _client_info(scope: Scope) -> tuple[str | None, str | None]:
    headers = {k.lower(): v.decode('latin-1') for k, v in scope.get('headers', [])}
    forwarded = headers.get(b'x-forwarded-for', '').split(',')[0].strip()
    client = scope.get('client')
    ip = forwarded or (client[0] if client else None)
    user_agent = headers.get(b'user-agent')
    return ip or None, user_agent


async def _read_request_body(receive: Receive) -> bytes:
    chunks: list[bytes] = []
    while True:
        message = await receive()
        chunks.append(message.get('body', b''))
        if not message.get('more_body'):
            break
    return b''.join(chunks)


def _context_exception() -> tuple[int | None, str | None]:
    try:
        for key in _EXCEPTION_CTX_KEYS:
            info = ctx.get(key)
            if info:
                return info.get('code'), info.get('msg')
    except Exception:
        pass
    return None, None


class ApiKeyAccessMiddleware:
    """API Key 范围与使用日志中间件（仅处理 Bearer API Key 请求，其余零成本透传）。

    插在 AuthenticationMiddleware 之前（ContextMiddleware / AccessMiddleware 之内）：
    1. 校验自定义范围白名单（REST 接口方法+路径模板、MCP 挂载路径+tools/call 工具名）；
    2. 放行后走原有 JwtApiKeyAuthMiddleware → RBAC / 数据权限，实现「Key 范围 ∩ 用户权限」叠加；
    3. 响应结束后写 sys_api_key_log 并累计 sys_api_key.call_count / last_used_time。
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope['type'] != 'http' or scope.get('method') == 'OPTIONS':
            await self.app(scope, receive, send)
            return

        token = _extract_bearer_token(scope)
        if not token or not token.startswith(settings.API_KEY_GENERATE_PREFIX):
            await self.app(scope, receive, send)
            return

        category = classify_path(scope.get('path') or '')
        snapshot = await load_api_key_snapshot(token)
        if snapshot is None:
            # Key 无效/停用/过期：透传给原认证中间件返回标准 401/403
            await self.app(scope, receive, send)
            return

        await self._handle_verified(scope, receive, send, category, snapshot)

    async def _handle_verified(
        self, scope: Scope, receive: Receive, send: Send, category: str, snapshot: dict[str, Any]
    ) -> None:
        started = time.perf_counter()
        method = (scope.get('method') or 'GET').upper()
        path = scope.get('path') or ''

        body_bytes = b''
        replay_receive = receive
        tool_names: list[str] = []
        if category == CATEGORY_INTERNAL_MCP and method == 'POST':
            body_bytes = await _read_request_body(receive)
            tool_names = extract_tool_names(body_bytes)
            body_sent = False

            async def replay_receive() -> dict[str, Any]:
                nonlocal body_sent
                if not body_sent:
                    body_sent = True
                    return {'type': 'http.request', 'body': body_bytes, 'more_body': False}
                return await receive()

        target = internal_mcp_target(path) if category == CATEGORY_INTERNAL_MCP else None
        reason = check_scope(
            snapshot['scope_mode'],
            snapshot['api_scope'],
            snapshot['mcp_scope'],
            category=category,
            method=method,
            path=path,
            target=target,
            tool_names=tool_names,
        )
        log_kwargs: dict[str, Any] = {
            'key_id': snapshot['id'],
            'key_name': snapshot['name'],
            'user_id': snapshot['user_id'],
            'category': category,
            'method': method,
            'path': path,
            'tool_name': ', '.join(tool_names) if tool_names else None,
        }
        ip, user_agent = _client_info(scope)
        log_kwargs.update({'ip': ip, 'user_agent': user_agent})

        if reason is not None:
            await record_api_key_usage(
                **log_kwargs,
                status_code=403,
                status=0,
                cost_time=round((time.perf_counter() - started) * 1000, 2),
                msg=reason,
            )
            response = JSONResponse(content={'code': 403, 'msg': reason, 'data': None}, status_code=403)
            await response(scope, replay_receive, send)
            return

        await self._pass_and_log(scope, replay_receive, send, log_kwargs, started)

    async def _pass_and_log(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
        log_kwargs: dict[str, Any],
        started: float,
    ) -> None:
        status_box: dict[str, Any] = {'status': 200}

        async def send_wrapper(message: dict[str, Any]) -> None:
            if message['type'] == 'http.response.start':
                status_box['status'] = message.get('status', 200)
            await send(message)

        error_code: int | None = None
        error_msg: str | None = None
        try:
            await self.app(scope, receive, send_wrapper)
        except Exception as exc:
            error_code = getattr(exc, 'code', 500)
            error_msg = str(getattr(exc, 'msg', str(exc)))[:500]
            raise
        finally:
            ctx_code, ctx_msg = _context_exception()
            status_code = int(ctx_code or error_code or status_box.get('status') or 200)
            msg = error_msg or ctx_msg
            await record_api_key_usage(
                **log_kwargs,
                status_code=status_code,
                status=1 if status_code < 400 else 0,
                cost_time=round((time.perf_counter() - started) * 1000, 2),
                msg=msg,
            )
