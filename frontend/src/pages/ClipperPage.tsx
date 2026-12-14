import { useEffect, useState } from "react";
import {
  Bot,
  Captions,
  Eye,
  Film,
  Loader2,
  Play,
  RotateCcw,
  ShieldAlert,
  Sparkles,
  Stamp,
  StopCircle,
  UploadCloud,
  Youtube,
} from "lucide-react";
import { api } from "../api/client";
import { ClipCard } from "../components/ClipCard";
import { LogViewer } from "../components/LogViewer";
import { ModelPicker } from "../components/ModelPicker";
import { PipelineStepper } from "../components/PipelineStepper";
import type {
  AppSettingsDTO,
  BgAnimation,
  ClipDTO,
  CropMode,
  JobDetail,
  JobMode,
  ModelInfo,
  PrivacyStatus,
  ProbeVideoResponse,
  SourceCreditConfig,
  SourceCreditPosition,
  WatermarkConfig,
  WatermarkPosition,
} from "../types";

interface ClipperPageProps {
  settings: AppSettingsDTO;
  models: ModelInfo[];
  onRefreshModels: () => Promise<void>;
  refreshingModels: boolean;
  activeJobId: string | null;
  onJobSelected: (jobId: string | null) => void;
  onJobsChanged: () => void;
}

