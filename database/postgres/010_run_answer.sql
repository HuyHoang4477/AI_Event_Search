-- ═══════════════════════════════════════════════════════════════════
-- 010 — Câu trả lời bằng lời của một lượt điều tra
-- ═══════════════════════════════════════════════════════════════════
--
-- Bước `narrate` (app/agents/narrator.py) diễn giải số liệu tổng hợp thành
-- văn bản cho người không chuyên: câu trả lời, vài ý chính, câu hỏi gợi ý.
-- Lưu thành JSONB để `GET /api/runs/{id}` trả lại đúng thứ đã hiển thị.

ALTER TABLE runs ADD COLUMN IF NOT EXISTS answer_json JSONB;
