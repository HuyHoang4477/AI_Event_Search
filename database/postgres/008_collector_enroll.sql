-- 008 — Mã đăng ký collector: người dùng chỉ dán một lệnh, agent tự báo tên máy/OS.
-- Mã ngắn hạn (mặc định 24 giờ), dùng được cho nhiều máy; chỉ lưu SHA-256.
-- Agent đổi mã lấy token riêng của từng máy (bảng collectors, cột token_hash).
-- Chạy lại nhiều lần vô hại (IF NOT EXISTS).
CREATE TABLE IF NOT EXISTS collector_enroll_codes (
    id          BIGSERIAL PRIMARY KEY,
    tenant_id   TEXT        NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    code_hash   TEXT        NOT NULL UNIQUE,
    created_by  BIGINT,
    expires_at  TIMESTAMPTZ NOT NULL,
    max_uses    INT         NOT NULL DEFAULT 100,
    uses        INT         NOT NULL DEFAULT 0,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS collector_enroll_codes_tenant ON collector_enroll_codes (tenant_id);

-- Mã máy (băm) để cài lại trên cùng một máy thì nhận lại đúng collector cũ, không sinh trùng.
ALTER TABLE collectors ADD COLUMN IF NOT EXISTS machine_id TEXT NOT NULL DEFAULT '';
