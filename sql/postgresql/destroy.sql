delete from sys_role_menu as link using sys_menu as menu
where link.menu_id = menu.id and menu.name in ('PluginApiKey', 'AddApiKey', 'EditApiKey', 'DeleteApiKey');

delete from sys_menu where name in ('AddApiKey', 'EditApiKey', 'DeleteApiKey');

delete from sys_menu where name = 'PluginApiKey';

drop table if exists sys_api_key_log;
drop table if exists sys_api_key;

select setval(pg_get_serial_sequence('sys_menu', 'id'), coalesce(max(id), 0) + 1, false) from sys_menu where id > 0;
