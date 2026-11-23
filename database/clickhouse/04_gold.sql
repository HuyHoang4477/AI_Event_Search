-- Tầng TỔNG HỢP: đếm sẵn theo từng phút (mục 3.4 của kế hoạch).
--
-- Mỗi kịch bản MITRE một bảng, mỗi bảng đi kèm:
--   gold_*  AggregatingMergeTree  — nơi lưu trạng thái tổng hợp
--   mv_*    MATERIALIZED VIEW     — cái bẫy: cứ có dòng mới là tự cộng vào
--   v_*     VIEW thường           — che các hàm -Merge
--
-- AI chỉ được cấp quyền trên v_* (VIEW thường), nên nó không bao giờ cần biết
-- uniqMerge/sumMerge tồn tại. Đó là một thắng lợi đáng kể cho độ chính xác
-- text-to-SQL: mô hình chỉ thấy các cột số bình thường.
--
-- LƯU Ý QUAN TRỌNG: MATERIALIZED VIEW là cái bẫy bắt dữ liệu MỚI đổ vào. Nó
-- KHÔNG nhìn thấy dữ liệu đã có sẵn trong bảng. Phải tạo hết view TRƯỚC lần nạp
-- đầu tiên. Nếu lỡ nạp trước, chạy bù bằng:
--   INSERT INTO soc.gold_X SELECT <thân câu của MV> FROM soc.soc_unified_events;

-- ══════════════════════════════════════════════════════════════════════
-- VE QUYEN TREN VIEW — mot cai bay da vap phai, ghi lai de khong tai pham
-- ══════════════════════════════════════════════════════════════════════
-- VIEW thuong cua ClickHouse duoc khai trien TAI CHO, nen tai khoan truy van
-- van can quyen SELECT tren bang gold_* ben duoi. Y dinh ban dau la "AI chi
-- thay v_*, khong thay gold_*" -> da thu dung SQL SECURITY DEFINER.
--
-- KHONG DUOC DUNG DEFINER O DAY. Da kiem chung tren ClickHouse 26.8.6: view
-- chay bang quyen nguoi tao thi no vo hieu hoa luon ROW POLICY, va khach hang
-- acme doc duoc du lieu cua globex. Cach ly khach hang la ranh gioi bao mat
-- cung; "AI khong thay bang gold_*" chi la tien loi. Uu tien cai thu nhat.
--
-- Cach lam dung (xem 05_grants.sql):
--   - view de mac dinh SQL SECURITY INVOKER
--   - cap SELECT tren CA gold_* lan v_* cho tenant_ai_role
--   - dat ROW POLICY tren gold_* (khong phai tren v_*)
-- AI co the SELECT thang gold_*, nhung cac cot do la AggregateFunction nen
-- khong doc duoc neu khong goi ham -Merge, ma cach ly thi van nguyen ven.

-- ══════════════════════════════════════════════════════════════════════
-- BAY THU HAI DA VAP PHAI: bi danh che ten cot goc
-- ══════════════════════════════════════════════════════════════════════
-- Viet `assumeNotNull(source_ip) AS source_ip` roi loc `WHERE source_ip IS
-- NOT NULL` thi menh de loc VO TAC DUNG: ClickHouse phan giai `source_ip`
-- trong WHERE thanh BI DANH vua dat, ma bi danh do khong bao gio NULL.
--
-- Hau qua: moi ban ghi khong co IP nguon (vi du dang nhap Windows tai cho,
-- logon_type 2) deu lot vao bang dem san voi source_ip = 0.0.0.0 — dung cai
-- loi da phe binh o services/ingestion/sysmon_loader.py, chi khac la lan nay
-- no den tu SQL chu khong phai Python.
--
-- Cach sua: viet ro ten bang trong WHERE -> soc_unified_events.source_ip.
-- Da kiem chung: 18 ban ghi (sai) so voi 16 ban ghi (dung).

-- B12: source_ip là IPv6 (chứa cả IPv4 dạng ::ffff:a.b.c.d). View v_* đưa ra
-- chữ và bỏ tiền tố ::ffff:, nên AI / dashboard vẫn thấy "10.0.0.5" như cũ.
-- Nâng cấp CSDL đang chạy: 08_ip_v6.sql.

