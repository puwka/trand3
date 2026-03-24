import { useEffect, useState } from "react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { API_BASE } from "@/lib/utils";
import { Plus, Trash2, Pencil } from "lucide-react";

interface Source {
  id: string;
  platform: string;
  url: string;
  status: string;
  parse_interval_minutes?: number | null;
  last_parsed_at?: string | null;
  avg_views_last_20?: number | null;
  avg_views_last_20_count?: number | null;
  avg_views_last_20_updated_at?: string | null;
}

interface ConfigStatus {
  youtube: boolean;
  apify: boolean;
  use_apify?: boolean;
  apify_actors?: {
    tiktok?: string;
    reels?: string;
    youtube?: string;
  };
  google_sheets: boolean;
  dry_run: boolean;
  debug: boolean;
}

function StatusBadge({
  label,
  ok,
  hint = "",
}: {
  label: string;
  ok: boolean;
  hint?: string;
}) {
  return (
    <div className="flex items-center gap-2">
      <span
        className={`inline-flex h-2 w-2 rounded-full ${ok ? "bg-green-500" : "bg-muted"}`}
        title={hint || (ok ? "OK" : "Выкл")}
      />
      <span className="text-sm">{label}</span>
      {hint && <span className="text-xs text-muted-foreground">({hint})</span>}
    </div>
  );
}

const PLATFORMS: { value: string; label: string }[] = [
  { value: "tiktok", label: "TikTok" },
  { value: "reels", label: "Reels (Instagram)" },
  { value: "shorts", label: "Shorts (YouTube)" },
  { value: "vk", label: "VK Клипы" },
];

function formatParseInterval(minutes: number | null | undefined): string {
  if (minutes == null || minutes <= 0) return "Выкл";
  if (minutes === 60) return "Каждый час";
  if (minutes === 1) return "Каждую минуту";
  return `Каждые ${minutes} мин`;
}

function formatNumber(value: number | null | undefined): string {
  if (value == null) return "—";
  return new Intl.NumberFormat("ru-RU").format(value);
}

