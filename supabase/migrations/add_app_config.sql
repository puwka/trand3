-- Runtime app configuration stored in DB (no secrets)
CREATE TABLE IF NOT EXISTS app_config (
  key TEXT PRIMARY KEY,
  value TEXT,
  updated_at TIMESTAMPTZ DEFAULT NOW()
);

ALTER TABLE app_config ENABLE ROW LEVEL SECURITY;

CREATE POLICY "Service role full access on app_config" ON app_config
  FOR ALL USING (true) WITH CHECK (true);

