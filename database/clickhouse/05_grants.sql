-- Ba mức quyền, ba loại tài khoản (mục 2D + 2G của kế hoạch).
--
--   soc_admin          nạp dữ liệu, tạo bảng          -> KHÔNG dùng cho API
--   soc_ai_<tenant>    AI: chỉ đọc, chỉ số tổng hợp
--   soc_explorer_<t>   con người: được xem dòng thô, KHÔNG xem được đáp án
--
-- ROW POLICY của ClickHouse gắn vào TÀI KHOẢN. Nếu mọi khách hàng dùng chung
-- một tài khoản thì policy không phân biệt được ai với ai -> phải tách tài khoản.
--
-- Phải chạy SAU 01..04 vì nó cấp quyền trên các view được tạo ở đó.

-- ══════════════════════════════════════════════════════════════════════
-- VAI TRÒ DÙNG CHUNG
-- ══════════════════════════════════════════════════════════════════════

-- AI: chỉ thấy 3 view số liệu tổng hợp + bảng sự kiện chính.
-- Bảng sự kiện chính vẫn cần cấp vì phiếu truy vấn cho phép hỏi tổng hợp tự do
-- trên nó; luật "chỉ trả về số tổng hợp" được cưỡng chế ở tầng ứng dụng (lớp 3).
CREATE ROLE IF NOT EXISTS tenant_ai_role;
GRANT SELECT ON soc.soc_unified_events TO tenant_ai_role;
GRANT SELECT ON soc.v_scan_1m          TO tenant_ai_role;
GRANT SELECT ON soc.v_auth_1m          TO tenant_ai_role;
GRANT SELECT ON soc.v_session_1m       TO tenant_ai_role;
GRANT SELECT ON soc.port_service       TO tenant_ai_role;
-- Phai cap ca bang gold_* ben duoi: VIEW thuong cua ClickHouse duoc khai trien
-- tai cho nen van doi quyen tren bang goc. Da thu SQL SECURITY DEFINER de tranh
-- viec nay, nhung DEFINER vo hieu hoa luon ROW POLICY -> ro ri du lieu giua cac
-- khach hang (da kiem chung). Cach ly quan trong hon, nen cap quyen gold_* va
-- dua vao row policy ben duoi.
GRANT SELECT ON soc.gold_scan_1m       TO tenant_ai_role;
GRANT SELECT ON soc.gold_auth_1m       TO tenant_ai_role;
GRANT SELECT ON soc.gold_session_1m    TO tenant_ai_role;
-- KHÔNG cấp, và đây là danh sách phải giữ nguyên:
--   soc.event_raw          bản ghi gốc
--   soc.raw_staging        file vừa tải lên, chưa chuẩn hoá
--   soc.eval_ground_truth  đáp án chấm điểm
--   system.*               siêu dữ liệu của máy chủ

-- Con người: thêm quyền xem dòng thô. Vẫn KHÔNG được xem đáp án.
CREATE ROLE IF NOT EXISTS tenant_explorer_role;
GRANT SELECT ON soc.soc_unified_events TO tenant_explorer_role;
GRANT SELECT ON soc.event_raw          TO tenant_explorer_role;
GRANT SELECT ON soc.raw_staging        TO tenant_explorer_role;
GRANT SELECT ON soc.v_scan_1m          TO tenant_explorer_role;
GRANT SELECT ON soc.v_auth_1m          TO tenant_explorer_role;
GRANT SELECT ON soc.v_session_1m       TO tenant_explorer_role;
GRANT SELECT ON soc.gold_scan_1m       TO tenant_explorer_role;
GRANT SELECT ON soc.gold_auth_1m       TO tenant_explorer_role;
GRANT SELECT ON soc.gold_session_1m    TO tenant_explorer_role;

-- ══════════════════════════════════════════════════════════════════════
-- KHÁCH HÀNG: acme
-- ══════════════════════════════════════════════════════════════════════
CREATE USER IF NOT EXISTS soc_ai_acme IDENTIFIED WITH plaintext_password BY 'soc_ai_acme_ro'
  SETTINGS readonly = 1, max_execution_time = 30, max_result_rows = 5000,
           max_result_bytes = 20000000, result_overflow_mode = 'throw',
           max_rows_to_read = 50000000, max_memory_usage = 2000000000;
CREATE USER IF NOT EXISTS soc_explorer_acme IDENTIFIED WITH plaintext_password BY 'soc_exp_acme_ro'
  SETTINGS readonly = 1, max_execution_time = 60, max_result_rows = 10000;
GRANT tenant_ai_role       TO soc_ai_acme;
GRANT tenant_explorer_role TO soc_explorer_acme;

-- ══════════════════════════════════════════════════════════════════════
-- KHÁCH HÀNG: globex
-- ══════════════════════════════════════════════════════════════════════
CREATE USER IF NOT EXISTS soc_ai_globex IDENTIFIED WITH plaintext_password BY 'soc_ai_globex_ro'
  SETTINGS readonly = 1, max_execution_time = 30, max_result_rows = 5000,
           max_result_bytes = 20000000, result_overflow_mode = 'throw',
           max_rows_to_read = 50000000, max_memory_usage = 2000000000;
