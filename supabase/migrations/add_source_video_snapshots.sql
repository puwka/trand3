-- Time-series snapshots for per-source video growth + anomalies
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

CREATE INDEX IF NOT EXISTS idx_snapshots_source_id ON source_video_snapshots(source_id);
CREATE INDEX IF NOT EXISTS idx_snapshots_captured_at ON source_video_snapshots(captured_at DESC);
CREATE INDEX IF NOT EXISTS idx_snapshots_anomaly ON source_video_snapshots(is_anomaly, captured_at DESC);

ALTER TABLE source_video_snapshots ENABLE ROW LEVEL SECURITY;
CREATE POLICY "Service role full access on source_video_snapshots" ON source_video_snapshots
    FOR ALL USING (true) WITH CHECK (true);