-- ══════════════════════════════════════════════════════════════════════
-- T1046 — Network Service Discovery (rà quét cổng / rà quét đường dẫn web)
-- ══════════════════════════════════════════════════════════════════════
CREATE TABLE IF NOT EXISTS soc.gold_scan_1m
(
    bucket             DateTime('UTC'),
    tenant_id          LowCardinality(String),
    source_system      LowCardinality(String),
    source_ip          IPv6,

    distinct_dst_ports AggregateFunction(uniq, UInt16),
    distinct_dst_hosts AggregateFunction(uniq, IPv6),
    distinct_url_paths AggregateFunction(uniq, String),
    event_count        AggregateFunction(count),
    -- Chữ ký phân biệt máy quét với client thật: máy quét gõ cửa nhiều lần và
    -- không được trả lời; client thật nhận được byte về.
    unanswered         AggregateFunction(sum, UInt64),
    http_404_count     AggregateFunction(sum, UInt64),
    total_src_bytes    AggregateFunction(sum, UInt64),
    avg_src_bytes      AggregateFunction(avg, Float64)
)
ENGINE = AggregatingMergeTree
PARTITION BY (tenant_id, source_system, toYYYYMM(bucket))
ORDER BY (tenant_id, source_system, bucket, source_ip);

CREATE MATERIALIZED VIEW IF NOT EXISTS soc.mv_scan_1m TO soc.gold_scan_1m AS
SELECT
    toStartOfMinute(timestamp)                      AS bucket,
    tenant_id,
    source_system,
    assumeNotNull(source_ip)                        AS source_ip,

    uniqStateIf(assumeNotNull(destination_port),
                destination_port IS NOT NULL)       AS distinct_dst_ports,
    uniqStateIf(assumeNotNull(destination_ip),
                destination_ip IS NOT NULL)         AS distinct_dst_hosts,
    uniqStateIf(url_path, url_path != '')           AS distinct_url_paths,
    countState()                                    AS event_count,
    -- "Gõ cửa không ai trả lời" — chữ ký rà quét mạnh nhất. Mỗi loại nguồn
    -- diễn đạt nó bằng một từ vựng khác nhau, nên phải gom cả ba:
    --   Zeek       : conn_state S0 / REJ / RSTO
    --   Tường lửa  : event_outcome = 'failure' (gói tin bị chặn)
    --   Netflow    : destination_bytes = 0 (không có byte trả về)
    -- Thiếu vế thứ hai thì log tường lửa nạp vào sẽ cho unanswered = 0 và
    -- kịch bản T1046 không kích hoạt — đã vấp phải khi nạp pfSense.
    sumState(toUInt64(
        network_connection_state IN ('S0', 'REJ', 'RSTO')
        OR (event_category = 'network' AND event_outcome = 'failure')
        OR ifNull(destination_bytes, 1) = 0))       AS unanswered,
    sumState(toUInt64(ifNull(http_response_status_code, 0) = 404)) AS http_404_count,
    sumState(toUInt64(ifNull(source_bytes, 0)))     AS total_src_bytes,
    avgState(toFloat64(ifNull(source_bytes, 0)))    AS avg_src_bytes
FROM soc.soc_unified_events
WHERE soc_unified_events.source_ip IS NOT NULL
  AND event_category IN ('network', 'web')
GROUP BY bucket, tenant_id, source_system, source_ip;

CREATE VIEW IF NOT EXISTS soc.v_scan_1m AS
SELECT
    bucket, tenant_id, source_system,
    replaceRegexpOne(toString(source_ip), '^::ffff:', '') AS source_ip,
    uniqMerge(distinct_dst_ports)     AS distinct_dst_ports,
    uniqMerge(distinct_dst_hosts)     AS distinct_dst_hosts,
    uniqMerge(distinct_url_paths)     AS distinct_url_paths,
    countMerge(event_count)           AS event_count,
    sumMerge(unanswered)              AS unanswered,
    sumMerge(http_404_count)          AS http_404_count,
    sumMerge(total_src_bytes)         AS total_src_bytes,
    round(avgMerge(avg_src_bytes), 1) AS avg_src_bytes
FROM soc.gold_scan_1m
GROUP BY bucket, tenant_id, source_system, source_ip;

