-- Trend Watching Web Service - Supabase Schema
-- Run this in Supabase SQL Editor

-- Enum for platform
CREATE TYPE platform_enum AS ENUM ('tiktok', 'reels', 'shorts', 'vk');

-- Enum for source status
CREATE TYPE source_status_enum AS ENUM ('active', 'inactive');

-- Sources table
CREATE TABLE IF NOT EXISTS sources (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    platform platform_enum NOT NULL,
    url TEXT NOT NULL,
    status source_status_enum NOT NULL DEFAULT 'active',
    parse_interval_minutes INT DEFAULT 30,
    last_parsed_at TIMESTAMPTZ,
    avg_views_last_20 INT,
    avg_views_last_20_count INT,
    avg_views_last_20_updated_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Topics table
CREATE TABLE IF NOT EXISTS topics (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    keyword TEXT NOT NULL,
    description TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- App config (runtime settings stored in DB)
CREATE TABLE IF NOT EXISTS app_config (
    key TEXT PRIMARY KEY,
    value TEXT,
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- Videos table
CREATE TABLE IF NOT EXISTS videos (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_id UUID NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
    external_id TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT,
    ai_summary TEXT,
    virality_score INT CHECK (virality_score >= 1 AND virality_score <= 10) DEFAULT 5,
    is_viral BOOLEAN NOT NULL DEFAULT FALSE,
    storage_path TEXT,
    quality_decision_reason TEXT,
    views INT,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE(source_id, external_id)
);

-- Source video snapshots (time-series for anomaly detection)
CREATE TABLE IF NOT EXISTS source_video_snapshots (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_id UUID NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
    platform TEXT NOT NULL,
    external_video_id TEXT NOT NULL,
    video_url TEXT,
    video_title TEXT,
    published_at TIMESTAMPTZ,
    captured_at TIMESTAMPTZ DEFAULT NOW(),
    age_minutes INT,
    views INT,
    likes INT,
    comments INT,
    shares INT,
    baseline_1h FLOAT,
    baseline_3h FLOAT,
    baseline_24h FLOAT,
    baseline_7d FLOAT,
    baseline_30d FLOAT,
    anomaly_window TEXT,
    anomaly_ratio FLOAT,
    anomaly_score FLOAT,
    is_anomaly BOOLEAN NOT NULL DEFAULT FALSE,
    deep_analysis_summary TEXT,
    deep_analysis_json TEXT,
    deep_analysis_at TIMESTAMPTZ
);

-- Indexes for common queries
CREATE INDEX IF NOT EXISTS idx_sources_status ON sources(status);
CREATE INDEX IF NOT EXISTS idx_videos_is_viral ON videos(is_viral);
CREATE INDEX IF NOT EXISTS idx_videos_created_at ON videos(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_videos_source_id ON videos(source_id);
CREATE INDEX IF NOT EXISTS idx_snapshots_source_id ON source_video_snapshots(source_id);
CREATE INDEX IF NOT EXISTS idx_snapshots_captured_at ON source_video_snapshots(captured_at DESC);
CREATE INDEX IF NOT EXISTS idx_snapshots_anomaly ON source_video_snapshots(is_anomaly, captured_at DESC);

-- Enable RLS (Row Level Security) - optional, adjust policies as needed
ALTER TABLE sources ENABLE ROW LEVEL SECURITY;
ALTER TABLE topics ENABLE ROW LEVEL SECURITY;
ALTER TABLE videos ENABLE ROW LEVEL SECURITY;
ALTER TABLE app_config ENABLE ROW LEVEL SECURITY;
ALTER TABLE source_video_snapshots ENABLE ROW LEVEL SECURITY;

-- Policy: Allow service role full access (used with service key)
-- If using anon key, you'll need different policies
CREATE POLICY "Service role full access on sources" ON sources
    FOR ALL USING (true) WITH CHECK (true);

CREATE POLICY "Service role full access on topics" ON topics
    FOR ALL USING (true) WITH CHECK (true);

CREATE POLICY "Service role full access on videos" ON videos
    FOR ALL USING (true) WITH CHECK (true);

CREATE POLICY "Service role full access on app_config" ON app_config
    FOR ALL USING (true) WITH CHECK (true);

CREATE POLICY "Service role full access on source_video_snapshots" ON source_video_snapshots
    FOR ALL USING (true) WITH CHECK (true);

-- Create Storage bucket for viral videos (run in Supabase Dashboard or via API)
-- Bucket: viral-videos
-- Public: true (for video playback)
