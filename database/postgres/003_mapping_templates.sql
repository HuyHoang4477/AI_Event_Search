-- ═══════════════════════════════════════════════════════════════════
-- 003 — Thư viện quy tắc ánh xạ dùng lại được
-- ═══════════════════════════════════════════════════════════════════
--
-- Trả lời câu "quy tắc có lưu lâu dài và dùng cho nhiều nguồn được không".
--
-- `mapping_rules` gắn với MỘT nguồn (`source_id`) và có đánh số phiên bản —
-- nó là lịch sử của một nguồn cụ thể. Bảng này khác: nó là **mẫu dùng lại**,
-- không gắn với nguồn nào.
--
-- Vì sao cần cả hai:
--
--   mapping_rules      "nguồn sshd_auth của acme đang chạy quy tắc phiên bản
--                       mấy, ai duyệt, lúc nào" — dấu vết vận hành
--   mapping_templates  "công ty tôi có 50 máy Linux, tất cả cùng định dạng
--                       auth.log" — viết một lần, dùng cho cả 50
--
-- Mẫu `builtin = true` do hệ thống cung cấp, mọi khách hàng đều thấy và
-- không sửa/xoá được. Chúng có mặt để khách hàng lần đầu có cái mà đọc —
-- một màn hình trống kèm ô nhập YAML thì không ai biết bắt đầu từ đâu.

CREATE TABLE IF NOT EXISTS mapping_templates (
    id           BIGSERIAL PRIMARY KEY,
    -- NULL = mẫu dựng sẵn của hệ thống, mọi khách hàng đều dùng được.
    tenant_id    TEXT REFERENCES tenants(id) ON DELETE CASCADE,
    template_key TEXT   NOT NULL,
    name         TEXT   NOT NULL,
    description  TEXT   NOT NULL DEFAULT '',
    yaml_content TEXT   NOT NULL,
    builtin      BOOLEAN NOT NULL DEFAULT false,
    created_by   BIGINT REFERENCES users(id),
    use_count    INT    NOT NULL DEFAULT 0,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Mẫu dựng sẵn có tenant_id NULL, nên ràng buộc duy nhất phải tách làm hai:
-- UNIQUE thường coi mỗi NULL là một giá trị KHÁC nhau, tức không chặn trùng.
CREATE UNIQUE INDEX IF NOT EXISTS mapping_templates_tenant_key
    ON mapping_templates (tenant_id, template_key) WHERE tenant_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS mapping_templates_builtin_key
    ON mapping_templates (template_key) WHERE tenant_id IS NULL;
