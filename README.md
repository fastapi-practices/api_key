# API Key

用户自定义 API Key 管理，支持生成、管理和使用 API Key 进行接口认证

- API Key 使用 `Authorization: Bearer <api_key>` 传递
- 认证成功后继承所属用户权限（原有菜单/按钮 RBAC 与角色数据权限继续生效）
- 可通过专用 API 用户和角色限制访问范围，也可直接在单把 Key 上配置白名单范围（只收窄、不放大）
- 支持 API 接口范围（HTTP 方法 + 路径模板）与内部 MCP 范围（挂载路径 + 工具级 `tools/call` 白名单）
- 支持使用日志记录（接口/内部 MCP 分类、路径、工具名、状态码、拦截原因、耗时、IP）与调用次数 / 最近使用时间统计

> [!WARNING]
> 自 0.0.6 版本起不再支持 MySQL 数据库，仅支持 PostgreSQL

## 插件类型

- 扩展级插件
- 扩展目标：`admin`

## 配置说明

插件目录下 `plugin.toml` 的 `[settings]` 中包含以下内容：

```toml
[settings]
API_KEY_GENERATE_PREFIX = 'fba-'
```

## 配置项说明

- `API_KEY_GENERATE_PREFIX`：控制生成 API Key 时使用的前缀

## 使用方式

1. 安装并启用插件后，重启后端服务
2. 在后台为指定用户创建 API Key
3. 请求接口时使用 `Authorization: Bearer <api_key>`
4. 自 fba v1.13.3 起，插件安装后会自动应用；旧版本需在 `backend/core/registrar.py` 中将 `JwtAuthMiddleware` 替换为
   `JwtApiKeyAuthMiddleware`
5. 如需限制 API Key 权限，可创建专用角色和 API 用户再签发 Key；也可在「API Key 管理」中将权限范围设为「自定义白名单」，
   直接勾选可调用的 API 端点与内部 MCP 工具。存量 Key 默认为「不限制（全部放行）」，行为不变

## 权限范围说明

- `scope_mode`：`all`（默认，全部放行）或 `custom`（仅允许 `api_scope` / `mcp_scope` 中的白名单）。
- `api_scope`：`[{ "method": "GET", "path": "/api/v1/sys/user/{pk}" }]`；`method` 支持 `*`，`path` 支持 `{param}` 单段参数与末尾 `/**` 通配。
- `mcp_scope`：`[{ "target": "/mcp/example", "all_tools": true, "tools": [] }]`；
  开启具体服务后，`initialize` / `tools/list` 等协议方法放行以保证客户端完成初始化，`tools/call` 按 `all_tools` / `tools` 强制校验。
- 范围选项接口 `GET /api/v1/sys/api-keys/scope-options` 从 OpenAPI 生成 API 目录，并自动发现挂载在 `/mcp/*` 下的 FastMCP 服务及其工具；
  无法自动读取工具清单的服务可在界面手动输入允许的工具名。
- 使用日志接口 `GET /api/v1/sys/api-keys/logs`：超级管理员可查看全部日志，普通用户仅能查看本人 Key 的日志。

### 存量库升级

全新安装由 ORM `create_all` 自动建表/补列；已部署的旧版数据库请执行：

```bash
psql "$DATABASE_URL" -f backend/plugin/api_key/sql/postgresql/20261231_01_scope_and_log.sql
```

执行后重启后端服务即可（新表 `sys_api_key_log` 会在启动 `create_tables` 时自动创建）。

## 卸载说明

- 卸载插件后，建议删除已签发的 API Key 数据
- 如外部系统仍在使用 API Key 调用接口，请同步清理对应配置

## 联系方式

- 作者：`wu-clan`
- 反馈方式：提交 Issue 或 PR
