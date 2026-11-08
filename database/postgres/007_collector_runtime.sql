-- 007 — Collector: giữ lỗi cho tới khi có lô thành công; ghi lại cấu hình backfill.
-- Chạy lại nhiều lần vô hại (IF NOT EXISTS).
ALTER TABLE collectors ADD COLUMN IF NOT EXISTS last_error_at TIMESTAMPTZ;
ALTER TABLE collectors ADD COLUMN IF NOT EXISTS last_batch_at TIMESTAMPTZ;
