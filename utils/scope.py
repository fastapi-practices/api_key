import json

from typing import Any

CATEGORY_API = 'api'
CATEGORY_INTERNAL_MCP = 'internal_mcp'


def classify_path(path: str) -> str:
    """按请求路径归类调用类型"""
    if path.startswith('/mcp/'):
        return CATEGORY_INTERNAL_MCP
    return CATEGORY_API


def internal_mcp_target(path: str) -> str:
    """提取 MCP 挂载根路径，如 /mcp/zoom/xxx -> /mcp/zoom"""
    parts = path.strip('/').split('/')
    if len(parts) >= 2 and parts[0] == 'mcp':
        return f'/mcp/{parts[1]}'
    return path.rstrip('/')


def match_path_pattern(pattern: str, path: str) -> bool:
    """逐段匹配路径模板：{param} / * 通配单段，末尾 ** 通配剩余全部段"""
    pattern_parts = [p for p in pattern.strip().split('/') if p]
    path_parts = [p for p in path.split('?')[0].split('/') if p]
    if pattern_parts and pattern_parts[-1] == '**':
        head = pattern_parts[:-1]
        if len(path_parts) < len(head):
            return False
    else:
        if len(pattern_parts) != len(path_parts):
            return False
        head = pattern_parts

    for expected, actual in zip(head, path_parts, strict=False):
        if expected in ('*', '**') or (expected.startswith('{') and expected.endswith('}')):
            continue
        if expected != actual:
            return False
    return True


def match_api_rules(rules: list[dict[str, Any]], method: str, path: str) -> bool:
    """判断 (method, path) 是否命中任一 API 白名单规则"""
    method = method.upper()
    if method == 'HEAD':
        method = 'GET'
    for rule in rules or []:
        rule_method = str(rule.get('method') or '').upper()
        if rule_method not in ('*', method):
            continue
        if match_path_pattern(str(rule.get('path') or ''), path):
            return True
    return False


def extract_tool_names(body: bytes) -> list[str]:
    """从 JSON-RPC 请求体（单个或批量）提取 tools/call 的工具名"""
    if not body:
        return []
    try:
        payload = json.loads(body)
    except Exception:
        return []
    items = payload if isinstance(payload, list) else [payload]
    names: list[str] = []
    for item in items:
        if not isinstance(item, dict) or item.get('method') != 'tools/call':
            continue
        params = item.get('params')
        name = params.get('name') if isinstance(params, dict) else None
        if isinstance(name, str) and name and name not in names:
            names.append(name)
    return names


def check_scope(
    scope_mode: str | None,
    api_rules: list[dict[str, Any]] | None,
    mcp_rules: list[dict[str, Any]] | None,
    *,
    category: str,
    method: str = 'POST',
    path: str = '',
    target: str | None = None,
    tool_names: list[str] | None = None,
) -> str | None:
    """校验调用是否越出 Key 范围；返回 None 表示放行，否则返回拒绝原因"""
    if scope_mode != 'custom':
        return None

    if category == CATEGORY_API:
        if match_api_rules(api_rules or [], method, path):
            return None
        return f'接口不在该 API Key 的权限范围内（{method.upper()} {path}）'

    if target is None:
        target = internal_mcp_target(path)
    target = target.rstrip('/')
    rule = next(
        (r for r in (mcp_rules or []) if str(r.get('target', '')).rstrip('/') == target),
        None,
    )
    if rule is None:
        return f'MCP 服务不在该 API Key 的权限范围内（{target}）'

    if rule.get('all_tools', True):
        return None
    allowed_tools = set(rule.get('tools') or [])
    for name in tool_names or []:
        if name not in allowed_tools:
            return f'MCP 工具不在该 API Key 的权限范围内（{name}）'
    return None
