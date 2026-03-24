-- Add per-source auto-parse interval (run if sources table already exists)
ALTER TABLE sources ADD COLUMN IF NOT EXISTS parse_interval_minutes INT DEFAULT 30;
ALTER TABLE sources ADD COLUMN IF NOT EXISTS last_parsed_at TIMESTAMPTZ;
