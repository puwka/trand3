-- Store views count on videos (panel table needs it)
ALTER TABLE videos
  ADD COLUMN IF NOT EXISTS views INT;

CREATE INDEX IF NOT EXISTS idx_videos_views ON videos(views DESC);