export default function SettingsPage() {
  const [sources, setSources] = useState<Source[]>([]);
  const [configStatus, setConfigStatus] = useState<ConfigStatus | null>(null);
  const [parserConfig, setParserConfig] = useState<Record<string, number> | null>(null);
  const [minViews, setMinViews] = useState<string>("");
  const [savingMinViews, setSavingMinViews] = useState(false);
  const [refreshingSourceId, setRefreshingSourceId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const loadData = () => {
    Promise.all([
      fetch(`${API_BASE}/sources`).then((r) => r.json()),
      fetch(`${API_BASE}/config/status`).then((r) => r.json()),
      fetch(`${API_BASE}/config/parser`).then((r) => r.json()),
      fetch(`${API_BASE}/config/min-views-threshold`).then((r) => r.json()),
    ])
      .then(([s, cfg, parser, mv]) => {
        setSources(s);
        setConfigStatus(cfg);
        setParserConfig(parser);
        const v = mv?.min_views_threshold;
        setMinViews(typeof v === "number" && Number.isFinite(v) ? String(v) : "");
      })
      .finally(() => setLoading(false));
  };

  useEffect(loadData, []);

  const deleteSource = (id: string) => {
    fetch(`${API_BASE}/sources/${id}`, { method: "DELETE" }).then(() => loadData());
  };

  const refreshSourceAvgViews = (id: string) => {
    setRefreshingSourceId(id);
    fetch(`${API_BASE}/sources/${id}/refresh-avg-views`, { method: "POST" })
      .then((r) => (r.ok ? r.json() : Promise.reject()))
      .then(() => loadData())
      .finally(() => setRefreshingSourceId(null));
  };

  if (loading) {
    return (
      <div className="flex items-center justify-center py-20">
        <div className="text-muted-foreground">Загрузка настроек…</div>
      </div>
    );
  }

  return (
    <div className="space-y-10">
      <div>
        <h2 className="text-2xl font-bold tracking-tight">Настройки</h2>
        <p className="text-muted-foreground">
          Управление источниками для отслеживания трендов.
        </p>
      </div>

      {/* Parser settings */}
      {parserConfig && (
        <Card>
          <CardHeader>
            <CardTitle>Парсер</CardTitle>
            <CardDescription>
              Лимиты и таймауты. Меняются в .env: MAX_RESULTS_PER_PLATFORM, REQUEST_TIMEOUT, RETRY_COUNT, APIFY_TIMEOUT_SECS
            </CardDescription>
          </CardHeader>
          <CardContent>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 text-sm">
              <div>
                <span className="text-muted-foreground">Лимит на платформу</span>
                <p className="font-medium">{parserConfig.max_results_per_platform ?? 20}</p>
              </div>
              <div>
                <span className="text-muted-foreground">Таймаут (сек)</span>
                <p className="font-medium">{parserConfig.request_timeout ?? 30}</p>
              </div>
              <div>
                <span className="text-muted-foreground">Повторов</span>
                <p className="font-medium">{parserConfig.retry_count ?? 3}</p>
              </div>
              <div>
                <span className="text-muted-foreground">Apify таймаут (сек)</span>
                <p className="font-medium">{parserConfig.apify_timeout_secs ?? 60}</p>
              </div>
            </div>

            <div className="mt-6 grid gap-2 max-w-[360px]">
              <Label>Минимум просмотров для парсинга</Label>
              <div className="flex gap-2">
                <Input
                  type="number"
                  min={0}
                  placeholder="например: 300000"
                  value={minViews}
                  onChange={(e) => setMinViews(e.target.value.replace(/[^\d]/g, "") || "0")}
                />
                <Button
                  onClick={() => {
                    const raw = minViews === "" ? 0 : parseInt(minViews, 10);
                    const v = Number.isNaN(raw) ? 0 : Math.max(0, raw);
                    setSavingMinViews(true);
                    fetch(`${API_BASE}/config/min-views-threshold`, {
                      method: "PATCH",
                      headers: { "Content-Type": "application/json" },
                      body: JSON.stringify({ min_views_threshold: v }),
                    })
                      .then((r) => (r.ok ? r.json() : Promise.reject()))
                      .then((data) => {
                        const nv = data?.min_views_threshold;
                        setMinViews(typeof nv === "number" ? String(nv) : String(v));
                      })
                      .finally(() => setSavingMinViews(false));
                  }}
                  disabled={savingMinViews}
                >
                  {savingMinViews ? "Сохранение…" : "Сохранить"}
                </Button>
              </div>
              <p className="text-xs text-muted-foreground">
                0 — отключить фильтр (парсить всё). Рекомендуемо: 300000.
              </p>
            </div>
          </CardContent>
        </Card>
      )}

      {/* Config status */}
      {configStatus && (
        <Card>
          <CardHeader>
            <CardTitle>Статус интеграций</CardTitle>
            <CardDescription>Текущие настройки приложения (меняются в .env)</CardDescription>
          </CardHeader>
          <CardContent>
            <div className="flex flex-wrap gap-4">
              <StatusBadge label="YouTube" ok={configStatus.youtube} />
              <StatusBadge label="Apify (TikTok, Reels)" ok={configStatus.apify} />
              <StatusBadge label="Google Таблицы" ok={configStatus.google_sheets} />
              <StatusBadge label="DRY_RUN" ok={!configStatus.dry_run} hint={configStatus.dry_run ? "запись отключена" : ""} />
              <StatusBadge label="DEBUG" ok={configStatus.debug} hint={configStatus.debug ? "включён" : ""} />
            </div>
            <div className="mt-4 text-xs text-muted-foreground space-y-1">
              <div>USE_APIFY: {configStatus.use_apify ? "true" : "false"}</div>
              <div>APIFY_TIKTOK_ACTOR: {configStatus.apify_actors?.tiktok || "—"}</div>
              <div>APIFY_REELS_ACTOR: {configStatus.apify_actors?.reels || "—"}</div>
              <div>APIFY_YOUTUBE_ACTOR: {configStatus.apify_actors?.youtube || "—"}</div>
            </div>
          </CardContent>
        </Card>
      )}

      {/* Sources */}
      <Card>
        <CardHeader className="flex flex-row items-center justify-between">
          <div>
            <CardTitle>Источники</CardTitle>
            <CardDescription>Каналы или профили для мониторинга коротких видео.</CardDescription>
          </div>
          <AddSourceDialog onAdded={loadData} />
        </CardHeader>
        <CardContent>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Платформа</TableHead>
                <TableHead>URL</TableHead>
                <TableHead>Средние просмотры (20)</TableHead>
                <TableHead>Автопарсинг</TableHead>
                <TableHead>Статус</TableHead>
                <TableHead className="w-[180px]"></TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {sources.length === 0 ? (
                <TableRow>
                  <TableCell colSpan={6} className="text-center text-muted-foreground py-8">
                    Нет источников. Добавьте первый.
                  </TableCell>
                </TableRow>
              ) : (
                sources.map((s) => (
                  <TableRow key={s.id}>
                    <TableCell className="font-medium">
                      {PLATFORMS.find((p) => p.value === s.platform)?.label ?? s.platform}
                    </TableCell>
                    <TableCell className="max-w-[300px] truncate">{s.url}</TableCell>
                    <TableCell className="text-sm">
                      <div className="font-medium">{formatNumber(s.avg_views_last_20)}</div>
                      <div className="text-xs text-muted-foreground">
                        {s.avg_views_last_20_count ? `по ${s.avg_views_last_20_count} видео` : "данных пока нет"}
                      </div>
                    </TableCell>
                    <TableCell className="text-sm text-muted-foreground">
                      {formatParseInterval(s.parse_interval_minutes ?? 30)}
                    </TableCell>
                    <TableCell>
                      <Button
                        variant={s.status === "active" ? "default" : "outline"}
                        size="sm"
                        onClick={() =>
                          fetch(`${API_BASE}/sources/${s.id}`, {
                            method: "PATCH",
                            headers: { "Content-Type": "application/json" },
                            body: JSON.stringify({ status: s.status === "active" ? "inactive" : "active" }),
                          }).then(() => loadData())
                        }
                      >
                        {s.status === "active" ? "Активен" : "Неактивен"}
                      </Button>
                    </TableCell>
                    <TableCell className="flex gap-1">
                      <Button
                        variant="outline"
                        size="sm"
                        disabled={refreshingSourceId === s.id}
                        onClick={() => refreshSourceAvgViews(s.id)}
                      >
                        {refreshingSourceId === s.id ? "Обновление…" : "Обновить"}
                      </Button>
                      <EditSourceDialog source={s} onSaved={loadData} />
                      <Button
                        variant="ghost"
                        size="icon"
                        onClick={() => deleteSource(s.id)}
                        className="text-destructive hover:text-destructive"
                      >
                        <Trash2 className="h-4 w-4" />
                      </Button>
                    </TableCell>
                  </TableRow>
                ))
              )}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

    </div>
  );
}

function EditSourceDialog({ source, onSaved }: { source: Source; onSaved: () => void }) {
  const [open, setOpen] = useState(false);
  const [platform, setPlatform] = useState(source.platform);
  const [url, setUrl] = useState(source.url);
  const [parseInterval, setParseInterval] = useState<string>(
    String(source.parse_interval_minutes ?? 30)
  );
  const [submitting, setSubmitting] = useState(false);
  useEffect(() => {
    if (open) {
      setPlatform(source.platform);
      setUrl(source.url);
      setParseInterval(String(source.parse_interval_minutes ?? 30));
    }
  }, [open, source.platform, source.url, source.parse_interval_minutes]);

  const submit = () => {
    if (!url.trim()) return;
    setSubmitting(true);
    const raw = parseInterval === "" ? 30 : parseInt(parseInterval, 10);
    const interval = Number.isNaN(raw) ? 30 : Math.max(0, Math.min(1440, raw));
    fetch(`${API_BASE}/sources/${source.id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        platform,
        url: url.trim(),
        parse_interval_minutes: interval,
      }),
    })
      .then((r) => (r.ok ? r.json() : Promise.reject()))
      .then(() => {
        setOpen(false);
        onSaved();
      })
      .finally(() => setSubmitting(false));
  };

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button variant="ghost" size="icon">
          <Pencil className="h-4 w-4" />
        </Button>
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Редактировать источник</DialogTitle>
        </DialogHeader>
        <div className="grid gap-4 py-4">
          <div className="grid gap-2">
            <Label>Платформа</Label>
            <Select value={platform} onValueChange={setPlatform}>
              <SelectTrigger>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {PLATFORMS.map((p) => (
                  <SelectItem key={p.value} value={p.value}>
                    {p.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div className="grid gap-2">
            <Label>URL</Label>
            <Input value={url} onChange={(e) => setUrl(e.target.value)} />
          </div>
          <div className="grid gap-2">
            <Label>Автопарсинг (минут)</Label>
            <Input
              type="number"
              min={0}
              max={1440}
              placeholder="0 = выкл"
              value={parseInterval}
              onChange={(e) => setParseInterval(e.target.value.replace(/\D/g, "") || "0")}
            />
            <p className="text-xs text-muted-foreground">
              0 — выкл. Или укажите интервал в минутах (1–1440).
            </p>
          </div>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => setOpen(false)}>
            Отмена
          </Button>
          <Button onClick={submit} disabled={submitting || !url.trim()}>
            Сохранить
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function AddSourceDialog({ onAdded }: { onAdded: () => void }) {
  const [open, setOpen] = useState(false);
  const [platform, setPlatform] = useState("shorts");
  const [urlsText, setUrlsText] = useState("");
  const [parseInterval, setParseInterval] = useState("30");
  const [submitting, setSubmitting] = useState(false);

  const submit = () => {
    const urls = urlsText
      .split(/\r?\n/)
      .map((v) => v.trim())
      .filter(Boolean);
    if (urls.length === 0) return;
    setSubmitting(true);
    const raw = parseInt(parseInterval, 10);
    const interval = Number.isNaN(raw) ? 30 : Math.max(0, Math.min(1440, raw));
    fetch(`${API_BASE}/sources/bulk`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        platform,
        urls,
        status: "active",
        parse_interval_minutes: interval,
      }),
    })
      .then((r) => (r.ok ? r.json() : Promise.reject()))
      .then(() => {
        setOpen(false);
        setUrlsText("");
        setParseInterval("30");
        onAdded();
      })
      .finally(() => setSubmitting(false));
  };

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button size="sm">
          <Plus className="h-4 w-4 mr-2" />
          Добавить источник
        </Button>
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Добавить источник</DialogTitle>
          <DialogDescription>
            URL канала или профиля для мониторинга коротких видео.
          </DialogDescription>
        </DialogHeader>
        <div className="grid gap-4 py-4">
          <div className="grid gap-2">
            <Label>Платформа</Label>
            <Select value={platform} onValueChange={setPlatform}>
              <SelectTrigger>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {PLATFORMS.map((p) => (
                  <SelectItem key={p.value} value={p.value}>
                    {p.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div className="grid gap-2">
            <Label>URL-ы каналов (по одному на строку)</Label>
            <textarea
              placeholder={
                platform === "shorts"
                  ? "https://youtube.com/@username\nhttps://youtube.com/channel/UC..."
                  : platform === "tiktok"
                    ? "https://tiktok.com/@username\nhttps://tiktok.com/@another"
                    : platform === "reels"
                      ? "https://instagram.com/username\nhttps://instagram.com/another"
                      : "https://vk.com/clip-..."
              }
              value={urlsText}
              onChange={(e) => setUrlsText(e.target.value)}
              className="min-h-[140px] rounded-md border border-input bg-background px-3 py-2 text-sm"
            />
            <p className="text-xs text-muted-foreground">Дубликаты автоматически пропускаются.</p>
          </div>
          <div className="grid gap-2">
            <Label>Автопарсинг (минут)</Label>
            <Input
              type="number"
              min={0}
              max={1440}
              placeholder="0 = выкл"
              value={parseInterval}
              onChange={(e) => setParseInterval(e.target.value.replace(/\D/g, "") || "0")}
            />
            <p className="text-xs text-muted-foreground">
              0 — выкл. Или укажите интервал в минутах (1–1440).
            </p>
          </div>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => setOpen(false)}>
            Отмена
          </Button>
          <Button onClick={submit} disabled={submitting || !urlsText.trim()}>
            Добавить
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
