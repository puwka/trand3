import { useEffect, useMemo, useState } from "react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Button } from "@/components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { API_BASE } from "@/lib/utils";

interface PublishedVideo {
  distribution_id: string;
  result_id: string | null;
  video_id: string;
  user_id: string | null;
  user_name: string | null;
  video_title: string;
  video_platform: string | null;
  topic_id: string | null;
  performer_code: string | null;
  performer_sequence: number | null;
  completed: boolean;
  assigned_at: string | null;
  completed_at: string | null;
  result_url: string | null;
  result_platform: string | null;
  result_created_at: string | null;
  analyze_interval_minutes: number | null;
  last_analyzed_at: string | null;
  views: number | null;
  likes: number | null;
  comments: number | null;
  shares: number | null;
}

function formatDate(value: string | null) {
  if (!value) return "—";
  return new Date(value).toLocaleString("ru-RU");
}

function formatNumber(value: number | null) {
  if (value == null) return "—";
  return new Intl.NumberFormat("ru-RU").format(value);
}

function shortUrl(url: string, max = 34) {
  if (url.length <= max) return url;
  return url.slice(0, Math.max(10, max - 1)) + "…";
}

function StatusPill({ ok, label }: { ok: boolean; label: string }) {
  return (
    <span
      className={[
        "inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium",
        ok ? "bg-primary/20 text-primary" : "bg-muted text-muted-foreground",
      ].join(" ")}
    >
      {label}
    </span>
  );
}