-- ══════════════════════════════════════════════════════════════════════
-- T1110 Brute Force  +  T1078 Valid Accounts — một bảng, vì chúng là một chuỗi
-- ══════════════════════════════════════════════════════════════════════
-- Đọc bảng này ra cả ba kết luận:
--   failures cao, distinct_users = 1                     -> T1110 dò mật khẩu thường
--   failures cao, distinct_users lớn, nhiều unknown_user -> T1110.003 rải mật khẩu
--   successes > 0 ngay sau chuỗi failures cùng (ip,host) -> T1078 tài khoản bị chiếm
--
-- PHẠM VI: chỉ tính xác thực TỪ XA (source_ip IS NOT NULL). Đăng nhập tại chỗ
-- (Windows logon_type 2) không có IP nguồn nên không vào bảng này — vẫn còn
-- nguyên trong bảng chính. Cả ba kịch bản của đề tài đều là tấn công từ xa.
CREATE TABLE IF NOT EXISTS soc.gold_auth_1m
(
    bucket                DateTime('UTC'),
    tenant_id             LowCardinality(String),
    source_system         LowCardinality(String),
    source_ip             IPv6,
    host_name             LowCardinality(String),
    service               LowCardinality(String),

    attempts              AggregateFunction(count),
    failures              AggregateFunction(sum, UInt64),
    successes             AggregateFunction(sum, UInt64),
    distinct_users        AggregateFunction(uniq, String),
    -- Giữ được TÊN tài khoản. Đây là tập distinct trong một bucket, tức dữ liệu
    -- đã tổng hợp chứ không phải dòng log thô — không vi phạm ranh giới bảo mật,
    -- mà lại là bằng chứng Security Agent cần để nêu đích danh tài khoản nào.
    failed_users          AggregateFunction(groupUniqArray(20), String),
    success_users         AggregateFunction(groupUniqArray(20), String),
    unknown_user_failures AggregateFunction(sum, UInt64),
    bad_password_failures AggregateFunction(sum, UInt64),
    distinct_src_ports    AggregateFunction(uniq, UInt16)
)
ENGINE = AggregatingMergeTree
PARTITION BY (tenant_id, source_system, toYYYYMM(bucket))
ORDER BY (tenant_id, source_system, bucket, host_name, source_ip, service);

CREATE MATERIALIZED VIEW IF NOT EXISTS soc.mv_auth_1m TO soc.gold_auth_1m AS
SELECT
    toStartOfMinute(timestamp)               AS bucket,
    tenant_id,
    source_system,
    assumeNotNull(source_ip)                 AS source_ip,
    host_name,
    -- Truoc day cho dictGetOrDefault('soc.port_service_dict', ...) lam du phong.
    -- BO, vi hai ly do da vap phai khi kiem chung:
    --   1) dictionary nguon CLICKHOUSE ket noi bang tai khoan `default`, ma
    --      docker-compose dat CLICKHOUSE_USER=soc_admin nen `default` bi vo hieu
    --      hoa -> MOI cau INSERT vao bang chinh deu hong ("Authentication failed")
    --   2) tao them phu thuoc thu tu giua cac file migration
    -- Quy tac anh xa YAML luon dat network_protocol (sshd -> ssh, winsec -> smb),
    -- nen du phong nay khong can thiet. Bang soc.port_service van giu lai, nhung
    -- chi de dua vao prompt cua Data Agent.
    network_protocol AS service,

    countState()                                          AS attempts,
    sumState(toUInt64(event_outcome = 'failure'))         AS failures,
    sumState(toUInt64(event_outcome = 'success'))         AS successes,
    uniqStateIf(user_name, user_name != '')               AS distinct_users,
    groupUniqArrayStateIf(20)(user_name,
        user_name != '' AND event_outcome = 'failure')    AS failed_users,
    groupUniqArrayStateIf(20)(user_name,
        user_name != '' AND event_outcome = 'success')    AS success_users,
    sumState(toUInt64(auth_failure_reason = 'unknown_user')) AS unknown_user_failures,
    sumState(toUInt64(auth_failure_reason = 'bad_password')) AS bad_password_failures,
    uniqStateIf(assumeNotNull(source_port),
                source_port IS NOT NULL)                  AS distinct_src_ports
FROM soc.soc_unified_events
WHERE event_category = 'authentication'
  AND soc_unified_events.source_ip IS NOT NULL
GROUP BY bucket, tenant_id, source_system, source_ip, host_name, service;

CREATE VIEW IF NOT EXISTS soc.v_auth_1m AS
SELECT
    bucket, tenant_id, source_system,
    replaceRegexpOne(toString(source_ip), '^::ffff:', '') AS source_ip,
    host_name, service,
    countMerge(attempts)                   AS attempts,
    sumMerge(failures)                     AS failures,
    sumMerge(successes)                    AS successes,
    uniqMerge(distinct_users)              AS distinct_users,
    groupUniqArrayMerge(20)(failed_users)  AS failed_users,
    groupUniqArrayMerge(20)(success_users) AS success_users,
    sumMerge(unknown_user_failures)        AS unknown_user_failures,
    sumMerge(bad_password_failures)        AS bad_password_failures,
    uniqMerge(distinct_src_ports)          AS distinct_src_ports
FROM soc.gold_auth_1m
GROUP BY bucket, tenant_id, source_system, source_ip, host_name, service;

