from datetime import datetime

from pydantic import ConfigDict, Field, field_validator

from backend.common.enums import StatusType
from backend.common.schema import SchemaBase


class ApiScopeRule(SchemaBase):
    """API 接口权限规则"""

    method: str = Field(description='HTTP 方法（* 表示全部方法）', examples=['GET'])
    path: str = Field(
        description='路径模板（支持 {param} 单段参数与末尾 /** 通配）',
        examples=['/api/v1/sys/user/{pk}'],
    )


class McpScopeRule(SchemaBase):
    """MCP 权限范围规则"""

    target: str = Field(description='MCP 挂载路径', examples=['/mcp/example'])
    all_tools: bool = Field(True, description='是否允许全部工具（False 时仅允许 tools 内的工具调用）')
    tools: list[str] = Field(default_factory=list, description='允许的工具名列表')


class ApiKeySchemaBase(SchemaBase):
    """API Key 基础模型"""

    name: str = Field(description='API Key 名称')
    status: StatusType = Field(description='状态')
    remark: str | None = Field(None, description='备注')
    scope_mode: str = Field('all', pattern='^(all|custom)$', description='范围模式（all全部 custom自定义）')
    api_scope: list[ApiScopeRule] | None = Field(None, description='API 权限范围规则')
    mcp_scope: list[McpScopeRule] | None = Field(None, description='MCP 权限范围规则')


class CreateApiKeyParam(ApiKeySchemaBase):
    """创建 API Key 参数"""

    expire_time: datetime | None = Field(None, description='过期时间（空表示永不过期）')


class UpdateApiKeyParam(ApiKeySchemaBase):
    """更新 API Key 参数"""

    expire_time: datetime | None = Field(None, description='过期时间（空表示永不过期）')


class DeleteApiKeyParam(SchemaBase):
    """删除 API Key 参数"""

    pks: list[int] = Field(description='API Key ID 列表')


class _ApiKeyDetailBase(ApiKeySchemaBase):
    """API Key 详情基类"""

    model_config = ConfigDict(from_attributes=True)

    id: int = Field(description='API Key ID')
    user_id: int = Field(description='用户 ID')
    key: str = Field(description='API Key')
    expire_time: datetime | None = Field(description='过期时间')
    last_used_time: datetime | None = Field(description='最近使用时间')
    call_count: int = Field(description='累计调用次数')
    created_time: datetime = Field(description='创建时间')
    updated_time: datetime | None = Field(description='更新时间')


class CreateApiKeyDetail(_ApiKeyDetailBase):
    """创建 API Key 详情（返回完整 key，仅创建时显示一次）"""


class GetApiKeyDetail(_ApiKeyDetailBase):
    """API Key 列表详情（key 脱敏，用于查询/列表）"""

    @field_validator('key')
    @classmethod
    def validate_key(cls, v: str) -> str:
        return v[:8] + '********' + v[-4:]


class GetApiKeyLogDetail(SchemaBase):
    """API Key 使用日志详情"""

    model_config = ConfigDict(from_attributes=True)

    id: int = Field(description='日志 ID')
    api_key_id: int = Field(description='API Key ID')
    key_name: str = Field(description='API Key 名称快照')
    user_id: int = Field(description='归属用户 ID')
    category: str = Field(description='调用类别（api / internal_mcp）')
    method: str = Field(description='HTTP 方法')
    path: str = Field(description='请求路径')
    tool_name: str | None = Field(description='MCP 工具名')
    status_code: int = Field(description='响应状态码')
    status: int = Field(description='调用结果（0失败/拦截 1成功）')
    msg: str | None = Field(description='拦截原因或错误摘要')
    cost_time: float = Field(description='请求耗时（ms）')
    ip: str | None = Field(description='客户端 IP')
    user_agent: str | None = Field(description='User-Agent')
    created_time: datetime = Field(description='请求时间')


class ApiEndpointOption(SchemaBase):
    """可选 API 端点"""

    method: str = Field(description='HTTP 方法')
    path: str = Field(description='路径模板')
    tag: str = Field(description='所属分组')
    summary: str = Field(description='接口说明')


class McpToolOption(SchemaBase):
    """可选 MCP 工具"""

    name: str = Field(description='工具名')
    description: str = Field('', description='工具描述')


class McpServerOption(SchemaBase):
    """可选 MCP 服务"""

    target: str = Field(description='范围标识（内部为挂载路径）')
    label: str = Field(description='服务名称')
    endpoint: str = Field(description='调用端点路径')
    enabled: bool = Field(True, description='服务是否启用')
    tools: list[McpToolOption] = Field(default_factory=list, description='工具列表')


class GetApiKeyScopeOptions(SchemaBase):
    """API Key 权限范围可选项"""

    apis: list[ApiEndpointOption] = Field(default_factory=list, description='API 端点目录')
    internal_mcps: list[McpServerOption] = Field(default_factory=list, description='MCP 服务列表')