export default function PublishedPage() {
  const [items, setItems] = useState<PublishedVideo[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState<string | null>(null);
  const [intervalDraft, setIntervalDraft] = useState<Record<string, string>>({});

  const load = (opts?: { silent?: boolean }) => {
    const silent = Boolean(opts?.silent);
    if (!silent) {
      setLoading(true);
      setError(null);
    }
    fetch(`${API_BASE}/videos/published`)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error("Ошибка загрузки аналитики"))))
      .then((data) => {
        setItems(data);
        // Don't reset drafts on every refresh; only fill missing keys.
        setIntervalDraft((prev) => {
          const next = { ...prev };
          for (const it of data as PublishedVideo[]) {
            if (!it.result_id) continue;
            if (next[it.result_id] != null) continue;
            const v = it.analyze_interval_minutes ?? 60;
            next[it.result_id] = String(v);
          }
          return next;
        });
      })
      .catch((e) => setError(e.message))
      .finally(() => {
        if (!silent) setLoading(false);
      });
  };

  useEffect(() => {
    load();
    const id = setInterval(() => load({ silent: true }), 5000);
    return () => clearInterval(id);
  }, []);

  const totals = useMemo(() => {
    const published = items.filter((i) => Boolean(i.result_url || i.completed)).length;
    const withMetrics = items.filter((i) => i.views != null || i.likes != null || i.comments != null).length;
    return { published, withMetrics, total: items.length };
  }, [items]);

  if (loading) {
    return (
      <div className="flex items-center justify-center py-20">
        <div className="text-muted-foreground">Загрузка аналитики…</div>
      </div>
    );
  }

  if (error) {
    return (
      <Card className="border-destructive">
        <CardContent className="pt-6">
          <p className="text-destructive">Ошибка: {error}</p>
        </CardContent>
      </Card>
    );
  }

  return (
    <div className="space-y-8">
      <div>
        <h2 className="text-2xl font-bold tracking-tight">Выложенные видео</h2>
        <p className="text-muted-foreground">
          Аналитика по видео, которые были выданы исполнителям и выложены с отправкой ссылки.
        </p>
        <p className="text-xs text-muted-foreground mt-2">
          Всего: {totals.total} • Опубликовано: {totals.published} • Метрики получены: {totals.withMetrics}
        </p>
      </div>

      {items.length === 0 ? (
        <Card>
          <CardContent className="py-16 text-center">
            <p className="text-muted-foreground">
              Пока нет данных. Раздайте видео исполнителям через бота и дождитесь ссылок на публикации.
            </p>
          </CardContent>
        </Card>
      ) : (
        <Card>
          <CardHeader>
            <CardTitle>Аналитика выложенных видео</CardTitle>
            <CardDescription>Кому выдали, где выложено и статус публикации.</CardDescription>
          </CardHeader>
          <CardContent>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Исполнитель</TableHead>
                  <TableHead>Видео</TableHead>
                  <TableHead>Ссылка на публикацию</TableHead>
                  <TableHead>Статус</TableHead>
                  <TableHead>Метрики</TableHead>
                  <TableHead>Анализ</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {items.map((item) => {
                  const status =
                    item.result_url || item.completed
                      ? "Опубликовано"
                      : "Ожидает ссылки";
                  const isOk = Boolean(item.result_url || item.completed);
                  return (
                    <TableRow key={`${item.distribution_id}:${item.result_id ?? "pending"}`}>
                      <TableCell className="align-top text-sm">
                        <div className="flex flex-col gap-0.5">
                          <span className="font-medium">
                            {item.user_name || "—"}
                          </span>
                          {item.performer_code && (
                            <span className="text-xs text-muted-foreground">
                              Код: {item.performer_code}
                              {item.performer_sequence != null
                                ? ` • №${item.performer_sequence}`
                                : ""}
                            </span>
                          )}
                        </div>
                      </TableCell>
                      <TableCell className="align-top text-sm">
                        <div className="flex flex-col gap-0.5">
                          <span className="font-medium line-clamp-2" title={item.video_title}>
                            {item.video_title || "—"}
                          </span>
                          {item.video_platform && (
                            <span className="text-xs text-muted-foreground">
                              Платформа: {item.video_platform}
                            </span>
                          )}
                        </div>
                      </TableCell>
                      <TableCell className="align-top text-sm">
                        {item.result_url ? (
                          <a
                            href={item.result_url}
                            target="_blank"
                            rel="noreferrer"
                            className="text-primary hover:underline break-all"
                            title={item.result_url}
                          >
                            {shortUrl(item.result_url)}
                          </a>
                        ) : (
                          <span className="text-muted-foreground">ссылка не получена</span>
                        )}
                      </TableCell>
                      <TableCell className="align-top">
                        <StatusPill ok={isOk} label={status} />
                      </TableCell>
                      <TableCell className="align-top">
                        <div className="text-sm font-mono whitespace-nowrap">
                          <div>V: {formatNumber(item.views)}</div>
                          <div>L: {formatNumber(item.likes)} • C: {formatNumber(item.comments)}</div>
                        </div>
                      </TableCell>
                      <TableCell className="align-top">
                        <div className="flex flex-col gap-2">
                          {item.result_id ? (
                            <div className="flex items-center gap-2">
                              <Select
                                value={intervalDraft[item.result_id] ?? String(item.analyze_interval_minutes ?? 60)}
                                onValueChange={(v) => {
                                  setIntervalDraft((s) => ({ ...s, [item.result_id!]: v }));
                                  const raw = parseInt(v, 10);
                                  const interval = Number.isNaN(raw) ? 60 : Math.max(0, Math.min(1440, raw));
                                  setSaving(item.result_id);
                                  fetch(`${API_BASE}/video-results/${item.result_id}`, {
                                    method: "PATCH",
                                    headers: { "Content-Type": "application/json" },
                                    body: JSON.stringify({ analyze_interval_minutes: interval }),
                                  })
                                    .then((r) => (r.ok ? r.json() : Promise.reject(new Error("Ошибка сохранения"))))
                                    .then(() => load())
                                    .catch((e) => setError(e.message))
                                    .finally(() => setSaving(null));
                                }}
                              >
                                <SelectTrigger className="w-[190px]" disabled={saving === item.result_id}>
                                  <SelectValue />
                                </SelectTrigger>
                                <SelectContent>
                                  <SelectItem value="0">Выкл</SelectItem>
                                  <SelectItem value="5">Каждые 5 мин</SelectItem>
                                  <SelectItem value="15">Каждые 15 мин</SelectItem>
                                  <SelectItem value="30">Каждые 30 мин</SelectItem>
                                  <SelectItem value="60">Каждый час</SelectItem>
                                  <SelectItem value="120">Каждые 2 часа</SelectItem>
                                  <SelectItem value="240">Каждые 4 часа</SelectItem>
                                  <SelectItem value="1440">Раз в день</SelectItem>
                                </SelectContent>
                              </Select>

                              <Button
                                variant="outline"
                                size="sm"
                                disabled={saving === item.result_id}
                                onClick={() => {
                                  setSaving(item.result_id);
                                  fetch(`${API_BASE}/video-results/${item.result_id}/analyze-now`, { method: "POST" })
                                    .then((r) => (r.ok ? r.json() : Promise.reject(new Error("Ошибка анализа"))))
                                    .then(() => load())
                                    .catch((e) => setError(e.message))
                                    .finally(() => setSaving(null));
                                }}
                              >
                                Обновить
                              </Button>
                            </div>
                          ) : (
                            <span className="text-muted-foreground text-sm">—</span>
                          )}

                          <div className="text-xs text-muted-foreground">
                            <div>Анализ: {formatDate(item.last_analyzed_at)}</div>
                            <div>Выдано: {formatDate(item.assigned_at)}</div>
                            <div>Публикация: {formatDate(item.result_created_at || item.completed_at)}</div>
                          </div>
                        </div>
                      </TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}
    </div>
  );
}

