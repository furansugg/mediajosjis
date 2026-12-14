import { useState } from "react";
import {
  CheckCircle2,
  Download,
  ExternalLink,
  Flame,
  Loader2,
  RefreshCw,
  SlidersHorizontal,
  Sparkles,
  Trash2,
  Upload,
} from "lucide-react";
import { api } from "../api/client";
import type {
  BgAnimation,
  ClipDTO,
  CropMode,
  PrivacyStatus,
  SourceCreditConfig,
  SourceCreditPosition,
  WatermarkConfig,
  WatermarkPosition,
  WatermarkType,
} from "../types";

interface ClipCardProps {
  clip: ClipDTO;
  defaultDryRun: boolean;
  hasWatermarkImage: boolean;
  onUpdated: (clip: ClipDTO) => void;
  onDiscarded: (clipId: string) => void;
}

const POSITIONS: { value: WatermarkPosition; label: string }[] = [
  { value: "top_left", label: "Top Left" },
  { value: "top_center", label: "Top Center" },
  { value: "top_right", label: "Top Right" },
  { value: "bottom_left", label: "Bottom Left" },
  { value: "bottom_right", label: "Bottom Right" },
  { value: "center", label: "Center" },
];

export function ClipCard({
  clip,
  defaultDryRun,
  hasWatermarkImage,
  onUpdated,
  onDiscarded,
}: ClipCardProps) {
  const [title, setTitle] = useState(clip.title);
  const [description, setDescription] = useState(clip.description);
  const [hashtagsText, setHashtagsText] = useState(clip.hashtags.join(" "));
  const [startSec, setStartSec] = useState(clip.start_sec);
  const [endSec, setEndSec] = useState(clip.end_sec);
  const [cropMode, setCropMode] = useState<CropMode>(clip.crop_mode);
  const [bgAnimation, setBgAnimation] = useState<BgAnimation>(
    clip.bg_animation === "none" ? "none" : "retro_grid"
  );
  const [subtitleEnabled, setSubtitleEnabled] = useState(clip.subtitle_enabled);
  const [watermark, setWatermark] = useState<WatermarkConfig>(clip.watermark);
  const [sourceCredit, setSourceCredit] = useState<SourceCreditConfig>(
    clip.source_credit || {
      enabled: true,
      prefix: "Source:",
      text: "",
      position: "below_video",
      opacity: 0.85,
      font_size: 30,
      include_in_description: true,
    }
  );
  const [privacy, setPrivacy] = useState<PrivacyStatus>(clip.upload_privacy);
  const [dryRun, setDryRun] = useState(defaultDryRun);

  const [showAdvanced, setShowAdvanced] = useState(false);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(clip.error || null);
  const [snapInfo, setSnapInfo] = useState<string | null>(null);
  const [cacheBust, setCacheBust] = useState(Date.now());

  if (clip.status === "discarded") return null;

  const parsedHashtags = hashtagsText
    .split(/[\s,]+/)
    .map((t) => t.trim())
    .filter(Boolean)
    .map((t) => (t.startsWith("#") ? t : `#${t}`));

  const saveMetadata = async () => {
    return api.updateClip(clip.id, {
      title,
      description,
      hashtags: parsedHashtags,
      start_sec: Number(startSec),
      end_sec: Number(endSec),
      crop_mode: cropMode,
      bg_animation: bgAnimation,
      subtitle_enabled: subtitleEnabled,
      watermark,
      source_credit: sourceCredit,
      upload_privacy: privacy,
    });
  };

  const handleSmartSnap = async () => {
    setBusyAction("snap");
    setErrorMsg(null);
    setSnapInfo(null);
    try {
      const res = await api.smartSnapClip(clip.id, Number(startSec), Number(endSec));
      setStartSec(res.start_sec);
      setEndSec(res.end_sec);
      onUpdated(res.clip);
      const tag = res.methods.length ? res.methods.join(", ") : "already optimal";
      setSnapInfo(`Snapped ${res.original_start}s–${res.original_end}s → ${res.start_sec}s–${res.end_sec}s (${tag})`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyAction(null);
    }
  };

  const handleRerender = async () => {
    setBusyAction("rerender");
    setErrorMsg(null);
    try {
      await saveMetadata();
      const updated = await api.rerenderClip(clip.id);
      setCacheBust(Date.now());
      onUpdated(updated);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyAction(null);
    }
  };

  const handleUpload = async () => {
    setBusyAction("upload");
    setErrorMsg(null);
    try {
      await saveMetadata();
      const res = await api.uploadClip(clip.id, {
        privacy_status: privacy,
        dry_run: dryRun,
      });
      onUpdated(res.clip);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyAction(null);
    }
  };

  const handleDiscard = async () => {
    setBusyAction("discard");
    try {
      await api.discardClip(clip.id);
      onDiscarded(clip.id);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyAction(null);
    }
  };

  const duration = Math.max(0, endSec - startSec).toFixed(1);

  return (
    <div className="rounded-2xl border border-zinc-800 bg-zinc-900/70 overflow-hidden flex flex-col">
      {/* Header */}
      <div className="flex items-center justify-between gap-2 px-4 py-3 border-b border-zinc-800/80 bg-zinc-950/60">
        <div className="flex items-center gap-2">
          <span className="text-xs font-bold text-zinc-200">Clip #{clip.clip_index}</span>
          <span className="inline-flex items-center gap-1 rounded-full bg-amber-500/15 border border-amber-500/30 px-2 py-0.5 text-[11px] font-semibold text-amber-300">
            <Flame className="w-3 h-3" />
            {clip.viral_score}
          </span>
          <span className="text-[11px] font-mono text-zinc-400">{duration}s</span>
        </div>
        <span
          className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${
            clip.status === "uploaded"
              ? "bg-emerald-500/20 text-emerald-300"
              : clip.status === "ready"
                ? "bg-violet-500/20 text-violet-300"
                : clip.status === "failed"
                  ? "bg-red-500/20 text-red-300"
                  : "bg-zinc-800 text-zinc-300"
          }`}
        >
          {clip.status}
        </span>
      </div>

      {/* Body: 9:16 Video Preview + Editable Metadata */}
      <div className="p-4 flex flex-col xl:flex-row gap-4 flex-1">
        {/* 9:16 Video Preview */}
        <div className="w-full xl:w-44 shrink-0">
          <div className="aspect-[9/16] w-full max-w-[200px] mx-auto rounded-xl border border-zinc-800 bg-black overflow-hidden flex items-center justify-center relative">
            {clip.video_url ? (
              <video
                key={`${clip.id}-${cacheBust}`}
                src={`${clip.video_url}?v=${cacheBust}`}
                controls
                playsInline
                preload="metadata"
                className="w-full h-full object-contain"
              />
            ) : (
              <div className="flex flex-col items-center gap-2 text-zinc-500 text-xs p-3 text-center">
                {clip.status === "rendering" ? (
                  <>
                    <Loader2 className="w-6 h-6 animate-spin text-violet-400" />
                    <span>Rendering 9:16...</span>
                  </>
                ) : (
                  <span>Preview pending</span>
                )}
              </div>
            )}
          </div>
        </div>

        {/* Metadata & Editing Controls */}
        <div className="flex-1 min-w-0 space-y-2.5 text-xs">
          {clip.hook_reason && (
            <div className="rounded-lg border border-violet-500/20 bg-violet-500/5 px-2.5 py-1.5 text-[11px] text-violet-200/90">
              <span className="font-semibold text-violet-300">AI Hook:</span> {clip.hook_reason}
            </div>
          )}

          <div>
            <label className="block text-[11px] text-zinc-400 mb-1">Shorts Title</label>
            <input
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              maxLength={100}
              className="w-full rounded-lg border border-zinc-800 bg-zinc-950 px-2.5 py-1.5 text-xs text-white focus:border-violet-500 focus:outline-none"
            />
          </div>

          <div>
            <label className="block text-[11px] text-zinc-400 mb-1">Description</label>
            <textarea
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              rows={2}
              className="w-full rounded-lg border border-zinc-800 bg-zinc-950 px-2.5 py-1.5 text-xs text-zinc-200 focus:border-violet-500 focus:outline-none resize-none"
            />
          </div>

          <div>
            <label className="block text-[11px] text-zinc-400 mb-1">Hashtags</label>
            <input
              value={hashtagsText}
              onChange={(e) => setHashtagsText(e.target.value)}
              placeholder="#Shorts #Highlights"
              className="w-full rounded-lg border border-zinc-800 bg-zinc-950 px-2.5 py-1.5 font-mono text-[11px] text-violet-300 focus:border-violet-500 focus:outline-none"
            />
          </div>

          {/* Toggle Advanced Timing / Crop / Watermark */}
          <button
            type="button"
            onClick={() => setShowAdvanced((s) => !s)}
            className="inline-flex items-center gap-1.5 text-[11px] text-zinc-400 hover:text-zinc-200 transition"
          >
            <SlidersHorizontal className="w-3.5 h-3.5" />
            {showAdvanced ? "Hide" : "Edit"} Trim, Crop, Subtitles &amp; Watermark
          </button>

          {showAdvanced && (
            <div className="rounded-xl border border-zinc-800 bg-zinc-950/80 p-3 space-y-2.5">
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block text-[10px] text-zinc-500 mb-1">Start (sec)</label>
                  <input
                    type="number"
                    step="0.1"
                    min={0}
                    value={startSec}
                    onChange={(e) => setStartSec(Number(e.target.value))}
                    className="w-full rounded-md border border-zinc-800 bg-zinc-900 px-2 py-1 font-mono text-xs text-white"
                  />
                </div>
                <div>
                  <label className="block text-[10px] text-zinc-500 mb-1">End (sec)</label>
                  <input
                    type="number"
                    step="0.1"
                    min={1}
                    value={endSec}
                    onChange={(e) => setEndSec(Number(e.target.value))}
                    className="w-full rounded-md border border-zinc-800 bg-zinc-900 px-2 py-1 font-mono text-xs text-white"
                  />
                </div>
              </div>

              <div className="flex items-center justify-between gap-2">
                <button
                  type="button"
                  onClick={handleSmartSnap}
                  disabled={!!busyAction}
                  className="inline-flex items-center gap-1.5 rounded-md border border-violet-500/40 bg-violet-500/10 px-2.5 py-1 text-[11px] font-medium text-violet-200 hover:bg-violet-500/20 disabled:opacity-50 transition"
                >
                  {busyAction === "snap" ? (
                    <Loader2 className="w-3 h-3 animate-spin" />
                  ) : (
                    <Sparkles className="w-3 h-3" />
                  )}
                  Smart Snap ke Jeda Kalimat &amp; Audio
                </button>
                {snapInfo && <span className="text-[10px] text-emerald-300 truncate">{snapInfo}</span>}
              </div>

              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block text-[10px] text-zinc-500 mb-1">Framing 9:16</label>
                  <select
                    value={cropMode}
                    onChange={(e) => setCropMode(e.target.value as CropMode)}
                    className="w-full rounded-md border border-zinc-800 bg-zinc-900 px-2 py-1 text-xs text-white"
                  >
                    <option value="center_crop">Center Crop</option>
                    <option value="blur_bg">Blur Background</option>
                  </select>
                </div>
                <label className="flex items-center gap-2 pt-4 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={subtitleEnabled}
                    onChange={(e) => setSubtitleEnabled(e.target.checked)}
                    className="accent-violet-500"
                  />
                  <span className="text-zinc-300">Burned-in Subtitles</span>
                </label>
              </div>

              {cropMode === "blur_bg" && (
                <label className="flex items-center justify-between rounded-md border border-cyan-500/30 bg-cyan-500/10 px-2.5 py-1.5 cursor-pointer">
                  <span className="text-[11px] text-cyan-200">
                    Retro Moving Grid
                  </span>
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

              {/* Per-clip Watermark Controls */}
              <div className="border-t border-zinc-800 pt-2 space-y-2">
                <div className="flex items-center justify-between">
                  <label className="flex items-center gap-2 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={watermark.enabled}
                      onChange={(e) =>
                        setWatermark((w) => ({
                          ...w,
                          enabled: e.target.checked,
                          type:
                            e.target.checked && w.type === "none"
                              ? hasWatermarkImage
                                ? "image"
                                : "text"
                              : w.type,
                        }))
                      }
                      className="accent-violet-500"
                    />
                    <span className="font-medium text-zinc-300">Watermark</span>
                  </label>

                  {watermark.enabled && (
                    <select
                      value={watermark.type}
                      onChange={(e) =>
                        setWatermark((w) => ({ ...w, type: e.target.value as WatermarkType }))
                      }
                      className="rounded border border-zinc-800 bg-zinc-900 px-2 py-0.5 text-[11px] text-white"
                    >
                      <option value="text">Text</option>
                      <option value="image" disabled={!hasWatermarkImage && !watermark.image_path}>
                        PNG Logo {!hasWatermarkImage && !watermark.image_path ? "(upload in Settings)" : ""}
                      </option>
                    </select>
                  )}
                </div>

                {watermark.enabled && (
                  <div className="grid grid-cols-2 gap-2">
                    {watermark.type === "text" && (
                      <input
                        value={watermark.text}
                        onChange={(e) => setWatermark((w) => ({ ...w, text: e.target.value }))}
                        placeholder="@namachannel"
                        className="col-span-2 rounded-md border border-zinc-800 bg-zinc-900 px-2 py-1 text-xs text-white"
                      />
                    )}
                    <select
                      value={watermark.position}
                      onChange={(e) =>
                        setWatermark((w) => ({
                          ...w,
                          position: e.target.value as WatermarkPosition,
                        }))
                      }
                      className="rounded-md border border-zinc-800 bg-zinc-900 px-2 py-1 text-[11px] text-white"
                    >
                      {POSITIONS.map((p) => (
                        <option key={p.value} value={p.value}>
                          {p.label}
                        </option>
                      ))}
                    </select>
                    <div className="flex items-center gap-1.5">
                      <span className="text-[10px] text-zinc-400">
                        {Math.round(watermark.opacity * 100)}%
                      </span>
                      <input
                        type="range"
                        min={0.1}
                        max={1}
                        step={0.05}
                        value={watermark.opacity}
                        onChange={(e) =>
                          setWatermark((w) => ({ ...w, opacity: Number(e.target.value) }))
                        }
                        className="w-full accent-violet-500"
                      />
                    </div>
                  </div>
                )}
              </div>

              {/* Per-clip Source Channel Credit */}
              <div className="border-t border-zinc-800 pt-2 space-y-2">
                <label className="flex items-center justify-between cursor-pointer">
                  <span className="font-medium text-zinc-300">Source Channel Credit</span>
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
                  <div className="grid grid-cols-2 gap-2">
                    <input
                      value={sourceCredit.prefix}
                      onChange={(e) =>
                        setSourceCredit((sc) => ({ ...sc, prefix: e.target.value }))
                      }
                      placeholder="Source:"
                      className="rounded-md border border-zinc-800 bg-zinc-900 px-2 py-1 text-[11px] text-white"
                    />
                    <select
                      value={sourceCredit.position}
                      onChange={(e) =>
                        setSourceCredit((sc) => ({
                          ...sc,
                          position: e.target.value as SourceCreditPosition,
                        }))
                      }
                      className="rounded-md border border-zinc-800 bg-zinc-900 px-2 py-1 text-[11px] text-white"
                    >
                      <option value="below_video">Below Video</option>
                      <option value="top_left">Top Left</option>
                      <option value="top_right">Top Right</option>
                      <option value="bottom_left">Bottom Left</option>
                    </select>
                    <input
                      value={sourceCredit.text}
                      onChange={(e) =>
                        setSourceCredit((sc) => ({ ...sc, text: e.target.value }))
                      }
                      placeholder="Kosong = auto nama channel YouTube"
                      className="col-span-2 rounded-md border border-zinc-800 bg-zinc-900 px-2 py-1 text-xs text-white"
                    />
                  </div>
                )}
              </div>
            </div>
          )}

          {/* Upload Options Row */}
          <div className="flex flex-wrap items-center gap-2 pt-1">
            <select
              value={privacy}
              onChange={(e) => setPrivacy(e.target.value as PrivacyStatus)}
              className="rounded-lg border border-zinc-800 bg-zinc-950 px-2.5 py-1.5 text-xs text-zinc-200"
            >
              <option value="private">Private</option>
              <option value="unlisted">Unlisted</option>
              <option value="public">Public</option>
            </select>

            <label className="flex items-center gap-1.5 text-[11px] text-zinc-400 cursor-pointer">
              <input
                type="checkbox"
                checked={dryRun}
                onChange={(e) => setDryRun(e.target.checked)}
                className="accent-amber-500"
              />
              Dry-Run
            </label>
          </div>

          {errorMsg && (
            <div className="rounded-lg border border-red-500/30 bg-red-500/10 px-2.5 py-1.5 text-[11px] text-red-300 break-words">
              {errorMsg}
            </div>
          )}

          {clip.youtube_url && (
            <a
              href={clip.youtube_url}
              target="_blank"
              rel="noreferrer"
              className="flex items-center justify-between rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs font-medium text-emerald-300 hover:bg-emerald-500/20 transition"
            >
              <span className="flex items-center gap-1.5 truncate">
                <CheckCircle2 className="w-4 h-4 shrink-0" />
                {clip.youtube_video_id?.startsWith("dryrun_")
                  ? "Dry-Run Simulated Upload"
                  : "Uploaded to YouTube Shorts"}
              </span>
              <ExternalLink className="w-3.5 h-3.5 shrink-0" />
            </a>
          )}
        </div>
      </div>

      {/* Footer Actions */}
      <div className="px-4 py-3 border-t border-zinc-800/80 bg-zinc-950/60 flex flex-wrap items-center gap-2">
        <button
          type="button"
          onClick={handleRerender}
          disabled={!!busyAction || clip.status === "rendering"}
          className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-700 bg-zinc-900 px-3 py-1.5 text-xs font-medium text-zinc-200 hover:bg-zinc-800 disabled:opacity-50 transition"
        >
          {busyAction === "rerender" ? (
            <Loader2 className="w-3.5 h-3.5 animate-spin" />
          ) : (
            <RefreshCw className="w-3.5 h-3.5" />
          )}
          Save &amp; Re-render
        </button>

        {clip.download_url && (
          <a
            href={clip.download_url}
            className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-800 bg-zinc-900 px-2.5 py-1.5 text-xs text-zinc-300 hover:text-white hover:border-zinc-700 transition"
          >
            <Download className="w-3.5 h-3.5" />
            MP4
          </a>
        )}

        <button
          type="button"
          onClick={handleUpload}
          disabled={!!busyAction || !clip.video_url}
          className="ml-auto inline-flex items-center gap-1.5 rounded-lg bg-red-600 hover:bg-red-500 px-3.5 py-1.5 text-xs font-semibold text-white disabled:opacity-50 transition shadow-sm"
        >
          {busyAction === "upload" ? (
            <Loader2 className="w-3.5 h-3.5 animate-spin" />
          ) : (
            <Upload className="w-3.5 h-3.5" />
          )}
          {dryRun ? "Simulate Upload" : "Upload Shorts"}
        </button>

        <button
          type="button"
          onClick={handleDiscard}
          disabled={!!busyAction}
          title="Discard clip"
          className="rounded-lg border border-zinc-800 p-1.5 text-zinc-500 hover:border-red-500/40 hover:text-red-400 transition"
        >
          <Trash2 className="w-3.5 h-3.5" />
        </button>
      </div>
    </div>
  );
}
