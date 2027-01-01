from fastapi import FastAPI
from starlette.middleware import Middleware
from starlette.middleware.authentication import AuthenticationMiddleware

from backend.plugin.api_key.middleware import JwtApiKeyAuthMiddleware
from backend.plugin.api_key.middleware.access_middleware import ApiKeyAccessMiddleware
from backend.plugin.patching import replace_middleware


def setup(app: FastAPI) -> None:
    """
    注册 API Key 认证和访问控制中间件

    :param app: FastAPI 应用
    :return:
    """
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
