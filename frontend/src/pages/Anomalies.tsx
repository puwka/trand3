import { useEffect, useMemo, useState } from "react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { API_BASE } from "@/lib/utils";

type AnomalyConfig = {
  baseline_videos: number;
  multiplier_1h: number;
  multiplier_3h: number;
  multiplier_24h: number;
  multiplier_7d: number;
  multiplier_30d: number;
};

type Snapshot = {
  id: string;
  source_id: string;
  platform: string;
  external_video_id: string;
  video_url: string | null;
  video_title: string | null;
  captured_at: string | null;
  age_minutes: number | null;
  views: number | null;
  baseline_1h: number | null;
  baseline_3h: number | null;
  baseline_24h: number | null;
  baseline_7d: number | null;
  baseline_30d: number | null;
  anomaly_window: string | null;
  anomaly_ratio: number | null;
  anomaly_score: number | null;
  is_anomaly: boolean;
  deep_analysis_summary?: string | null;
  deep_analysis_json?: string | null;
  deep_analysis_at?: string | null;
};

function fmtNum(v: number | null | undefined): string {
  if (v == null) return "—";
  return new Intl.NumberFormat("ru-RU").format(Math.round(v));
}

function fmtRatio(v: number | null | undefined): string {
  if (v == null) return "—";
  return `${v.toFixed(2)}x`;
}