-- ══════════════════════════════════════════════════════════════════════
-- NỐI CHUỖI — gom theo (IP nguồn, máy đích) qua MỌI loại sự kiện
-- ══════════════════════════════════════════════════════════════════════
-- Đây là bảng cho phép Security Agent kể được câu chuyện 3 giai đoạn:
-- một IP rà quét lúc 03:05, dò mật khẩu 03:12, đăng nhập thành công 03:14.
-- Không có bảng này thì ba việc đó là ba cảnh báo rời rạc.
-- ĐÃ VẤP — vì sao bảng này PHẢI có source_system:
-- Trước đây nó phân vùng theo (tenant_id, tháng), không có source_system.
-- Nhưng `load.py` nạp lại một nguồn bằng cách XOÁ PHÂN VÙNG rồi ghi lại. Với
-- các bảng gold khác thì phân vùng có source_system nên chỉ xoá đúng nguồn đó.
-- Với bảng này, xoá ('acme', 202603) là xoá SẠCH mọi nguồn của khách hàng ấy.
-- Hệ quả: nạp apache xoá mất dữ liệu ssh, nạp firewall xoá mất apache — chỉ
-- nguồn nạp SAU CÙNG còn sót lại. Đo được: 584 sự kiện mà bảng này chỉ có 4
-- dòng, và đúng bảng này mới là thứ dựng được chuỗi tấn công 3 giai đoạn.
-- Lỗi im lặng suốt vì chưa có gì truy vấn nó cho tới khi có correlate_entity.
CREATE TABLE IF NOT EXISTS soc.gold_session_1m
(
    bucket             DateTime('UTC'),
    tenant_id          LowCardinality(String),
    source_system      LowCardinality(String),
    source_ip          IPv6,
    host_name          LowCardinality(String),

    events_total       AggregateFunction(count),
    events_auth        AggregateFunction(sum, UInt64),
    events_network     AggregateFunction(sum, UInt64),
    events_web         AggregateFunction(sum, UInt64),
    events_process     AggregateFunction(sum, UInt64),
    auth_failures      AggregateFunction(sum, UInt64),
    auth_successes     AggregateFunction(sum, UInt64),
    distinct_dst_ports AggregateFunction(uniq, UInt16),
    distinct_url_paths AggregateFunction(uniq, String),
    distinct_users     AggregateFunction(uniq, String),
    first_seen         AggregateFunction(min, DateTime64(3, 'UTC')),
    last_seen          AggregateFunction(max, DateTime64(3, 'UTC'))
)
ENGINE = AggregatingMergeTree
PARTITION BY (tenant_id, source_system, toYYYYMM(bucket))
-- AggregatingMergeTree đòi MỌI cột không phải hàm tổng hợp nằm trong khoá sắp
-- xếp, nên source_system phải có mặt ở đây.
ORDER BY (tenant_id, source_system, bucket, source_ip, host_name);

CREATE MATERIALIZED VIEW IF NOT EXISTS soc.mv_session_1m TO soc.gold_session_1m AS
SELECT
    toStartOfMinute(timestamp)  AS bucket,
    tenant_id,
    source_system,
    assumeNotNull(source_ip)    AS source_ip,
    host_name,

    countState()                                          AS events_total,
    sumState(toUInt64(event_category = 'authentication'))  AS events_auth,
    sumState(toUInt64(event_category = 'network'))         AS events_network,
    sumState(toUInt64(event_category = 'web'))             AS events_web,
    sumState(toUInt64(event_category = 'process'))         AS events_process,
    sumState(toUInt64(event_outcome = 'failure'
                      AND event_category = 'authentication')) AS auth_failures,
    sumState(toUInt64(event_outcome = 'success'
                      AND event_category = 'authentication')) AS auth_successes,
    uniqStateIf(assumeNotNull(destination_port),
                destination_port IS NOT NULL)             AS distinct_dst_ports,
    uniqStateIf(url_path, url_path != '')                 AS distinct_url_paths,
    uniqStateIf(user_name, user_name != '')               AS distinct_users,
    minState(timestamp)                                   AS first_seen,
    maxState(timestamp)                                   AS last_seen
FROM soc.soc_unified_events
WHERE soc_unified_events.source_ip IS NOT NULL
GROUP BY bucket, tenant_id, source_system, source_ip, host_name;

CREATE VIEW IF NOT EXISTS soc.v_session_1m AS
SELECT
    bucket, tenant_id, source_system,
    replaceRegexpOne(toString(source_ip), '^::ffff:', '') AS source_ip,
    host_name,
    countMerge(events_total)        AS events_total,
    sumMerge(events_auth)           AS events_auth,
    sumMerge(events_network)        AS events_network,
    sumMerge(events_web)            AS events_web,
    sumMerge(events_process)        AS events_process,
    sumMerge(auth_failures)         AS auth_failures,
    sumMerge(auth_successes)        AS auth_successes,
    uniqMerge(distinct_dst_ports)   AS distinct_dst_ports,
    uniqMerge(distinct_url_paths)   AS distinct_url_paths,
    uniqMerge(distinct_users)       AS distinct_users,
    minMerge(first_seen)            AS first_seen,
    maxMerge(last_seen)             AS last_seen
FROM soc.gold_session_1m
GROUP BY bucket, tenant_id, source_system, source_ip, host_name;
