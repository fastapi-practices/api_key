-- 停止旧版服务后执行，保留现有密钥及其权限，包含已逻辑删除的记录
do $$
declare
    last_id bigint;
begin
    alter table sys_api_key
        add column if not exists scope_mode varchar(16) not null default 'all',
        add column if not exists api_scope jsonb,
        add column if not exists last_used_time timestamptz,
        add column if not exists call_count bigint not null default 0;

    -- 兼容已经使用过 JSON 列的版本
    alter table sys_api_key alter column scope_mode set default 'all';
    if exists (
        select 1 from pg_attribute
        where attrelid = 'sys_api_key'::regclass and attname = 'api_scope'
          and atttypid = 'json'::regtype and not attisdropped
    ) then
        alter table sys_api_key alter column api_scope type jsonb using api_scope::jsonb;
    end if;

    -- 试用版的日志表要求填写调用类别，保留旧记录并允许新版省略该列
    if exists (
        select 1 from pg_attribute
        where attrelid = to_regclass('sys_api_key_log') and attname = 'category'
          and attnotnull and not atthasdef and not attisdropped
    ) then
        alter table sys_api_key_log alter column category set default 'api';
    end if;

    -- 原唯一约束随列重命名继续约束摘要，展示值允许重复
    if not exists (
        select 1 from pg_attribute
        where attrelid = 'sys_api_key'::regclass and attname = 'key_hash' and not attisdropped
    ) then
        alter table sys_api_key rename column key to key_hash;
        alter table sys_api_key add column key varchar(64);
        loop
            with batch as (
                select id from sys_api_key
                where key is null and (last_id is null or id > last_id)
                order by id limit 500
            ), changed as (
                update sys_api_key as k
                set key = left(k.key_hash, 8) || '********' || right(k.key_hash, 4),
                    key_hash = encode(sha256(convert_to(k.key_hash, 'UTF8')), 'hex')
                from batch where k.id = batch.id
                returning k.id
            )
            select max(id) into last_id from changed;
            exit when last_id is null;
        end loop;
        alter table sys_api_key alter column key set not null;
    end if;
end $$;
