from datetime import datetime
from typing import Literal

from pydantic import ConfigDict, Field, field_serializer, field_validator

from backend.common.enums import PrimaryKeyType, StatusType
from backend.common.schema import SchemaBase
from backend.core.conf import settings
from backend.utils.timezone import timezone


class ApiKeyQueryParam(SchemaBase):
    """API Key 查询参数"""

    name: str | None = Field(None, description='API Key 名称')
    status: int | None = Field(None, description='状态')


class ApiKeyLogQueryParam(SchemaBase):
    """API Key 使用日志查询参数"""

    api_key_id: int | None = Field(None, description='API Key ID')
    status: int | None = Field(None, description='调用结果（0失败或拦截 1成功）')
    keyword: str | None = Field(None, description='API Key 名称或请求路径的搜索关键字')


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


class ApiKeySchemaBase(SchemaBase):
    """API Key 基础模型"""

    name: str = Field(description='API Key 名称')
    status: StatusType = Field(description='状态')
    remark: str | None = Field(None, description='备注')
    scope_mode: Literal['all', 'custom'] = Field('all', description='范围模式（all 全部 custom 自定义）')
    api_scope: list[ApiScopeRule] | None = Field(None, description='API 权限范围规则')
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
    user_id: int = Field(description='用户 ID')
    key: str = Field(description='脱敏 API Key')
    last_used_time: datetime | None = Field(description='最近使用时间')
    call_count: int = Field(description='累计调用次数')
    created_time: datetime = Field(description='创建时间')
    updated_time: datetime | None = Field(description='更新时间')

    if PrimaryKeyType.snowflake == settings.DATABASE_PK_MODE:
        serialize_user_id = field_serializer('user_id', when_used='json', return_type=str)(SchemaBase.serialize_id)


class CreateApiKeyDetail(GetApiKeyDetail):
    """API Key 创建结果，仅在创建时返回完整密钥"""

    key: str = Field(description='完整 API Key，仅在创建时显示一次')


class CreateApiKeyLogParam(SchemaBase):
    """创建 API Key 使用日志参数"""

    api_key_id: int = Field(description='API Key ID')
    key_name: str = Field(description='API Key 名称快照')
    user_id: int = Field(description='归属用户 ID')
    method: str = Field(description='HTTP 方法')
    path: str = Field(description='请求路径')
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

    if PrimaryKeyType.snowflake == settings.DATABASE_PK_MODE:
        serialize_ids = field_serializer('api_key_id', 'user_id', when_used='json', return_type=str)(
            SchemaBase.serialize_id
        )


class ApiEndpointOption(SchemaBase):
    """可授权的 API 接口"""

    method: str = Field(description='HTTP 方法')
    path: str = Field(description='路径模板')
    tag: str = Field(description='所属分组')
    summary: str = Field(description='接口说明')


class GetApiKeyScopeOptions(SchemaBase):
    """API Key 权限范围可选项"""

    apis: list[ApiEndpointOption] = Field(default_factory=list, description='API 端点目录')