export function ClipperPage({
  settings,
  models,
  onRefreshModels,
  refreshingModels,
  activeJobId,
  onJobSelected,
  onJobsChanged,
}: ClipperPageProps) {
  const [url, setUrl] = useState("");
  const [probing, setProbing] = useState(false);
  const [probe, setProbe] = useState<ProbeVideoResponse | null>(null);
  const [formError, setFormError] = useState<string | null>(null);

  // Job Configuration
  const [clipCount, setClipCount] = useState(settings.default_clip_count);
  const [minDur, setMinDur] = useState(settings.default_min_duration);
  const [maxDur, setMaxDur] = useState(settings.default_max_duration);
  const [cropMode, setCropMode] = useState<CropMode>(settings.default_crop_mode);
  const [bgAnimation, setBgAnimation] = useState<BgAnimation>(
    settings.default_bg_animation === "none" ? "none" : "retro_grid"
  );
  const [subtitleEnabled, setSubtitleEnabled] = useState(settings.default_subtitle_enabled);
  const [watermark, setWatermark] = useState<WatermarkConfig>(settings.default_watermark);
  const [sourceCredit, setSourceCredit] = useState<SourceCreditConfig>(
    settings.default_source_credit || {
      enabled: true,
      prefix: "Source:",
      text: "",
      position: "below_video",
      opacity: 0.85,
      font_size: 30,
      include_in_description: true,
    }
  );
  const [model, setModel] = useState(settings.llm_default_model);
  const [useAi, setUseAi] = useState(true);
  const [smartBoundarySnap, setSmartBoundarySnap] = useState(true);
  const [mode, setMode] = useState<JobMode>("semi_auto");
  const [privacy, setPrivacy] = useState<PrivacyStatus>(settings.default_privacy_status);
  const [dryRun, setDryRun] = useState(settings.default_dry_run);

  // Active Job State
  const [submitting, setSubmitting] = useState(false);
  const [reanalyzing, setReanalyzing] = useState(false);
  const [job, setJob] = useState<JobDetail | null>(null);
  const [bulkUploading, setBulkUploading] = useState(false);

  // Sync defaults when settings refresh on initial load
  useEffect(() => {
    setClipCount(settings.default_clip_count);
    setMinDur(settings.default_min_duration);
    setMaxDur(settings.default_max_duration);
    setCropMode(settings.default_crop_mode);
    setBgAnimation(settings.default_bg_animation === "none" ? "none" : "retro_grid");
    setSubtitleEnabled(settings.default_subtitle_enabled);
    setWatermark(settings.default_watermark);
    if (settings.default_source_credit) setSourceCredit(settings.default_source_credit);
    setModel(settings.llm_default_model);
    setPrivacy(settings.default_privacy_status);
    setDryRun(settings.default_dry_run);
  }, [settings]);

  // Connect to SSE stream whenever activeJobId changes
  useEffect(() => {
    if (!activeJobId) {
      setJob(null);
      return;
    }

    let cancelled = false;
    api
      .getJob(activeJobId)
      .then((d) => {
        if (!cancelled) setJob(d);
      })
      .catch(() => {});

    const es = new EventSource(`/api/jobs/${activeJobId}/events`);
    es.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data);
        if (msg.type === "snapshot" && msg.job) {
          setJob(msg.job);
        } else if (msg.type === "progress") {
          setJob((prev) =>
            prev
              ? {
                  ...prev,
                  progress: msg.progress ?? prev.progress,
                  current_stage: msg.stage ?? prev.current_stage,
                  status: msg.status ?? prev.status,
                }
              : prev
          );
        } else if (msg.type === "log" && msg.log) {
          setJob((prev) =>
            prev
              ? {
                  ...prev,
                  logs: prev.logs.some((l) => l.id === msg.log.id)
                    ? prev.logs
                    : [...prev.logs, msg.log],
                }
              : prev
          );
        } else if (msg.type === "clips" && Array.isArray(msg.clips)) {
          setJob((prev) => (prev ? { ...prev, clips: msg.clips } : prev));
        } else if (msg.type === "status") {
          api.getJob(activeJobId).then((d) => {
            if (!cancelled) setJob(d);
            onJobsChanged();
          });
        }
      } catch {
        // ignore malformed keepalive
      }
    };

    es.onerror = () => {
      es.close();
    };

    return () => {
      cancelled = true;
      es.close();
    };
  }, [activeJobId, onJobsChanged]);

  const handleProbe = async () => {
    if (!url.trim()) return;
    setProbing(true);
    setFormError(null);
    setProbe(null);
    try {
      const res = await api.probeVideo(url.trim());
      setProbe(res);
    } catch (err) {
      setFormError(err instanceof Error ? err.message : String(err));
    } finally {
      setProbing(false);
    }
  };

  const handleStartJob = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!url.trim()) {
      setFormError("Masukkan URL video YouTube terlebih dahulu.");
      return;
    }
    setSubmitting(true);
    setFormError(null);
    try {
      const created = await api.createJob({
        url: url.trim(),
        clip_count: clipCount,
        min_duration: minDur,
        max_duration: maxDur,
        crop_mode: cropMode,
        bg_animation: bgAnimation,
        subtitle_enabled: subtitleEnabled,
        watermark,
        source_credit: sourceCredit,
        model,
        use_ai: useAi,
        mode,
        privacy_status: privacy,
        dry_run: dryRun,
        add_shorts_hashtag: settings.default_add_shorts_hashtag,
        smart_boundary_snap: smartBoundarySnap,
        language_preference: "auto",
      });
      setJob(created);
      onJobSelected(created.id);
      onJobsChanged();
    } catch (err) {
      setFormError(err instanceof Error ? err.message : String(err));
    } finally {
      setSubmitting(false);
    }
  };

  const handleCancel = async () => {
    if (!job) return;
    await api.cancelJob(job.id);
    onJobsChanged();
  };

  const handleReanalyze = async () => {
    if (!job) return;
    setReanalyzing(true);
    setFormError(null);
    try {
      const created = await api.reanalyzeJob(job.id, {
        clip_count: clipCount,
        min_duration: minDur,
        max_duration: maxDur,
        crop_mode: cropMode,
        bg_animation: bgAnimation,
        subtitle_enabled: subtitleEnabled,
        source_credit: sourceCredit,
        model,
        use_ai: useAi,
        smart_boundary_snap: smartBoundarySnap,
        mode,
        dry_run: dryRun,
      });
      setJob(created);
      onJobSelected(created.id);
      onJobsChanged();
    } catch (err) {
      setFormError(err instanceof Error ? err.message : String(err));
    } finally {
      setReanalyzing(false);
    }
  };

  const handleUploadAll = async () => {
    if (!job) return;
    setBulkUploading(true);
    try {
      await api.uploadAllClips(job.id, { privacy_status: privacy, dry_run: dryRun });
      const refreshed = await api.getJob(job.id);
      setJob(refreshed);
      onJobsChanged();
    } catch (err) {
      setFormError(err instanceof Error ? err.message : String(err));
    } finally {
      setBulkUploading(false);
    }
  };

  const handleClipUpdated = (updated: ClipDTO) => {
    setJob((prev) =>
      prev
        ? { ...prev, clips: prev.clips.map((c) => (c.id === updated.id ? updated : c)) }
        : prev
    );
    onJobsChanged();
  };

  const handleClipDiscarded = (clipId: string) => {
    setJob((prev) =>
      prev
        ? {
            ...prev,
            clips: prev.clips.map((c) =>
              c.id === clipId ? { ...c, status: "discarded" } : c
            ),
          }
        : prev
    );
    onJobsChanged();
  };

  const readyClips = job?.clips.filter((c) => c.status === "ready") ?? [];

  return (
    <div className="space-y-6">
      {/* Page Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-xl font-bold text-white flex items-center gap-2">
            <Youtube className="w-6 h-6 text-red-500" />
            YouTube Auto-Clipper &amp; Shorts Uploader
          </h2>
          <p className="text-xs text-zinc-400 mt-0.5">
            Paste link YouTube &rarr; AI 9router pilih momen viral &rarr; Render 9:16 + subtitle +
            watermark &rarr; Review atau Autopilot Upload Shorts.
          </p>
        </div>
      </div>

      {/* Job Creation Form */}
      <form
        onSubmit={handleStartJob}
        className="rounded-2xl border border-zinc-800 bg-zinc-900/60 p-5 space-y-5"
      >
        {/* URL Row */}
        <div className="flex flex-col sm:flex-row gap-2.5">
          <input
            type="url"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            placeholder="https://www.youtube.com/watch?v=... atau https://youtu.be/..."
            className="flex-1 rounded-xl border border-zinc-700/80 bg-zinc-950 px-4 py-3 text-sm text-white placeholder:text-zinc-500 focus:border-violet-500 focus:outline-none"
          />
          <button
            type="button"
            onClick={handleProbe}
            disabled={probing || !url.trim()}
            className="inline-flex items-center justify-center gap-2 rounded-xl border border-zinc-700 bg-zinc-900 px-4 py-3 text-xs font-medium text-zinc-200 hover:bg-zinc-800 disabled:opacity-50 transition"
          >
            {probing ? <Loader2 className="w-4 h-4 animate-spin" /> : <Eye className="w-4 h-4" />}
            Preview Info
          </button>
          <button
            type="submit"
            disabled={submitting || !url.trim()}
            className="inline-flex items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-violet-600 to-fuchsia-600 hover:from-violet-500 hover:to-fuchsia-500 px-5 py-3 text-sm font-semibold text-white shadow-lg shadow-violet-600/20 disabled:opacity-50 transition"
          >
            {submitting ? (
              <Loader2 className="w-4 h-4 animate-spin" />
            ) : (
              <Play className="w-4 h-4 fill-current" />
            )}
            Start Automation
          </button>
        </div>

        {/* Probed Metadata Card */}
        {probe && (
          <div className="flex flex-col sm:flex-row items-start sm:items-center gap-4 rounded-xl border border-zinc-800 bg-zinc-950/80 p-3">
            {probe.thumbnail_url && (
              <img
                src={probe.thumbnail_url}
                alt={probe.title}
                className="w-36 aspect-video rounded-lg object-cover border border-zinc-800 shrink-0"
              />
            )}
            <div className="min-w-0 flex-1 space-y-1">
              <div className="text-sm font-semibold text-white truncate">{probe.title}</div>
              <div className="text-xs text-zinc-400">
                {probe.channel} &bull; {Math.floor(probe.duration_sec / 60)}m{" "}
                {Math.round(probe.duration_sec % 60)}s
              </div>
              <div className="flex flex-wrap gap-1.5 pt-1">
                <span
                  className={`rounded-md px-2 py-0.5 text-[10px] font-medium ${
                    probe.has_manual_captions || probe.has_auto_captions
                      ? "bg-emerald-500/15 text-emerald-300 border border-emerald-500/30"
                      : "bg-amber-500/15 text-amber-300 border border-amber-500/30"
                  }`}
                >
                  {probe.has_manual_captions
                    ? "Manual Captions"
                    : probe.has_auto_captions
                      ? "Auto Captions Ready"
                      : "No Captions (Heatmap Fallback)"}
                </span>
                {probe.has_heatmap && (
                  <span className="rounded-md bg-violet-500/15 border border-violet-500/30 px-2 py-0.5 text-[10px] font-medium text-violet-300">
                    Most Replayed Heatmap Available
                  </span>
                )}
              </div>
            </div>
          </div>
        )}

        {/* Configuration Grid */}
        <div className="grid grid-cols-1 md:grid-cols-2 2xl:grid-cols-4 gap-4 text-xs">
          {/* 1. Clips & Duration */}
          <div className="min-w-0 rounded-xl border border-zinc-800/80 bg-zinc-950/60 p-3.5 space-y-2.5">
            <div className="flex items-center gap-1.5 font-semibold text-zinc-200">
              <Film className="w-3.5 h-3.5 text-violet-400" />
              Clips &amp; Duration
            </div>
            <div className="grid grid-cols-3 gap-2">
              <div>
                <label className="block text-[10px] text-zinc-500 mb-1">Count</label>
                <input
                  type="number"
                  min={1}
                  max={15}
                  value={clipCount}
                  onChange={(e) => setClipCount(Number(e.target.value))}
                  className="w-full rounded-lg border border-zinc-800 bg-zinc-900 px-2 py-1.5 text-white font-mono"
                />
              </div>
              <div>
                <label className="block text-[10px] text-zinc-500 mb-1">Min (s)</label>
                <input
                  type="number"
                  min={5}
                  max={175}
                  value={minDur}
                  onChange={(e) => setMinDur(Number(e.target.value))}
                  className="w-full rounded-lg border border-zinc-800 bg-zinc-900 px-2 py-1.5 text-white font-mono"
                />
              </div>
              <div>
                <label className="block text-[10px] text-zinc-500 mb-1">Max (s)</label>
                <input
                  type="number"
                  min={10}
                  max={180}
                  value={maxDur}
                  onChange={(e) => setMaxDur(Number(e.target.value))}
                  className="w-full rounded-lg border border-zinc-800 bg-zinc-900 px-2 py-1.5 text-white font-mono"
                />
              </div>
            </div>
            <div>
              <label className="block text-[10px] text-zinc-500 mb-1">Framing 9:16</label>
              <div className="grid grid-cols-2 gap-1.5">
                {(["center_crop", "blur_bg"] as CropMode[]).map((cm) => (
                  <button
                    key={cm}
                    type="button"
                    onClick={() => setCropMode(cm)}
                    className={`rounded-lg border px-2 py-1.5 text-[11px] font-medium transition ${
                      cropMode === cm
                        ? "border-violet-500 bg-violet-500/15 text-violet-200"
                        : "border-zinc-800 bg-zinc-900 text-zinc-400 hover:text-zinc-200"
                    }`}
                  >
                    {cm === "center_crop" ? "Center Crop" : "Blur BG"}
                  </button>
                ))}
              </div>
              {cropMode === "blur_bg" && (
                <label className="mt-2 flex items-center justify-between rounded-lg border border-cyan-500/30 bg-cyan-500/10 px-2.5 py-1.5 cursor-pointer">
                  <span className="text-[11px] text-cyan-200">Retro Moving Grid</span>
                  <input
                    type="checkbox"
                    checked={bgAnimation === "retro_grid"}
                    onChange={(e) =>
                      setBgAnimation(e.target.checked ? "retro_grid" : "none")
                    }
                    className="accent-cyan-400"
                  />
                </label>
              )}
            </div>
            <label
              className="flex items-center justify-between rounded-lg border border-zinc-800 bg-zinc-900/70 px-2.5 py-1.5 cursor-pointer"
              title="Otomatis snap start/end ke batas kalimat, jeda bicara, dan hening audio FFmpeg"
            >
              <span className="text-[11px] text-zinc-200">Smart Start/End Snap</span>
              <input
                type="checkbox"
                checked={smartBoundarySnap}
                onChange={(e) => setSmartBoundarySnap(e.target.checked)}
                className="accent-violet-500"
              />
            </label>
          </div>

          {/* 2. Subtitles & Watermark */}
          <div className="min-w-0 rounded-xl border border-zinc-800/80 bg-zinc-950/60 p-3.5 space-y-2.5">
            <div className="flex items-center gap-1.5 font-semibold text-zinc-200">
              <Stamp className="w-3.5 h-3.5 text-fuchsia-400" />
              Subtitles &amp; Watermark
            </div>

            <label className="flex items-center justify-between rounded-lg border border-zinc-800 bg-zinc-900/70 px-2.5 py-2 cursor-pointer">
              <span className="flex items-center gap-2 text-zinc-200">
                <Captions className="w-3.5 h-3.5 text-amber-400" />
                Burned-in Subtitles
              </span>
              <input
                type="checkbox"
                checked={subtitleEnabled}
                onChange={(e) => setSubtitleEnabled(e.target.checked)}
                className="accent-violet-500"
              />
            </label>

            <div className="space-y-2">
              <label className="flex items-center justify-between cursor-pointer">
                <span className="text-zinc-300 font-medium">Enable Watermark</span>
                <input
                  type="checkbox"
                  checked={watermark.enabled}
                  onChange={(e) =>
                    setWatermark((w) => ({
                      ...w,
                      enabled: e.target.checked,
                      type:
                        e.target.checked && w.type === "none"
                          ? settings.has_watermark_image
                            ? "image"
                            : "text"
                          : w.type,
                    }))
                  }
                  className="accent-violet-500"
                />
              </label>

              {watermark.enabled && (
                <div className="space-y-1.5">
                  <div className="grid grid-cols-2 gap-1.5">
                    <select
                      value={watermark.type}
                      onChange={(e) =>
                        setWatermark((w) => ({
                          ...w,
                          type: e.target.value as WatermarkConfig["type"],
                        }))
                      }
                      className="rounded-lg border border-zinc-800 bg-zinc-900 px-2 py-1 text-[11px] text-white"
                    >
                      <option value="text">Text</option>
                      <option value="image" disabled={!settings.has_watermark_image}>
                        PNG Logo {!settings.has_watermark_image ? "(upload in Settings)" : ""}
                      </option>
                    </select>
                    <select
                      value={watermark.position}
                      onChange={(e) =>
                        setWatermark((w) => ({
                          ...w,
                          position: e.target.value as WatermarkPosition,
                        }))
                      }
                      className="rounded-lg border border-zinc-800 bg-zinc-900 px-2 py-1 text-[11px] text-white"
                    >
                      <option value="top_right">Top Right</option>
                      <option value="top_left">Top Left</option>
                      <option value="top_center">Top Center</option>
                      <option value="bottom_left">Bottom Left</option>
                      <option value="bottom_right">Bottom Right</option>
                      <option value="center">Center</option>
                    </select>
                  </div>
                  {watermark.type === "text" && (
                    <input
                      value={watermark.text}
                      onChange={(e) => setWatermark((w) => ({ ...w, text: e.target.value }))}
                      placeholder="@namachannel"
                      className="w-full rounded-lg border border-zinc-800 bg-zinc-900 px-2.5 py-1 text-xs text-white"
                    />
                  )}
                </div>
              )}
            </div>

            {/* Source Channel Credit */}
            <div className="border-t border-zinc-800/80 pt-2 space-y-1.5">
              <label className="flex items-center justify-between cursor-pointer">
                <span className="text-zinc-300 font-medium">Source Channel Credit</span>
                <input
                  type="checkbox"
                  checked={sourceCredit.enabled}
                  onChange={(e) =>
                    setSourceCredit((sc) => ({ ...sc, enabled: e.target.checked }))
                  }
                  className="accent-cyan-400"
                />
              </label>
              {sourceCredit.enabled && (
                <div className="grid grid-cols-2 gap-1.5">
                  <input
                    value={sourceCredit.prefix}
                    onChange={(e) =>
                      setSourceCredit((sc) => ({ ...sc, prefix: e.target.value }))
                    }
                    placeholder="Source:"
                    title="Prefix sebelum nama channel (mis. Source:, SC:, Credit:)"
                    className="rounded-lg border border-zinc-800 bg-zinc-900 px-2 py-1 text-[11px] text-white"
                  />
                  <select
                    value={sourceCredit.position}
                    onChange={(e) =>
                      setSourceCredit((sc) => ({
                        ...sc,
                        position: e.target.value as SourceCreditPosition,
                      }))
                    }
                    className="rounded-lg border border-zinc-800 bg-zinc-900 px-2 py-1 text-[11px] text-white"
                  >
                    <option value="below_video">Below Video</option>
                    <option value="top_left">Top Left</option>
                    <option value="top_right">Top Right</option>
                    <option value="bottom_left">Bottom Left</option>
                  </select>
                  <div className="col-span-2 text-[10px] text-zinc-500 truncate">
                    Auto channel: {probe?.channel || "nama channel YouTube sumber"}
                  </div>
                </div>
              )}
            </div>
          </div>

          {/* 3. AI Model (9Router) */}
          <div className="min-w-0 rounded-xl border border-zinc-800/80 bg-zinc-950/60 p-3.5 space-y-2.5">
            <div className="flex items-center justify-between">
              <span className="flex items-center gap-1.5 font-semibold text-zinc-200">
                <Sparkles className="w-3.5 h-3.5 text-violet-400" />
                9Router AI Model
              </span>
              <label className="flex items-center gap-1.5 text-[11px] text-zinc-400 cursor-pointer">
                <input
                  type="checkbox"
                  checked={useAi}
                  onChange={(e) => setUseAi(e.target.checked)}
                  className="accent-violet-500"
                />
                Use AI
              </label>
            </div>
            <ModelPicker
              models={models}
              value={model}
              onChange={setModel}
              onRefresh={onRefreshModels}
              refreshing={refreshingModels}
              disabled={!useAi}
            />
            <p className="text-[10px] text-zinc-500 leading-relaxed">
              {useAi
                ? `Connected to ${settings.llm_base_url} (${models.length} models). Fallback otomatis ke Heatmap jika offline.`
                : "Mode non-AI: memakai YouTube Most Replayed Heatmap / pemotongan merata."}
            </p>
          </div>

          {/* 4. Execution & Upload Mode */}
          <div className="min-w-0 rounded-xl border border-zinc-800/80 bg-zinc-950/60 p-3.5 space-y-2.5">
            <div className="flex items-center gap-1.5 font-semibold text-zinc-200">
              <Bot className="w-3.5 h-3.5 text-emerald-400" />
              Workflow &amp; Upload
            </div>
            <div className="grid grid-cols-2 gap-1.5">
              <button
                type="button"
                onClick={() => setMode("semi_auto")}
                className={`rounded-lg border px-2 py-1.5 text-[11px] font-medium transition ${
                  mode === "semi_auto"
                    ? "border-amber-500/70 bg-amber-500/15 text-amber-200"
                    : "border-zinc-800 bg-zinc-900 text-zinc-400 hover:text-zinc-200"
                }`}
              >
                Semi-Auto
              </button>
              <button
                type="button"
                onClick={() => setMode("autopilot")}
                className={`rounded-lg border px-2 py-1.5 text-[11px] font-medium transition ${
                  mode === "autopilot"
                    ? "border-emerald-500/70 bg-emerald-500/15 text-emerald-200"
                    : "border-zinc-800 bg-zinc-900 text-zinc-400 hover:text-zinc-200"
                }`}
              >
                Autopilot
              </button>
            </div>
            <div className="flex items-center gap-2">
              <select
                value={privacy}
                onChange={(e) => setPrivacy(e.target.value as PrivacyStatus)}
                className="flex-1 rounded-lg border border-zinc-800 bg-zinc-900 px-2.5 py-1.5 text-xs text-white"
              >
                <option value="private">Privacy: Private</option>
                <option value="unlisted">Privacy: Unlisted</option>
                <option value="public">Privacy: Public</option>
              </select>
              <label
                className="flex items-center gap-1.5 rounded-lg border border-zinc-800 bg-zinc-900 px-2.5 py-1.5 text-[11px] text-amber-300 cursor-pointer"
                title="Simulasi upload tanpa memakai kuota YouTube API"
              >
                <input
                  type="checkbox"
                  checked={dryRun}
                  onChange={(e) => setDryRun(e.target.checked)}
                  className="accent-amber-500"
                />
                Dry-Run
              </label>
            </div>
          </div>
        </div>

        {formError && (
          <div className="flex items-center gap-2 rounded-xl border border-red-500/30 bg-red-500/10 px-3.5 py-2.5 text-xs text-red-300">
            <ShieldAlert className="w-4 h-4 shrink-0" />
            <span>{formError}</span>
          </div>
        )}
      </form>

      {/* Active Job Workspace */}
      {job && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-zinc-200">Active Job Workspace</h3>
            <div className="flex items-center gap-2">
              {job.status === "running" && (
                <button
                  type="button"
                  onClick={handleCancel}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-red-500/40 bg-red-500/10 px-3 py-1.5 text-xs font-medium text-red-300 hover:bg-red-500/20 transition"
                >
                  <StopCircle className="w-3.5 h-3.5" />
                  Cancel Job
                </button>
              )}
              {job.status !== "running" && job.source_video?.video_path && (
                <button
                  type="button"
                  onClick={handleReanalyze}
                  disabled={reanalyzing}
                  title="Jalankan ulang AI + Smart Start/End Snap + Render memakai video lokal yang sudah diunduh"
                  className="inline-flex items-center gap-1.5 rounded-lg border border-violet-500/40 bg-violet-500/10 px-3 py-1.5 text-xs font-medium text-violet-200 hover:bg-violet-500/20 disabled:opacity-50 transition"
                >
                  {reanalyzing ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : (
                    <RotateCcw className="w-3.5 h-3.5" />
                  )}
                  Re-analyze (Reuse Video)
                </button>
              )}
              {readyClips.length > 0 && (
                <button
                  type="button"
                  onClick={handleUploadAll}
                  disabled={bulkUploading}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-red-600 hover:bg-red-500 px-3.5 py-1.5 text-xs font-semibold text-white disabled:opacity-50 transition"
                >
                  {bulkUploading ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : (
                    <UploadCloud className="w-3.5 h-3.5" />
                  )}
                  {dryRun
                    ? `Simulate Upload All (${readyClips.length})`
                    : `Upload All Ready (${readyClips.length})`}
                </button>
              )}
            </div>
          </div>

          <PipelineStepper job={job} />
          <LogViewer logs={job.logs} />

          {job.clips.filter((c) => c.status !== "discarded").length > 0 && (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              {job.clips.map((c) => (
                <ClipCard
                  key={c.id}
                  clip={c}
                  defaultDryRun={dryRun}
                  hasWatermarkImage={settings.has_watermark_image}
                  onUpdated={handleClipUpdated}
                  onDiscarded={handleClipDiscarded}
                />
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
