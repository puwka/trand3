-- Add analytics fields for published (video_results.url) monitoring
ALTER TABLE video_results
  ADD COLUMN IF NOT EXISTS views INT,
  ADD COLUMN IF NOT EXISTS likes INT,
  ADD COLUMN IF NOT EXISTS comments INT,
  ADD COLUMN IF NOT EXISTS shares INT,
  ADD COLUMN IF NOT EXISTS analyze_interval_minutes INT DEFAULT 60,
  ADD COLUMN IF NOT EXISTS last_analyzed_at TIMESTAMPTZ;

CREATE INDEX IF NOT EXISTS idx_video_results_last_analyzed_at ON video_results(last_analyzed_at DESC);
CREATE INDEX IF NOT EXISTS idx_video_results_analyze_interval ON video_results(analyze_interval_minutes);

