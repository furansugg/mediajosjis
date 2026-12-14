import { useEffect, useState } from "react";
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Cpu,
  KeyRound,
  Loader2,
  RefreshCw,
  Save,
  Settings,
  Stamp,
  Trash2,
  Upload,
  Youtube,
  XCircle,
} from "lucide-react";
import { api } from "../api/client";
import { ModelPicker } from "../components/ModelPicker";
import type {
  AppSettingsDTO,
  HealthReport,
  ModelInfo,
  WatermarkConfig,
  WatermarkPosition,
  YouTubeAuthStatus,
} from "../types";

interface SettingsPageProps {
  settings: AppSettingsDTO;
  models: ModelInfo[];
  health: HealthReport | null;
  ytStatus: YouTubeAuthStatus | null;
  onSettingsSaved: (next: AppSettingsDTO) => void;
  onRefreshAll: () => Promise<void>;
}

const WM_POSITIONS: { value: WatermarkPosition; label: string; previewClass: string }[] = [
  { value: "top_left", label: "Top Left", previewClass: "top-[7%] left-[6%]" },
  { value: "top_center", label: "Top Center", previewClass: "top-[7%] left-1/2 -translate-x-1/2" },
  { value: "top_right", label: "Top Right", previewClass: "top-[7%] right-[6%]" },
  { value: "bottom_left", label: "Bottom Left", previewClass: "bottom-[18%] left-[6%]" },
  { value: "bottom_right", label: "Bottom Right", previewClass: "bottom-[18%] right-[14%]" },
  { value: "center", label: "Center", previewClass: "top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2" },
];

