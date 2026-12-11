-- Breakdown an toàn theo mapping cho từng batch collector.
ALTER TABLE ingest_jobs
    ADD COLUMN IF NOT EXISTS event_breakdown JSONB NOT NULL DEFAULT '{}'::jsonb;
