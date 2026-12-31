import json

from collections.abc import Iterator
from typing import Any

from fastapi import FastAPI
from starlette.routing import Mount, Route

from backend.core.conf import settings

CATEGORY_API = 'api'
CATEGORY_INTERNAL_MCP = 'internal_mcp'


def is_api_key_mutation(method: str, path: str) -> bool:
    """识别不能授权给受限密钥的密钥管理操作"""
    key_path = f'{settings.FASTAPI_API_V1_PATH.rstrip("/")}/sys/api-keys'
    return method not in {'GET', 'HEAD'} and (path == key_path or path.startswith(f'{key_path}/'))


def iter_mcp_routes(app: FastAPI) -> Iterator[Mount | Route]:
    """按注册顺序识别独立挂载的 MCP 服务和 FastAPI 直接注册的 MCP 端点"""
    for route in app.routes:
        if isinstance(route, Mount):
            if route.path == '/mcp' or route.path.startswith('/mcp/'):
                yield route
        elif isinstance(route, Route):
            # app.mcp() 还可能注册 OAuth 路由，仅选取服务声明的传输路径
            state = getattr(route.app, 'state', None)
            if getattr(state, 'fastmcp_server', None) is not None and route.path == getattr(state, 'path', None):
                yield route


def match_path_pattern(pattern: str, path: str, *, route_path: str | None = None) -> bool:
    """匹配单段参数、单段通配符和末尾的多段通配符，避免参数模板覆盖同级静态接口"""
    expected = pattern.removesuffix('/').split('/')
    actual = path.removesuffix('/').split('/')
    template = route_path.removesuffix('/').split('/') if route_path else None
    if expected[-1] == '**':
        expected.pop()
        if len(actual) < len(expected):
            return False
    elif len(expected) != len(actual):
        return False

    for index, (segment, value) in enumerate(zip(expected, actual, strict=False)):
        if segment == '*' and value:
            continue
        if segment.startswith('{') and segment.endswith('}') and value:
            if template is not None and (index >= len(template) or not template[index].startswith('{')):
                return False
            continue
        if segment != value:
            return False
    return True


def extract_tool_names(body: bytes) -> list[str]:
    """检查整批 JSON-RPC 消息，拒绝无法确定工具名的调用"""
    payload = json.loads(body)
    items = payload if isinstance(payload, list) else [payload]
    if not items:
        raise ValueError('MCP 请求不能为空')
    names: dict[str, None] = {}
    for item in items:
        if not isinstance(item, dict):
            raise TypeError('MCP 消息格式错误')
        if item.get('method') != 'tools/call':
            continue
        params = item.get('params')
        name = params.get('name') if isinstance(params, dict) else None
        if not isinstance(name, str) or not name:
            raise ValueError('MCP 工具名无效')
        names[name] = None
    return list(names)


def check_scope(
    scope_mode: str,
    api_rules: list[dict[str, Any]] | None,
    mcp_rules: list[dict[str, Any]] | None,
    *,
    category: str,
    method: str = 'POST',
    path: str = '',
    target: str | None = None,
    route_path: str | None = None,
    tool_names: list[str] | None = None,
) -> str | None:
    """校验 API Key 权限范围，返回拒绝原因或 None"""
    if scope_mode == 'all':
        return None
    if scope_mode != 'custom':
        return 'API Key 权限范围无效'

    if category == CATEGORY_API:
        # 即使授予通配符，也不能通过管理接口自行签发或扩大密钥权限
        if is_api_key_mutation(method, path):
            return '受限 API Key 不能管理密钥'
        for rule in api_rules or []:
            if rule['method'].upper() in ('*', method) and match_path_pattern(
                rule['path'], path, route_path=route_path
            ):
                return None
        return '接口不在该 API Key 的权限范围内'

    # 兼容直接定义在 /mcp/<服务名> 下的旧接口
    target = target or '/'.join(path.rstrip('/').split('/')[:3])
    rule = next((r for r in mcp_rules or [] if r['target'].rstrip('/') == target), None)
    if rule is None:
        return 'MCP 服务不在该 API Key 的权限范围内'
    if rule.get('all_tools') is True:
        return None
    allowed_tools = set(rule.get('tools') or [])
    if any(name not in allowed_tools for name in tool_names or []):
        return 'MCP 工具不在该 API Key 的权限范围内'
    return None
