-- Store average views from latest 20 source videos
ALTER TABLE sources ADD COLUMN IF NOT EXISTS avg_views_last_20 INT;
ALTER TABLE sources ADD COLUMN IF NOT EXISTS avg_views_last_20_count INT;
ALTER TABLE sources ADD COLUMN IF NOT EXISTS avg_views_last_20_updated_at TIMESTAMPTZ;
