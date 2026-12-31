from fastapi import FastAPI
from starlette.middleware import Middleware
from starlette.middleware.authentication import AuthenticationMiddleware

from backend.plugin.api_key.middleware import JwtApiKeyAuthMiddleware
from backend.plugin.api_key.middleware.access_middleware import ApiKeyAccessMiddleware
from backend.plugin.patching import replace_middleware


def setup(app: FastAPI) -> None:
    """在统一认证之后、业务处理之前检查 API Key 权限范围"""
    replace_middleware(
        app,
        AuthenticationMiddleware,
        AuthenticationMiddleware,
        backend=JwtApiKeyAuthMiddleware(),
        on_error=JwtApiKeyAuthMiddleware.auth_exception_handler,
    )
    for index, middleware in enumerate(app.user_middleware):
        if middleware.cls is AuthenticationMiddleware:
            app.user_middleware.insert(index + 1, Middleware(ApiKeyAccessMiddleware))
            break
