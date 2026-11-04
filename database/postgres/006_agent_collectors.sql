-- Mật khẩu collector chỉ tồn tại dạng SHA-256; token chỉ trả về lúc cấp.
ALTER TABLE collectors ADD COLUMN IF NOT EXISTS token_hash TEXT;
CREATE UNIQUE INDEX IF NOT EXISTS collectors_token_hash_unique
    ON collectors (token_hash) WHERE token_hash IS NOT NULL;
ALTER TABLE collectors ADD COLUMN IF NOT EXISTS last_error TEXT NOT NULL DEFAULT '';
ALTER TABLE collectors ADD COLUMN IF NOT EXISTS agent_version TEXT NOT NULL DEFAULT '';
ALTER TABLE collectors ADD COLUMN IF NOT EXISTS os_name TEXT NOT NULL DEFAULT '';