export function SettingsPage({
  settings,
  models,
  health,
  ytStatus,
  onSettingsSaved,
  onRefreshAll,
}: SettingsPageProps) {
  const [form, setForm] = useState<AppSettingsDTO>(settings);
  const [localModels, setLocalModels] = useState<ModelInfo[]>(models);
  const [saving, setSaving] = useState(false);
  const [testing9r, setTesting9r] = useState(false);
  const [notice, setNotice] = useState<{ type: "ok" | "err"; text: string } | null>(null);
  const [wmCache, setWmCache] = useState(Date.now());

  useEffect(() => {
    setForm(settings);
  }, [settings]);

  useEffect(() => {
    setLocalModels(models);
  }, [models]);

  // Auto-refresh YouTube status after OAuth popup completes
  useEffect(() => {
    const onMsg = (ev: MessageEvent) => {
      if (ev.data?.type === "youtube-oauth-done") {
        onRefreshAll();
        setNotice({ type: "ok", text: "YouTube channel connected!" });
      }
    };
    window.addEventListener("message", onMsg);
    return () => window.removeEventListener("message", onMsg);
  }, [onRefreshAll]);

  const handleSave = async () => {
    setSaving(true);
    setNotice(null);
    try {
      const updated = await api.updateSettings(form);
      onSettingsSaved(updated);
      setNotice({ type: "ok", text: "Settings berhasil disimpan." });
      await onRefreshAll();
    } catch (err) {
      setNotice({ type: "err", text: err instanceof Error ? err.message : String(err) });
    } finally {
      setSaving(false);
    }
  };

  const handleTest9Router = async () => {
    setTesting9r(true);
    setNotice(null);
    try {
      const list = await api.listModels(form.llm_base_url, form.llm_api_key);
      setLocalModels(list);
      setNotice({
        type: "ok",
        text: `Berhasil terhubung ke 9router! Ditemukan ${list.length} model/combo.`,
      });
    } catch (err) {
      setNotice({ type: "err", text: err instanceof Error ? err.message : String(err) });
    } finally {
      setTesting9r(false);
    }
  };

  const handleUploadWatermark = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setNotice(null);
    try {
      await api.uploadWatermarkImage(file);
      setWmCache(Date.now());
      setForm((prev) => ({
        ...prev,
        has_watermark_image: true,
        default_watermark: {
          ...prev.default_watermark,
          enabled: true,
          type: "image",
        },
      }));
      setNotice({ type: "ok", text: "Logo watermark PNG berhasil diunggah." });
      await onRefreshAll();
    } catch (err) {
      setNotice({ type: "err", text: err instanceof Error ? err.message : String(err) });
    } finally {
      e.target.value = "";
    }
  };

  const handleDeleteWatermark = async () => {
    await api.deleteWatermarkImage();
    setForm((prev) => ({
      ...prev,
      has_watermark_image: false,
      default_watermark:
        prev.default_watermark.type === "image"
          ? { ...prev.default_watermark, enabled: false, type: "none" }
          : prev.default_watermark,
    }));
    await onRefreshAll();
  };

  const handleUploadSecrets = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setNotice(null);
    try {
      await api.uploadClientSecrets(file);
      setNotice({
        type: "ok",
        text: "client_secrets.json tersimpan! Sekarang klik 'Connect YouTube Channel'.",
      });
      await onRefreshAll();
    } catch (err) {
      setNotice({ type: "err", text: err instanceof Error ? err.message : String(err) });
    } finally {
      e.target.value = "";
    }
  };

  const handleImportToken = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setNotice(null);
    try {
      await api.importYoutubeToken(file);
      setNotice({ type: "ok", text: "youtube_token.json berhasil diimpor!" });
      await onRefreshAll();
    } catch (err) {
      setNotice({ type: "err", text: err instanceof Error ? err.message : String(err) });
    } finally {
      e.target.value = "";
    }
  };

  const handleConnectYouTube = async () => {
    setNotice(null);
    try {
      const { auth_url } = await api.youtubeLoginUrl();
      window.open(auth_url, "mediajosjis-yt-oauth", "width=560,height=700");
    } catch (err) {
      setNotice({ type: "err", text: err instanceof Error ? err.message : String(err) });
    }
  };

  const handleDisconnectYouTube = async () => {
    await api.youtubeDisconnect();
    setNotice({ type: "ok", text: "Koneksi YouTube diputuskan." });
    await onRefreshAll();
  };

  const updateWm = (patch: Partial<WatermarkConfig>) => {
    setForm((prev) => ({
      ...prev,
      default_watermark: { ...prev.default_watermark, ...patch },
    }));
  };

  const activePosMeta =
    WM_POSITIONS.find((p) => p.value === form.default_watermark.position) ?? WM_POSITIONS[2];

  return (
    <div className="space-y-6 max-w-5xl">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-xl font-bold text-white flex items-center gap-2">
            <Settings className="w-5 h-5 text-violet-400" />
            Settings, Watermark Studio &amp; Integrations
          </h2>
          <p className="text-xs text-zinc-400 mt-0.5">
            Konfigurasi 9router lokal, Watermark default, OAuth YouTube Shorts, dan cek kesehatan
            sistem.
          </p>
        </div>
        <button
          onClick={handleSave}
          disabled={saving}
          className="inline-flex items-center gap-2 rounded-xl bg-violet-600 hover:bg-violet-500 px-4 py-2.5 text-xs font-semibold text-white disabled:opacity-50 transition"
        >
          {saving ? <Loader2 className="w-4 h-4 animate-spin" /> : <Save className="w-4 h-4" />}
          Save Settings
        </button>
      </div>

      {notice && (
        <div
          className={`rounded-xl border px-4 py-3 text-xs flex items-center gap-2 ${
            notice.type === "ok"
              ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
              : "border-red-500/30 bg-red-500/10 text-red-300"
          }`}
        >
          {notice.type === "ok" ? (
            <CheckCircle2 className="w-4 h-4 shrink-0" />
          ) : (
            <XCircle className="w-4 h-4 shrink-0" />
          )}
          <span>{notice.text}</span>
        </div>
      )}

      {/* 1. 9Router Local Proxy */}
      <section className="rounded-2xl border border-zinc-800 bg-zinc-900/60 p-5 space-y-4">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Cpu className="w-4 h-4 text-violet-400" />
            <h3 className="text-sm font-semibold text-white">9Router Local AI Proxy</h3>
          </div>
          <button
            type="button"
            onClick={handleTest9Router}
            disabled={testing9r}
            className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-700 bg-zinc-900 px-3 py-1.5 text-xs text-zinc-200 hover:bg-zinc-800 transition"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${testing9r ? "animate-spin" : ""}`} />
            Test &amp; Refresh Models
          </button>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
          <div>
            <label className="block text-zinc-400 mb-1">Base URL (OpenAI-compatible)</label>
            <input
              value={form.llm_base_url}
              onChange={(e) => setForm({ ...form, llm_base_url: e.target.value })}
              placeholder="http://localhost:20128/v1"
              className="w-full rounded-lg border border-zinc-800 bg-zinc-950 px-3 py-2 font-mono text-zinc-100"
            />
          </div>
          <div>
            <label className="block text-zinc-400 mb-1">API Key (opsional untuk 9router)</label>
            <input
              type="password"
              value={form.llm_api_key}
              onChange={(e) => setForm({ ...form, llm_api_key: e.target.value })}
              placeholder="9router"
              className="w-full rounded-lg border border-zinc-800 bg-zinc-950 px-3 py-2 font-mono text-zinc-100"
            />
          </div>
          <div className="md:col-span-2">
            <label className="block text-zinc-400 mb-1">
              Default Model / Combo ({localModels.length} tersedia)
            </label>
            <ModelPicker
              models={localModels}
              value={form.llm_default_model}
              onChange={(v) => setForm({ ...form, llm_default_model: v })}
              onRefresh={handleTest9Router}
              refreshing={testing9r}
            />
          </div>
        </div>
      </section>

      {/* 2. Watermark Studio */}
      <section className="rounded-2xl border border-zinc-800 bg-zinc-900/60 p-5 space-y-4">
        <div className="flex items-center gap-2">
          <Stamp className="w-4 h-4 text-fuchsia-400" />
          <h3 className="text-sm font-semibold text-white">Watermark Studio (Shorts-Safe)</h3>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
          <div className="md:col-span-2 space-y-4 text-xs">
            {/* Mode Selector */}
            <div className="grid grid-cols-3 gap-2">
              {(
                [
                  { id: "none", label: "Nonaktif" },
                  { id: "text", label: "Watermark Teks" },
                  { id: "image", label: "Logo PNG" },
                ] as const
              ).map((opt) => {
                const active =
                  opt.id === "none"
                    ? !form.default_watermark.enabled || form.default_watermark.type === "none"
                    : form.default_watermark.enabled && form.default_watermark.type === opt.id;
                return (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() =>
                      updateWm({
                        enabled: opt.id !== "none",
                        type: opt.id,
                      })
                    }
                    className={`rounded-xl border px-3 py-2.5 font-medium transition ${
                      active
                        ? "border-fuchsia-500 bg-fuchsia-500/15 text-fuchsia-200"
                        : "border-zinc-800 bg-zinc-950 text-zinc-400 hover:text-zinc-200"
                    }`}
                  >
                    {opt.label}
                  </button>
                );
              })}
            </div>

            {form.default_watermark.enabled && form.default_watermark.type === "text" && (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-zinc-400 mb-1">Teks Watermark</label>
                  <input
                    value={form.default_watermark.text}
                    onChange={(e) => updateWm({ text: e.target.value })}
                    placeholder="@mediajosjis"
                    className="w-full rounded-lg border border-zinc-800 bg-zinc-950 px-3 py-2 text-white"
                  />
                </div>
                <div>
                  <label className="block text-zinc-400 mb-1">
                    Ukuran Font ({form.default_watermark.font_size}px)
                  </label>
                  <input
                    type="range"
                    min={18}
                    max={84}
                    value={form.default_watermark.font_size}
                    onChange={(e) => updateWm({ font_size: Number(e.target.value) })}
                    className="w-full accent-fuchsia-500 mt-2"
                  />
                </div>
              </div>
            )}

            {form.default_watermark.enabled && form.default_watermark.type === "image" && (
              <div className="space-y-3">
                <div className="flex flex-wrap items-center gap-3">
                  <label className="inline-flex items-center gap-2 rounded-lg border border-zinc-700 bg-zinc-950 px-3.5 py-2 text-zinc-200 hover:border-fuchsia-500 cursor-pointer transition">
                    <Upload className="w-3.5 h-3.5" />
                    Upload Logo PNG / WebP
                    <input
                      type="file"
                      accept="image/png,image/webp,image/jpeg"
                      onChange={handleUploadWatermark}
                      className="hidden"
                    />
                  </label>
                  {form.has_watermark_image && (
                    <button
                      type="button"
                      onClick={handleDeleteWatermark}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-red-500/30 bg-red-500/10 px-3 py-2 text-red-300 hover:bg-red-500/20 transition"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                      Hapus Logo
                    </button>
                  )}
                </div>
                <div>
                  <label className="block text-zinc-400 mb-1">
                    Lebar Logo ({form.default_watermark.scale_pct}% dari lebar 1080px)
                  </label>
                  <input
                    type="range"
                    min={5}
                    max={45}
                    value={form.default_watermark.scale_pct}
                    onChange={(e) => updateWm({ scale_pct: Number(e.target.value) })}
                    className="w-full accent-fuchsia-500"
                  />
                </div>
              </div>
            )}

            {form.default_watermark.enabled && (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label className="block text-zinc-400 mb-1.5">Posisi (Shorts-Safe)</label>
                  <div className="grid grid-cols-3 gap-1.5">
                    {WM_POSITIONS.map((p) => (
                      <button
                        key={p.value}
                        type="button"
                        onClick={() => updateWm({ position: p.value })}
                        className={`rounded-lg border px-2 py-1.5 text-[11px] transition ${
                          form.default_watermark.position === p.value
                            ? "border-fuchsia-500 bg-fuchsia-500/15 text-fuchsia-200"
                            : "border-zinc-800 bg-zinc-950 text-zinc-400 hover:text-white"
                        }`}
                      >
                        {p.label}
                      </button>
                    ))}
                  </div>
                </div>

                <div>
                  <label className="block text-zinc-400 mb-1.5">
                    Opasitas ({Math.round(form.default_watermark.opacity * 100)}%)
                  </label>
                  <input
                    type="range"
                    min={0.1}
                    max={1}
                    step={0.05}
                    value={form.default_watermark.opacity}
                    onChange={(e) => updateWm({ opacity: Number(e.target.value) })}
                    className="w-full accent-fuchsia-500 mt-2"
                  />
                </div>
              </div>
            )}
          </div>

          {/* 9:16 Live Safe-Zone Preview */}
          <div className="flex flex-col items-center">
            <div className="aspect-[9/16] w-36 rounded-2xl border border-zinc-700 bg-gradient-to-b from-zinc-900 via-zinc-950 to-black relative overflow-hidden shadow-inner">
              {/* Simulated Shorts UI overlay zones */}
              <div className="absolute right-1.5 bottom-12 w-3.5 h-16 rounded-full bg-zinc-800/60" />
              <div className="absolute left-2 right-7 bottom-2.5 h-6 rounded bg-zinc-800/50" />
              <div className="absolute inset-x-3 bottom-[20%] text-center text-[8px] font-bold text-amber-300/80 tracking-wide">
                SUBTITLE ZONE
              </div>

              {form.default_watermark.enabled &&
                form.default_watermark.type === "text" &&
                form.default_watermark.text && (
                  <div
                    className={`absolute ${activePosMeta.previewClass} font-bold text-white drop-shadow whitespace-nowrap`}
                    style={{
                      opacity: form.default_watermark.opacity,
                      fontSize: `${Math.max(8, Math.round(form.default_watermark.font_size / 3.8))}px`,
                    }}
                  >
                    {form.default_watermark.text}
                  </div>
                )}

              {form.default_watermark.enabled &&
                form.default_watermark.type === "image" &&
                form.has_watermark_image && (
                  <img
                    src={`/api/media/watermark?v=${wmCache}`}
                    alt="Watermark"
                    className={`absolute ${activePosMeta.previewClass} object-contain`}
                    style={{
                      opacity: form.default_watermark.opacity,
                      width: `${form.default_watermark.scale_pct}%`,
                    }}
                  />
                )}
            </div>
            <span className="mt-2 text-[10px] text-zinc-500">9:16 Shorts Safe-Zone Preview</span>
          </div>
        </div>
      </section>

      {/* 3. YouTube Data API v3 Connection */}
      <section className="rounded-2xl border border-zinc-800 bg-zinc-900/60 p-5 space-y-4">
        <div className="flex items-center justify-between flex-wrap gap-2">
          <div className="flex items-center gap-2">
            <Youtube className="w-5 h-5 text-red-500" />
            <h3 className="text-sm font-semibold text-white">
              YouTube Shorts Auto-Upload (Data API v3)
            </h3>
          </div>
          {ytStatus?.authenticated && (
            <button
              type="button"
              onClick={handleDisconnectYouTube}
              className="rounded-lg border border-red-500/30 bg-red-500/10 px-3 py-1.5 text-xs text-red-300 hover:bg-red-500/20 transition"
            >
              Disconnect
            </button>
          )}
        </div>

        {ytStatus?.authenticated ? (
          <div className="flex items-center gap-3 rounded-xl border border-emerald-500/30 bg-emerald-500/10 p-3.5">
            {ytStatus.channel_thumbnail && (
              <img
                src={ytStatus.channel_thumbnail}
                alt=""
                className="w-10 h-10 rounded-full border border-emerald-500/40"
              />
            )}
            <div>
              <div className="text-sm font-semibold text-emerald-200">
                {ytStatus.channel_title || "YouTube Account Connected"}
              </div>
              <div className="text-xs text-emerald-300/80 font-mono">
                {ytStatus.channel_id || "Ready for auto-upload"}
              </div>
            </div>
          </div>
        ) : (
          <div className="space-y-3 text-xs">
            <div className="rounded-xl border border-amber-500/25 bg-amber-500/5 p-3 text-amber-200/90 flex gap-2.5">
              <AlertTriangle className="w-4 h-4 shrink-0 text-amber-400 mt-0.5" />
              <div className="space-y-1">
                <p>
                  <strong>Redirect URI Google Cloud:</strong>{" "}
                  <code className="bg-black/40 px-1.5 py-0.5 rounded font-mono text-amber-300">
                    {ytStatus?.redirect_uri || "http://127.0.0.1:8000/api/auth/youtube/callback"}
                  </code>
                </p>
                <p className="text-amber-200/75">
                  Catatan YouTube API: OAuth app dalam mode <em>Testing</em> akan mengunci upload ke{" "}
                  <strong>private</strong> hingga diverifikasi Google. Kuota default: 10.000
                  unit/hari (~6 upload/hari). Gunakan <strong>Dry-Run</strong> untuk tes bebas kuota.
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2.5">
              <label className="inline-flex items-center gap-2 rounded-lg border border-zinc-700 bg-zinc-950 px-3.5 py-2 text-zinc-200 hover:border-violet-500 cursor-pointer transition">
                <KeyRound className="w-3.5 h-3.5" />
                {ytStatus?.has_client_secrets
                  ? "Replace client_secrets.json"
                  : "1. Upload client_secrets.json"}
                <input
                  type="file"
                  accept="application/json"
                  onChange={handleUploadSecrets}
                  className="hidden"
                />
              </label>

              <button
                type="button"
                onClick={handleConnectYouTube}
                disabled={!ytStatus?.has_client_secrets}
                className="inline-flex items-center gap-2 rounded-lg bg-red-600 hover:bg-red-500 px-4 py-2 font-semibold text-white disabled:opacity-40 transition"
              >
                <Youtube className="w-4 h-4" />
                2. Connect YouTube Channel
              </button>

              <label
                className="inline-flex items-center gap-2 rounded-lg border border-zinc-800 bg-zinc-950 px-3 py-2 text-zinc-400 hover:text-zinc-200 cursor-pointer transition"
                title="Cocok untuk deploy di Linux VPS: import token hasil login dari PC lokal"
              >
                <Upload className="w-3.5 h-3.5" />
                Import youtube_token.json (VPS)
                <input
                  type="file"
                  accept="application/json"
                  onChange={handleImportToken}
                  className="hidden"
                />
              </label>
            </div>
          </div>
        )}
      </section>

      {/* 4. Rendering Defaults & System Health */}
      <section className="rounded-2xl border border-zinc-800 bg-zinc-900/60 p-5 space-y-4">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Activity className="w-4 h-4 text-emerald-400" />
            <h3 className="text-sm font-semibold text-white">
              Rendering Defaults &amp; System Health
            </h3>
          </div>
          <span className="font-mono text-[11px] text-zinc-500">{health?.platform}</span>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
          <div>
            <label className="block text-zinc-400 mb-1">Subtitle &amp; Watermark Font</label>
            <input
              value={form.subtitle_font}
              onChange={(e) => setForm({ ...form, subtitle_font: e.target.value })}
              placeholder="DejaVu Sans"
              className="w-full rounded-lg border border-zinc-800 bg-zinc-950 px-3 py-2 text-zinc-100"
            />
          </div>
          <div>
            <label className="block text-zinc-400 mb-1">FFmpeg Path</label>
            <input
              value={form.ffmpeg_path}
              onChange={(e) => setForm({ ...form, ffmpeg_path: e.target.value })}
              className="w-full rounded-lg border border-zinc-800 bg-zinc-950 px-3 py-2 font-mono text-zinc-100"
            />
          </div>
          <div>
            <label className="block text-zinc-400 mb-1">FFprobe Path</label>
            <input
              value={form.ffprobe_path}
              onChange={(e) => setForm({ ...form, ffprobe_path: e.target.value })}
              className="w-full rounded-lg border border-zinc-800 bg-zinc-950 px-3 py-2 font-mono text-zinc-100"
            />
          </div>
        </div>

        {health && (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5 pt-2 text-xs">
            {[
              { label: "FFmpeg", chk: health.ffmpeg },
              { label: "FFprobe", chk: health.ffprobe },
              { label: "libass Subtitles", chk: health.libass },
              { label: "yt-dlp", chk: health.yt_dlp },
              { label: "9Router Proxy", chk: health.nine_router },
              { label: "YouTube OAuth", chk: health.youtube_oauth },
            ].map(({ label, chk }) => (
              <div
                key={label}
                className="rounded-xl border border-zinc-800 bg-zinc-950/70 p-3 flex items-start gap-2.5"
              >
                {chk.ok ? (
                  <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
                ) : (
                  <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
                )}
                <div className="min-w-0">
                  <div className="font-semibold text-zinc-200">{label}</div>
                  <div className="text-[11px] text-zinc-400 break-words">{chk.detail}</div>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
