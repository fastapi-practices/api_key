-- API Key 插件增量升级脚本（PostgreSQL）：权限范围与使用日志
-- 适用场景：已安装旧版 sys_api_key 表的存量库升级到支持权限范围/使用日志的版本。
-- 全新安装无需执行：ORM create_all 会自动创建含新列的表和 sys_api_key_log 表。
-- 幂等：可重复执行。

do $$
begin
    alter table sys_api_key add column if not exists scope_mode varchar(16) not null default 'all';
    alter table sys_api_key add column if not exists api_scope json;
    alter table sys_api_key add column if not exists mcp_scope json;
    alter table sys_api_key add column if not exists last_used_time timestamp with time zone;
    alter table sys_api_key add column if not exists call_count bigint not null default 0;
end $$;