CREATE USER IF NOT EXISTS soc_explorer_globex IDENTIFIED WITH plaintext_password BY 'soc_exp_globex_ro'
  SETTINGS readonly = 1, max_execution_time = 60, max_result_rows = 10000;
GRANT tenant_ai_role       TO soc_ai_globex;
GRANT tenant_explorer_role TO soc_explorer_globex;

-- ══════════════════════════════════════════════════════════════════════
-- CÁCH LY: phải tạo policy cho TỪNG bảng có dữ liệu khách hàng
-- ══════════════════════════════════════════════════════════════════════
-- Bỏ sót một bảng là hở một đường. Thêm bảng mới thì phải thêm policy ở đây.
--
-- CẢNH BÁO — ĐÃ KIỂM CHỨNG TRÊN CLICKHOUSE 26.8.6:
-- ClickHouse KHÔNG tự động "mặc định từ chối". Một tài khoản có quyền SELECT
-- nhưng không khớp row policy nào sẽ thấy TOÀN BỘ dữ liệu của mọi khách hàng.
-- Nghĩa là thêm khách hàng mới mà quên tạo policy = rò rỉ toàn bộ.
--
-- Nên phải tự dựng chặn-mặc-định: một policy `USING 0` gắn vào VAI TRÒ. Các
-- policy PERMISSIVE được OR với nhau, nên:
--   - tài khoản chỉ có policy chặn        -> 0 OR (không gì) = không thấy gì
--   - tài khoản có thêm policy của mình   -> 0 OR tenant_id='acme' = thấy của mình
--   - soc_admin (không thuộc vai trò)     -> không bị policy nào, thấy tất cả

-- ── Chặn mặc định: gắn vào VAI TRÒ nên mọi tài khoản khách hàng đều thừa hưởng ──
CREATE ROW POLICY IF NOT EXISTS deny_default_events ON soc.soc_unified_events
  AS PERMISSIVE USING 0 TO tenant_ai_role, tenant_explorer_role;
CREATE ROW POLICY IF NOT EXISTS deny_default_raw ON soc.event_raw
  AS PERMISSIVE USING 0 TO tenant_ai_role, tenant_explorer_role;
CREATE ROW POLICY IF NOT EXISTS deny_default_staging ON soc.raw_staging
  AS PERMISSIVE USING 0 TO tenant_ai_role, tenant_explorer_role;
CREATE ROW POLICY IF NOT EXISTS deny_default_scan ON soc.gold_scan_1m
  AS PERMISSIVE USING 0 TO tenant_ai_role, tenant_explorer_role;
CREATE ROW POLICY IF NOT EXISTS deny_default_auth ON soc.gold_auth_1m
  AS PERMISSIVE USING 0 TO tenant_ai_role, tenant_explorer_role;
CREATE ROW POLICY IF NOT EXISTS deny_default_session ON soc.gold_session_1m
  AS PERMISSIVE USING 0 TO tenant_ai_role, tenant_explorer_role;

CREATE ROW POLICY IF NOT EXISTS acme_events ON soc.soc_unified_events
  USING tenant_id = 'acme'   TO soc_ai_acme, soc_explorer_acme;
CREATE ROW POLICY IF NOT EXISTS globex_events ON soc.soc_unified_events
  USING tenant_id = 'globex' TO soc_ai_globex, soc_explorer_globex;

CREATE ROW POLICY IF NOT EXISTS acme_raw ON soc.event_raw
  USING tenant_id = 'acme'   TO soc_explorer_acme;
CREATE ROW POLICY IF NOT EXISTS globex_raw ON soc.event_raw
  USING tenant_id = 'globex' TO soc_explorer_globex;

CREATE ROW POLICY IF NOT EXISTS acme_staging ON soc.raw_staging
  USING tenant_id = 'acme'   TO soc_explorer_acme;
CREATE ROW POLICY IF NOT EXISTS globex_staging ON soc.raw_staging
  USING tenant_id = 'globex' TO soc_explorer_globex;

-- Bảng tổng hợp: policy đặt trên bảng gốc gold_*, vì view v_* đọc từ đó.
CREATE ROW POLICY IF NOT EXISTS acme_scan ON soc.gold_scan_1m
  USING tenant_id = 'acme'   TO soc_ai_acme, soc_explorer_acme;
CREATE ROW POLICY IF NOT EXISTS globex_scan ON soc.gold_scan_1m
  USING tenant_id = 'globex' TO soc_ai_globex, soc_explorer_globex;

CREATE ROW POLICY IF NOT EXISTS acme_auth ON soc.gold_auth_1m
  USING tenant_id = 'acme'   TO soc_ai_acme, soc_explorer_acme;
CREATE ROW POLICY IF NOT EXISTS globex_auth ON soc.gold_auth_1m
  USING tenant_id = 'globex' TO soc_ai_globex, soc_explorer_globex;

CREATE ROW POLICY IF NOT EXISTS acme_session ON soc.gold_session_1m
  USING tenant_id = 'acme'   TO soc_ai_acme, soc_explorer_acme;
CREATE ROW POLICY IF NOT EXISTS globex_session ON soc.gold_session_1m
  USING tenant_id = 'globex' TO soc_ai_globex, soc_explorer_globex;
