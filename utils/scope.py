from fastapi import FastAPI
from fastapi.routing import iter_route_contexts


def resolve_api_template(app: FastAPI, method: str, path: str) -> str | None:
    """
    获取请求匹配的接口路径模板

    :param app: FastAPI 应用
    :param method: HTTP 请求方法
    :param path: 请求路径
    :return:
    """
    for route in iter_route_contexts(app.routes):
        if method in (getattr(route, 'methods', None) or ()) and route.path_regex.match(path):
            return route.path_format
    return None


def match_path_pattern(pattern: str, path: str, *, route_path: str | None = None) -> bool:
    """
    判断请求路径是否匹配 API Key 的授权规则

    :param pattern: 授权路径模板，支持路径参数、单段通配符 ``*`` 和末尾通配符 ``**``
    :param path: 请求路径
    :param route_path: 实际命中的路由模板，用于区分路径参数和同级静态路径
    :return:
    """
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
