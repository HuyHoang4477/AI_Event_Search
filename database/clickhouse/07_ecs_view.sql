-- SINH TỰ ĐỘNG từ app/data/ecs.py — đừng sửa tay. Sửa ecs.py rồi chạy:
--   python -m app.data.ecs --sql --out database/clickhouse/07_ecs_view.sql
--
-- Truy vấn bằng tên trường ECS (Elastic Common Schema 8.11.0):
--   SELECT `source.ip`, count() FROM soc.ecs_events
--   WHERE `event.category` = 'authentication' AND `event.outcome` = 'failure'
--   GROUP BY `source.ip` ORDER BY count() DESC
--
-- View thường, SQL SECURITY INVOKER (mặc định): ROW POLICY của từng khách
-- hàng trên soc_unified_events vẫn áp dụng. KHÔNG đổi sang DEFINER — DEFINER
-- vô hiệu hoá row policy (đã kiểm chứng, xem 05_grants.sql).

CREATE OR REPLACE VIEW soc.ecs_events AS
SELECT
    timestamp AS `@timestamp`,
    event_end AS `event.end`,
    event_id AS `event.id`,
    nullIf(if(event_kind = 'flow', 'event', event_kind), '') AS `event.kind`,
    nullIf(event_category, '') AS `event.category`,
    nullIf(event_action, '') AS `event.action`,
    nullIf(event_outcome, '') AS `event.outcome`,
    nullIf(event_code, '') AS `event.code`,
    source_system AS `event.dataset`,
    nullIf(auth_failure_reason, '') AS `event.reason`,
    ingested_at AS `event.ingested`,
    if(network_duration IS NULL, NULL, toInt64(network_duration * 1e9)) AS `event.duration`,
    tenant_id AS `organization.id`,
    '8.11.0' AS `ecs.version`,
    nullIf(observer_vendor, '') AS `observer.vendor`,
    nullIf(observer_product, '') AS `observer.product`,
    nullIf(observer_type, '') AS `observer.type`,
    nullIf(observer_host, '') AS `observer.hostname`,
    nullIf(agent_id, '') AS `agent.id`,
    nullIf(source_address, '') AS `source.ip`,
    source_port AS `source.port`,
    source_bytes AS `source.bytes`,
    source_packets AS `source.packets`,
    nullIf(enrich_geo_country_iso, '') AS `source.geo.country_iso_code`,
    nullIf(destination_address, '') AS `destination.ip`,
    destination_port AS `destination.port`,
    destination_bytes AS `destination.bytes`,
    destination_packets AS `destination.packets`,
    nullIf(network_transport, '') AS `network.transport`,
    nullIf(network_protocol, '') AS `network.protocol`,
    nullIf(network_direction, '') AS `network.direction`,
    nullIf(dns_question_name, '') AS `dns.question.name`,
    nullIf(tls_server_name, '') AS `tls.client.server_name`,
    nullIf(host_name, '') AS `host.name`,
    nullIf(user_name, '') AS `user.name`,
    nullIf(user_domain, '') AS `user.domain`,
    nullIf(user_target_name, '') AS `user.target.name`,
    nullIf(process_name, '') AS `process.name`,
    nullIf(process_command_line, '') AS `process.command_line`,
    process_pid AS `process.pid`,
    nullIf(process_parent_name, '') AS `process.parent.name`,
    process_parent_pid AS `process.parent.pid`,
    nullIf(file_path, '') AS `file.path`,
    nullIf(file_hash_sha256, '') AS `file.hash.sha256`,
    nullIf(registry_path, '') AS `registry.path`,
    nullIf(cloud_account_id, '') AS `cloud.account.id`,
    nullIf(cloud_region, '') AS `cloud.region`,
    nullIf(http_method, '') AS `http.request.method`,
    http_response_status_code AS `http.response.status_code`,
    nullIf(url_path, '') AS `url.original`,
    nullIf(url_domain, '') AS `url.domain`,
    nullIf(url_query, '') AS `url.query`,
    nullIf(user_agent, '') AS `user_agent.original`,
    nullIf(rule_name, '') AS `rule.name`,
    nullIf(message, '') AS `message`,
    extra_fields AS `labels`,
    arrayFilter(x -> x != '', [source_address, destination_address]) AS `related.ip`,
    arrayFilter(x -> x != '', [user_name, user_target_name]) AS `related.user`,
    arrayFilter(x -> x != '', [host_name, observer_host]) AS `related.hosts`,
    arrayFilter(x -> x != '', [file_hash_sha256]) AS `related.hash`,
    nullIf(logon_type, '') AS `soc.logon_type`,
    nullIf(auth_package, '') AS `soc.auth_package`,
    nullIf(network_connection_state, '') AS `soc.connection_state`,
    nullIf(rule_severity, '') AS `soc.rule_severity`,
    source_ip AS `soc.source_ip_typed`,
    destination_ip AS `soc.destination_ip_typed`
FROM soc.soc_unified_events;

-- Con người (analyst) truy vấn bằng tên ECS. AI vẫn dùng bộ cột nội bộ có
-- danh mục + guardrail, nên KHÔNG cấp cho tenant_ai_role.
GRANT SELECT ON soc.ecs_events TO tenant_explorer_role;
