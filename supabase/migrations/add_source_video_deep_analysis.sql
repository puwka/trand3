ALTER TABLE source_video_snapshots ADD COLUMN IF NOT EXISTS deep_analysis_summary TEXT;
ALTER TABLE source_video_snapshots ADD COLUMN IF NOT EXISTS deep_analysis_json TEXT;
ALTER TABLE source_video_snapshots ADD COLUMN IF NOT EXISTS deep_analysis_at TIMESTAMPTZ;
