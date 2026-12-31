from fastapi import Request
from starlette.authentication import AuthCredentials

from backend.app.admin.schema.user import GetUserInfoWithRelationDetail
from backend.app.admin.service.user_service import user_service
from backend.common.context import ctx
from backend.common.exception import errors
from backend.common.log import log
from backend.middleware.jwt_auth_middleware import AuthenticationError, JwtAuthMiddleware
from backend.plugin.api_key.service.access_service import authenticate_api_key
from backend.plugin.api_key.utils.key_ops import get_api_key_prefix


class JwtApiKeyAuthMiddleware(JwtAuthMiddleware):
    """JWT 和 API Key 认证中间件"""

    async def authenticate(self, request: Request) -> tuple[AuthCredentials, GetUserInfoWithRelationDetail] | None:
        """
        使用 JWT 或 API Key 认证请求

        :param request: FastAPI 请求对象
        :return:
        """
        token = self.extract_token(request)
        if token is None:
            return None
        if not token.startswith(get_api_key_prefix()):
            return await super().authenticate(request)
        if request.scope['type'] != 'http':
            raise AuthenticationError(code=403, msg='API Key 仅支持 HTTP 请求')

        try:
            api_key = await authenticate_api_key(token=token)
            ctx.user_id = api_key.user_id
            user = await user_service.get_jwt_user(user_id=api_key.user_id)
        except errors.TokenError as exc:
            headers = dict(exc.headers) if exc.headers else None
            raise AuthenticationError(code=exc.code, msg=exc.detail, headers=headers) from exc
        except errors.AuthorizationError as exc:
            raise AuthenticationError(code=exc.code, msg=exc.msg) from exc
        except Exception as exc:
            log.error('API Key 认证异常：{}', type(exc).__name__)
            raise AuthenticationError(code=500, msg='Internal Server Error') from exc

        ctx.is_superuser = user.is_superuser
        request.scope['api_key'] = api_key
        return AuthCredentials(['authenticated']), user
