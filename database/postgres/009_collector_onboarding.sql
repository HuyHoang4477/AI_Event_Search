-- 009 — Màn hình "Đang chờ máy kết nối": biết máy nào cài bằng mã nào, và lần
-- cuối agent đọc + gửi log trọn một chu kỳ. Chạy lại nhiều lần vô hại.
ALTER TABLE collectors ADD COLUMN IF NOT EXISTS enroll_code_id BIGINT;
ALTER TABLE collectors ADD COLUMN IF NOT EXISTS last_read_ok_at TIMESTAMPTZ;
