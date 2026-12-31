"""API Key 权限范围与访问中间件单元测试（在 FBA 工程内运行：pytest backend/plugin/api_key/tests）"""

import json

from typing import Any
from unittest.mock import AsyncMock, patch

from fastapi import FastAPI
from starlette.middleware import Middleware
from starlette.responses import PlainTextResponse
from starlette.testclient import TestClient

from backend.core.conf import settings
from backend.plugin.api_key.middleware.access_middleware import ApiKeyAccessMiddleware
from backend.plugin.api_key.utils.scope import (
    CATEGORY_API,
    CATEGORY_INTERNAL_MCP,
    check_scope,
    extract_tool_names,
    internal_mcp_target,
    match_path_pattern,
)

TOKEN = f"{settings.API_KEY_GENERATE_PREFIX}unit-test-token"
SNAPSHOT: dict[str, Any] = {
    'id': 1,
    'user_id': 7,
    'name': 'unit-test',
    'scope_mode': 'custom',
    'api_scope': [{'method': 'GET', 'path': '/api/v1/items/{pk}'}, {'method': '*', 'path': '/api/v1/reports/**'}],
    'mcp_scope': [
        {'target': '/mcp/demo', 'all_tools': False, 'tools': ['allowed_tool']},
    ],
}


def test_match_path_pattern() -> None:
    assert match_path_pattern('/api/v1/sys/user/{pk}', '/api/v1/sys/user/123')
    assert not match_path_pattern('/api/v1/sys/user/{pk}', '/api/v1/sys/user')
    assert not match_path_pattern('/api/v1/sys/user/{pk}', '/api/v1/sys/user/123/roles')
    assert match_path_pattern('/api/v1/reports/**', '/api/v1/reports')
    assert match_path_pattern('/api/v1/reports/**', '/api/v1/reports/daily/detail')
    assert match_path_pattern('/api/v1/a/*/b', '/api/v1/a/x/b')
    assert not match_path_pattern('/api/v1/a/*/b', '/api/v1/a/x/y/b')


def test_extract_tool_names_and_target() -> None:
    single = json.dumps(
        {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call', 'params': {'name': 'allowed_tool'}}
    ).encode()
    assert extract_tool_names(single) == ['allowed_tool']
    batch = json.dumps(
        [
            {'jsonrpc': '2.0', 'method': 'initialize', 'params': {}},
            {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/call', 'params': {'name': 'other_tool'}},
        ]
    ).encode()
    assert extract_tool_names(batch) == ['other_tool']
    assert extract_tool_names(b'not-json') == []
    assert internal_mcp_target('/mcp/demo/') == '/mcp/demo'
    assert internal_mcp_target('/mcp/demo/messages') == '/mcp/demo'


def test_check_scope() -> None:
    assert check_scope('all', None, None, category=CATEGORY_API, method='DELETE', path='/x') is None

    ok_api = {'category': CATEGORY_API, 'method': 'GET', 'path': '/api/v1/items/1'}
    assert check_scope('custom', SNAPSHOT['api_scope'], [], **ok_api) is None
    assert check_scope('custom', SNAPSHOT['api_scope'], [], **{**ok_api, 'method': 'POST'}) is not None

    mcp_args: dict[str, Any] = {'category': CATEGORY_INTERNAL_MCP, 'path': '/mcp/demo/'}
    assert check_scope('custom', [], SNAPSHOT['mcp_scope'], tool_names=['allowed_tool'], **mcp_args) is None
    assert check_scope('custom', [], SNAPSHOT['mcp_scope'], tool_names=['denied_tool'], **mcp_args) is not None
    # 非 tools/call 协议请求在目标服务范围内放行
    assert check_scope('custom', [], SNAPSHOT['mcp_scope'], tool_names=[], **mcp_args) is None
    # 未授权的内部 MCP 服务拒绝
    assert check_scope('custom', [], SNAPSHOT['mcp_scope'], **{**mcp_args, 'path': '/mcp/other/'}) is not None


def test_access_middleware() -> None:
    app = FastAPI()
    log_mock = AsyncMock()
    app.user_middleware.insert(0, Middleware(ApiKeyAccessMiddleware))

    @app.get('/api/v1/items/{pk}')
    async def get_item(pk: int) -> dict:
        return {'pk': pk}

    @app.post('/mcp/demo/')
    async def fake_mcp(payload: dict[str, Any]) -> PlainTextResponse:
        assert payload['method'] == 'tools/call'
        return PlainTextResponse('mcp-ok', status_code=202)

    mw_module = 'backend.plugin.api_key.middleware.access_middleware'
    with (
        patch(f'{mw_module}.load_api_key_snapshot', AsyncMock(return_value=SNAPSHOT)),
        patch(f'{mw_module}.record_api_key_usage', log_mock),
        TestClient(app) as client,
    ):
        headers = {'Authorization': f'Bearer {TOKEN}'}
        assert client.get('/api/v1/items/5', headers=headers).json() == {'pk': 5}
        denied_api = client.post('/api/v1/items/5', headers=headers)
        assert denied_api.status_code == 403

        ok_mcp = client.post(
            '/mcp/demo/',
            headers=headers,
            json={'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call', 'params': {'name': 'allowed_tool'}},
        )
        assert ok_mcp.status_code == 202
        assert ok_mcp.text == 'mcp-ok'

        denied_tool = client.post(
            '/mcp/demo/',
            headers=headers,
            json={'jsonrpc': '2.0', 'id': 2, 'method': 'tools/call', 'params': {'name': 'denied_tool'}},
        )
        assert denied_tool.status_code == 403
        assert log_mock.call_count == 4

        log_mock.reset_mock()
        assert client.get('/api/v1/items/5').status_code == 200
        log_mock.assert_not_called()
