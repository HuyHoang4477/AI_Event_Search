-- ═══════════════════════════════════════════════════════════════════
-- 002 — Bốn trường của lượt chạy bị rơi mất khi lưu
-- ═══════════════════════════════════════════════════════════════════
--
-- ĐÃ VẤP: cả bốn trường này đều nằm trong `RunState.public()`, tức là đều
-- thuộc hợp đồng API mà frontend đọc. Nhưng bảng `runs` không có cột cho
-- chúng, nên chúng sống sót trong bộ nhớ đúng một lời gọi rồi biến mất ở lần
-- `GET /api/runs/{id}` tiếp theo — không có lỗi nào, chỉ là `null`.
--
-- Hai trường đầu không phải trường phụ:
--
--   context_used           mục 8B.7: thứ cho chuyên viên THẤY hệ thống hiểu
--                          "IP đó" là IP nào, và sửa lại nếu hiểu sai. Không
--                          có nó thì chat đa lượt thành hộp đen.
--   evidence_verification  mục 9.5: "tỉ lệ bằng chứng kiểm chứng được" — chỉ
--                          số biến câu hỏi "AI có bịa số không?" thành một
--                          con số. Là hạng mục báo cáo, không phải trang trí.
--
-- Tách thành file riêng thay vì sửa 001: 001 đã chạy trên CSDL đang có, và
-- ADD COLUMN IF NOT EXISTS chạy lại bao nhiêu lần cũng vô hại.

ALTER TABLE runs ADD COLUMN IF NOT EXISTS context_used           JSONB;
ALTER TABLE runs ADD COLUMN IF NOT EXISTS evidence_verification  JSONB;
ALTER TABLE runs ADD COLUMN IF NOT EXISTS clarification_sugg     JSONB;
ALTER TABLE runs ADD COLUMN IF NOT EXISTS llm_calls              INT NOT NULL DEFAULT 0;
