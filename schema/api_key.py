from datetime import datetime
from typing import Annotated, Literal

from pydantic import ConfigDict, Field, PlainSerializer, field_validator

from backend.common.enums import PrimaryKeyType, StatusType
from backend.common.schema import SchemaBase
from backend.core.conf import settings
from backend.utils.timezone import timezone

ApiKeyCategory = Literal['api', 'internal_mcp']

# 雪花 ID 在 JSON 中以字符串返回，避免前端丢失整数精度
if PrimaryKeyType.snowflake == settings.DATABASE_PK_MODE:
    RelatedId = Annotated[int, PlainSerializer(str, return_type=str, when_used='json')]
else:
    RelatedId = int


class ApiKeyQueryParam(SchemaBase):
    """API Key 查询参数"""

    name: str | None = Field(None, description='API Key 名称')
    status: int | None = Field(None, description='状态')


class ApiKeyLogQueryParam(SchemaBase):
    """API Key 使用日志查询参数"""

    api_key_id: int | None = Field(None, description='API Key ID')
    category: str | None = Field(None, description='调用类别')
    status: int | None = Field(None, description='调用结果（0失败或拦截 1成功）')
    keyword: str | None = Field(None, description='名称、路径或工具名关键字')


class ApiScopeRule(SchemaBase):
    """API 接口权限规则"""

    method: str = Field(description='HTTP 方法（* 表示全部方法）')
    path: str = Field(description='路径模板（支持 {param} 单段参数与末尾 /** 通配）')

    @field_validator('path')
    @classmethod
    def validate_path(cls, value: str) -> str:
        """
        校验 API 接口的授权路径

        :param value: 接口路径模板
        :return:
        """
        if not value.startswith('/') or '?' in value or '#' in value:
            raise ValueError('接口路径必须以 / 开头且不能包含查询参数或片段')
        return value


class McpScopeRule(SchemaBase):
    """MCP 权限范围规则"""

    target: str = Field(description='MCP 服务路径')
    all_tools: bool = Field(False, description='是否允许全部工具')
    tools: list[str] = Field(default_factory=list, description='允许的工具名列表')

    @field_validator('target')
    @classmethod
    def normalize_target(cls, value: str) -> str:
        """
        校验 MCP 服务路径并移除末尾的斜杠

        :param value: MCP 服务路径
        :return:
        """
        if not value.startswith('/') or value == '/' or '//' in value or '?' in value or '#' in value:
            raise ValueError('MCP 服务路径必须以 / 开头且不能包含空路径段、查询参数或片段')
        return value.removesuffix('/')


class ApiKeySchemaBase(SchemaBase):
    """API Key 基础模型"""

    name: str = Field(description='API Key 名称')
    status: StatusType = Field(description='状态')
    remark: str | None = Field(None, description='备注')
    scope_mode: Literal['all', 'custom'] = Field('all', description='范围模式（all 全部 custom 自定义）')
    api_scope: list[ApiScopeRule] | None = Field(None, description='API 权限范围规则')
    mcp_scope: list[McpScopeRule] | None = Field(None, description='MCP 权限范围规则')
    expire_time: datetime | None = Field(None, description='过期时间（空表示永不过期）')

    @field_validator('expire_time')
    @classmethod
    def normalize_expire_time(cls, value: datetime | None) -> datetime | None:
        """
        为不含时区的过期时间设置项目时区

        :param value: API Key 过期时间
        :return:
        """
        if value is not None and value.tzinfo is None:
            return value.replace(tzinfo=timezone.tz_info)
        return value


class CreateApiKeyParam(ApiKeySchemaBase):
    """创建 API Key 参数"""


class UpdateApiKeyParam(ApiKeySchemaBase):
    """更新 API Key 参数"""


class DeleteApiKeyParam(SchemaBase):
    """删除 API Key 参数"""

    pks: list[int] = Field(description='API Key ID 列表')


class GetApiKeyDetail(ApiKeySchemaBase):
    """API Key 详情"""

    model_config = ConfigDict(from_attributes=True)

    id: int = Field(description='API Key ID')
    user_id: RelatedId = Field(description='用户 ID')
    key: str = Field(description='脱敏 API Key')
    last_used_time: datetime | None = Field(description='最近使用时间')
    call_count: int = Field(description='累计调用次数')
    created_time: datetime = Field(description='创建时间')
    updated_time: datetime | None = Field(description='更新时间')


class CreateApiKeyDetail(GetApiKeyDetail):
    """API Key 创建结果，仅在创建时返回完整密钥"""

    key: str = Field(description='完整 API Key，仅在创建时显示一次')


class CreateApiKeyLogParam(SchemaBase):
    """创建 API Key 使用日志参数"""

    api_key_id: RelatedId = Field(description='API Key ID')
    key_name: str = Field(description='API Key 名称快照')
    user_id: RelatedId = Field(description='归属用户 ID')
    category: ApiKeyCategory = Field(description='调用类别')
    method: str = Field(description='HTTP 方法')
    path: str = Field(description='请求路径')
    tool_name: str | None = Field(description='MCP 工具名')
    status_code: int = Field(description='响应状态码')
    status: StatusType = Field(description='调用结果（0失败或拦截 1成功）')
    msg: str | None = Field(description='拦截原因或错误摘要')
    cost_time: float = Field(description='请求耗时（ms）')
    ip: str | None = Field(description='客户端 IP')
    user_agent: str | None = Field(description='User-Agent')


class GetApiKeyLogDetail(CreateApiKeyLogParam):
    """API Key 使用日志详情"""

    model_config = ConfigDict(from_attributes=True)

    id: int = Field(description='日志 ID')
    created_time: datetime = Field(description='请求时间')


class ApiEndpointOption(SchemaBase):
    """可授权的 API 接口"""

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
