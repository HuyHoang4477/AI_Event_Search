-- Dữ liệu mẫu tái hiện đúng câu chuyện ở mục 1 của kế hoạch.
--
-- Công ty acme, đêm 07/03/2026, IP 203.0.113.45 thực hiện chuỗi 3 giai đoạn:
--   03:05  rà quét 412 đường dẫn web, 389 trả về 404          -> T1046
--   03:12  87 lần đăng nhập SSH thất bại, toàn bộ vào jhall   -> T1110
--   03:14  1 lần đăng nhập THÀNH CÔNG tài khoản jhall         -> T1078
--
-- Kèm dữ liệu của khách hàng globex để kiểm tra cách ly, và dữ liệu lành tính
-- của acme để bảng đếm sẵn không chỉ toàn tấn công.
--
-- Chạy: clickhouse-client --multiquery < tests/fixtures/demo_attack.sql

TRUNCATE TABLE IF EXISTS soc.soc_unified_events;
TRUNCATE TABLE IF EXISTS soc.gold_scan_1m;
TRUNCATE TABLE IF EXISTS soc.gold_auth_1m;
TRUNCATE TABLE IF EXISTS soc.gold_session_1m;

-- ── Giai đoạn 1: rà quét web (T1046) ─────────────────────────────────
-- 412 request tới 412 đường dẫn khác nhau trong ~2 phút, 389 trả về 404.
-- User-Agent để lộ công cụ quét.
INSERT INTO soc.soc_unified_events
    (timestamp, event_id, tenant_id, source_system, event_kind, event_category,
     event_action, event_outcome, host_name, source_ip, source_port,
     destination_ip, destination_port, network_protocol, http_method,
     http_response_status_code, url_path, user_agent, observer_product,
     observer_type, source_bytes, destination_bytes, message)
SELECT
    toDateTime64('2026-03-07 03:05:00', 3, 'UTC') + toIntervalMillisecond(number * 300),
    'scan-' || toString(number),
    'acme', 'apache_access', 'event', 'web',
    'http_request', if(number < 389, 'failure', 'success'),
    'web-01', toIPv4('203.0.113.45'), toUInt16(40000 + number % 20000),
    toIPv4('10.0.0.10'), 80, 'http', 'GET',
    if(number < 389, 404, 200),
    '/wp-content/' || toString(number) || '.php',
    'WPScan v3.8.20', 'Apache', 'webserver',
    180, if(number < 389, 209, 4021),
    'GET /wp-content/' || toString(number) || '.php HTTP/1.1'
FROM numbers(412);

-- ── Giai đoạn 2: dò mật khẩu SSH (T1110) ─────────────────────────────
-- 87 lần thất bại trên MỘT tài khoản (jhall) -> dò mật khẩu thường,
-- không phải rải mật khẩu. Hai lần đầu là "invalid user", còn lại sai mật khẩu.
INSERT INTO soc.soc_unified_events
    (timestamp, event_id, tenant_id, source_system, event_kind, event_category,
     event_action, event_outcome, host_name, user_name, logon_type,
     auth_failure_reason, auth_package, source_ip, source_port,
     destination_ip, destination_port, network_protocol,
     observer_product, observer_type, message)
SELECT
    toDateTime64('2026-03-07 03:12:41', 3, 'UTC') + toIntervalSecond(number * 2),
    'bf-' || toString(number),
    'acme', 'sshd_auth', 'event', 'authentication',
    'logon', 'failure',
    'mail', 'jhall', 'ssh',
    if(number < 2, 'unknown_user', 'bad_password'), 'password',
    toIPv4('203.0.113.45'), toUInt16(41928 + number * 2),
    toIPv4('10.0.0.20'), 22, 'ssh',
    'sshd', 'endpoint',
    'Failed password for jhall from 203.0.113.45 port ' ||
        toString(41928 + number * 2) || ' ssh2'
FROM numbers(87);

-- ── Giai đoạn 3: đăng nhập THÀNH CÔNG (T1078) ────────────────────────
INSERT INTO soc.soc_unified_events
    (timestamp, event_id, tenant_id, source_system, event_kind, event_category,
     event_action, event_outcome, host_name, user_name, logon_type, auth_package,
     source_ip, source_port, destination_ip, destination_port, network_protocol,
     observer_product, observer_type, message)
VALUES
    ('2026-03-07 03:14:02.000', 'success-1', 'acme', 'sshd_auth', 'event',
     'authentication', 'logon', 'success', 'mail', 'jhall', 'ssh', 'password',
     '203.0.113.45', 42104, '10.0.0.20', 22, 'ssh', 'sshd', 'endpoint',
     'Accepted password for jhall from 203.0.113.45 port 42104 ssh2');

-- ── Nhiễu lành tính của acme: nhân viên đăng nhập bình thường ────────
INSERT INTO soc.soc_unified_events
    (timestamp, event_id, tenant_id, source_system, event_kind, event_category,
     event_action, event_outcome, host_name, user_name, logon_type, auth_package,
     source_ip, source_port, destination_ip, destination_port, network_protocol,
     observer_product, observer_type, message)
SELECT
    toDateTime64('2026-03-07 08:00:00', 3, 'UTC') + toIntervalMinute(number * 7),
    'ok-' || toString(number),
    'acme', 'sshd_auth', 'event', 'authentication',
    'logon', 'success', 'mail',
    ['alice', 'bob', 'carol'][(number % 3) + 1], 'ssh', 'publickey',
    toIPv4('10.0.0.' || toString(100 + number % 20)), toUInt16(50000 + number),
    toIPv4('10.0.0.20'), 22, 'ssh', 'sshd', 'endpoint',
    'Accepted publickey for user from internal network'
FROM numbers(40);

-- ── Khách hàng globex: dữ liệu riêng, để kiểm tra cách ly ────────────
INSERT INTO soc.soc_unified_events
    (timestamp, event_id, tenant_id, source_system, event_kind, event_category,
     event_action, event_outcome, host_name, user_name, user_domain, logon_type,
     auth_failure_reason, auth_package, source_ip, source_port,
     destination_ip, destination_port, event_code,
     observer_product, observer_type, message)
SELECT
    toDateTime64('2026-03-07 09:00:00', 3, 'UTC') + toIntervalSecond(number * 5),
    'gx-' || toString(number),
    'globex', 'winsec_logon', 'event', 'authentication',
    'logon', 'failure',
    'DC-01', 'administrator', 'GLOBEX', '3',
    'bad_password', 'NTLM',
    toIPv4('198.51.100.8'), toUInt16(53412 + number),
    toIPv4('172.16.0.5'), 445, '4625',
    'Windows Security', 'endpoint',
    'An account failed to log on. Account Name: administrator'
FROM numbers(24);
