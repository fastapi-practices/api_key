from fastapi import FastAPI
from starlette.middleware import Middleware
from starlette.middleware.authentication import AuthenticationMiddleware

from backend.plugin.api_key.middleware import (
    ApiKeyAccessMiddleware,
    JwtApiKeyAuthMiddleware,
)
from backend.plugin.patching import replace_middleware


def setup(app: FastAPI) -> None:
    # 插在 AuthenticationMiddleware 之前（ContextMiddleware / AccessMiddleware 之内）
    for index, middleware in enumerate(app.user_middleware):
        if middleware.cls is AuthenticationMiddleware:
            app.user_middleware.insert(index, Middleware(ApiKeyAccessMiddleware))
            break

    # 替换中间件为插件自定义的中间件
    replace_middleware(
        app,
        AuthenticationMiddleware,
        AuthenticationMiddleware,
        backend=JwtApiKeyAuthMiddleware(),
        on_error=JwtApiKeyAuthMiddleware.auth_exception_handler,
    )