export default function AnomaliesPage() {
  const [items, setItems] = useState<Snapshot[]>([]);
  const [loading, setLoading] = useState(true);
  const [savingConfig, setSavingConfig] = useState(false);
  const [analyzingId, setAnalyzingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [platformFilter, setPlatformFilter] = useState<string>("all");
  const [sourceFilter, setSourceFilter] = useState<string>("all");
  const [sortBy, setSortBy] = useState<"score_desc" | "score_asc" | "time_desc" | "time_asc">("score_desc");
  const [config, setConfig] = useState<AnomalyConfig>({
    baseline_videos: 30,
    multiplier_1h: 5,
    multiplier_3h: 5,
    multiplier_24h: 5,
    multiplier_7d: 5,
    multiplier_30d: 5,
  });

  const load = () => {
    setLoading(true);
    setError(null);
    Promise.all([
      fetch(`${API_BASE}/anomalies/sources?limit=300`).then((r) => (r.ok ? r.json() : Promise.reject(new Error("Ошибка загрузки аномалий")))),
      fetch(`${API_BASE}/config/anomaly`).then((r) => (r.ok ? r.json() : Promise.reject(new Error("Ошибка загрузки конфигурации")))),
    ])
      .then(([rows, cfg]) => {
        setItems(rows);
        setConfig({
          baseline_videos: Number(cfg.baseline_videos ?? 30),
          multiplier_1h: Number(cfg.multiplier_1h ?? 5),
          multiplier_3h: Number(cfg.multiplier_3h ?? 5),
          multiplier_24h: Number(cfg.multiplier_24h ?? 5),
          multiplier_7d: Number(cfg.multiplier_7d ?? 5),
          multiplier_30d: Number(cfg.multiplier_30d ?? 5),
        });
      })
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  };

  useEffect(load, []);

  const saveConfig = () => {
    setSavingConfig(true);
    setError(null);
    fetch(`${API_BASE}/config/anomaly`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(config),
    })
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error("Ошибка сохранения конфигурации"))))
      .then(() => load())
      .catch((e) => setError(e.message))
      .finally(() => setSavingConfig(false));
  };

  const deepAnalyze = (id: string) => {
    setAnalyzingId(id);
    setError(null);
    fetch(`${API_BASE}/anomalies/sources/${id}/deep-analyze`, { method: "POST" })
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error("Ошибка глубокого анализа"))))
      .then(() => load())
      .catch((e) => setError(e.message))
      .finally(() => setAnalyzingId(null));
  };

  const totals = useMemo(() => {
    const byWindow = { "1h": 0, "3h": 0, "24h": 0, "7d": 0, "30d": 0, other: 0 };
    for (const it of items) {
      const w = it.anomaly_window || "other";
      if (w in byWindow) {
        byWindow[w as keyof typeof byWindow] += 1;
      } else {
        byWindow.other += 1;
      }
    }
    return byWindow;
  }, [items]);

  const sourceIds = useMemo(() => {
    const ids = new Set<string>();
    for (const it of items) ids.add(it.source_id);
    return Array.from(ids);
  }, [items]);

  const filteredSortedItems = useMemo(() => {
    const filtered = items.filter((it) => {
      if (platformFilter !== "all" && it.platform !== platformFilter) return false;
      if (sourceFilter !== "all" && it.source_id !== sourceFilter) return false;
      return true;
    });
    const out = [...filtered];
    out.sort((a, b) => {
      if (sortBy === "score_desc") return (b.anomaly_score || 0) - (a.anomaly_score || 0);
      if (sortBy === "score_asc") return (a.anomaly_score || 0) - (b.anomaly_score || 0);
      const ta = a.captured_at ? new Date(a.captured_at).getTime() : 0;
      const tb = b.captured_at ? new Date(b.captured_at).getTime() : 0;
      return sortBy === "time_asc" ? ta - tb : tb - ta;
    });
    return out;
  }, [items, platformFilter, sourceFilter, sortBy]);

  return (
    <div className="space-y-8">
      <div>
        <h2 className="text-2xl font-bold tracking-tight">Аномалии источников</h2>
        <p className="text-muted-foreground">
          Ролики, которые растут быстрее среднего профиля источника по окнам 1ч/3ч/24ч/7д/30д.
        </p>
      </div>

      {error && (
        <div className="rounded-lg border border-destructive/50 bg-destructive/10 px-4 py-2 text-sm text-destructive">
          {error}
        </div>
      )}

      <Card>
        <CardHeader>
          <CardTitle>Пороги аномалий</CardTitle>
          <CardDescription>Множители относительно baseline. Например 5 = ролик в 5 раз выше нормы.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid grid-cols-2 md:grid-cols-3 gap-4">
            <div className="grid gap-2">
              <Label>Baseline роликов</Label>
              <Input
                type="number"
                min={5}
                max={200}
                value={String(config.baseline_videos)}
                onChange={(e) => setConfig((s) => ({ ...s, baseline_videos: Number(e.target.value || 30) }))}
              />
            </div>
            {(["1h", "3h", "24h", "7d", "30d"] as const).map((w) => {
              const key = `multiplier_${w}` as keyof AnomalyConfig;
              return (
                <div className="grid gap-2" key={w}>
                  <Label>Порог {w}</Label>
                  <Input
                    type="number"
                    min={1}
                    max={100}
                    step={0.1}
                    value={String(config[key])}
                    onChange={(e) => setConfig((s) => ({ ...s, [key]: Number(e.target.value || 5) }))}
                  />
                </div>
              );
            })}
          </div>
          <div className="flex gap-2">
            <Button onClick={saveConfig} disabled={savingConfig}>
              {savingConfig ? "Сохранение..." : "Сохранить пороги"}
            </Button>
            <Button variant="outline" onClick={load} disabled={loading}>
              Обновить список
            </Button>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Фильтры и сортировка</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <div className="grid gap-2">
              <Label>Платформа</Label>
              <select
                className="h-10 rounded-md border border-input bg-background px-3 text-sm"
                value={platformFilter}
                onChange={(e) => setPlatformFilter(e.target.value)}
              >
                <option value="all">Все</option>
                <option value="youtube">YouTube</option>
                <option value="tiktok">TikTok</option>
                <option value="reels">Reels</option>
                <option value="vk">VK</option>
              </select>
            </div>
            <div className="grid gap-2">
              <Label>Источник (source_id)</Label>
              <select
                className="h-10 rounded-md border border-input bg-background px-3 text-sm"
                value={sourceFilter}
                onChange={(e) => setSourceFilter(e.target.value)}
              >
                <option value="all">Все</option>
                {sourceIds.map((id) => (
                  <option key={id} value={id}>
                    {id}
                  </option>
                ))}
              </select>
            </div>
            <div className="grid gap-2">
              <Label>Сортировка</Label>
              <select
                className="h-10 rounded-md border border-input bg-background px-3 text-sm"
                value={sortBy}
                onChange={(e) => setSortBy(e.target.value as "score_desc" | "score_asc" | "time_desc" | "time_asc")}
              >
                <option value="score_desc">По anomaly score (убыв.)</option>
                <option value="score_asc">По anomaly score (возр.)</option>
                <option value="time_desc">По времени (новые сначала)</option>
                <option value="time_asc">По времени (старые сначала)</option>
              </select>
            </div>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Сработки</CardTitle>
          <CardDescription>
            Всего: {items.length} • 1ч: {totals["1h"]} • 3ч: {totals["3h"]} • 24ч: {totals["24h"]} • 7д: {totals["7d"]} • 30д: {totals["30d"]}
          </CardDescription>
        </CardHeader>
        <CardContent className="overflow-x-auto">
          {loading ? (
            <div className="text-sm text-muted-foreground">Загрузка...</div>
          ) : filteredSortedItems.length === 0 ? (
            <div className="text-sm text-muted-foreground">Пока нет аномалий. Дайте системе накопить snapshots.</div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Платформа</TableHead>
                  <TableHead>Источник</TableHead>
                  <TableHead>Видео</TableHead>
                  <TableHead>Просмотры</TableHead>
                  <TableHead>Окно</TableHead>
                  <TableHead>Коэф.</TableHead>
                  <TableHead>Baseline</TableHead>
                  <TableHead>Возраст</TableHead>
                  <TableHead>Время</TableHead>
                  <TableHead>AI разбор</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {filteredSortedItems.map((it) => {
                  const baseline =
                    it.anomaly_window === "1h" ? it.baseline_1h :
                    it.anomaly_window === "3h" ? it.baseline_3h :
                    it.anomaly_window === "24h" ? it.baseline_24h :
                    it.anomaly_window === "7d" ? it.baseline_7d :
                    it.anomaly_window === "30d" ? it.baseline_30d : null;
                  return (
                    <TableRow key={it.id}>
                      <TableCell>{it.platform}</TableCell>
                      <TableCell className="font-mono text-xs">{it.source_id}</TableCell>
                      <TableCell className="max-w-[320px]">
                        {it.video_url ? (
                          <a href={it.video_url} target="_blank" rel="noreferrer" className="text-primary hover:underline break-all">
                            {it.video_title || it.external_video_id}
                          </a>
                        ) : (
                          <span>{it.video_title || it.external_video_id}</span>
                        )}
                      </TableCell>
                      <TableCell>{fmtNum(it.views)}</TableCell>
                      <TableCell>{it.anomaly_window || "—"}</TableCell>
                      <TableCell>{fmtRatio(it.anomaly_ratio)}</TableCell>
                      <TableCell>{fmtNum(baseline)}</TableCell>
                      <TableCell>{it.age_minutes != null ? `${it.age_minutes} мин` : "—"}</TableCell>
                      <TableCell>{it.captured_at ? new Date(it.captured_at).toLocaleString("ru-RU") : "—"}</TableCell>
                      <TableCell className="min-w-[280px]">
                        <div className="space-y-2">
                          <Button
                            size="sm"
                            variant="outline"
                            disabled={analyzingId === it.id}
                            onClick={() => deepAnalyze(it.id)}
                          >
                            {analyzingId === it.id ? "Анализ..." : "Глубокий AI-разбор"}
                          </Button>
                          {it.deep_analysis_summary ? (
                            <div className="text-xs text-muted-foreground line-clamp-4" title={it.deep_analysis_summary}>
                              {it.deep_analysis_summary}
                            </div>
                          ) : (
                            <div className="text-xs text-muted-foreground">Нет разбора</div>
                          )}
                        </div>
                      </TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
