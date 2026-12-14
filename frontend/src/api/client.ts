import type {
  AppSettingsDTO,
  ClipDTO,
  ClipJobConfig,
  HealthReport,
  JobDetail,
  JobSummary,
  ModelInfo,
  PrivacyStatus,
  ProbeVideoResponse,
  YouTubeAuthStatus,
} from "../types";

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const data = await res.json();
      detail = data.detail || JSON.stringify(data);
    } catch {
      const txt = await res.text();
      if (txt) detail = txt;
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

export const api = {
  health: () => request<HealthReport>("/api/health"),

  getSettings: () => request<AppSettingsDTO>("/api/settings"),
  updateSettings: (payload: Partial<AppSettingsDTO>) =>
    request<AppSettingsDTO>("/api/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  listModels: (baseUrl?: string, apiKey?: string) => {
    const qs = new URLSearchParams();
    if (baseUrl) qs.set("base_url", baseUrl);
    if (apiKey !== undefined) qs.set("api_key", apiKey);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<ModelInfo[]>(`/api/models${suffix}`);
  },

  uploadWatermarkImage: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<{ saved: boolean; url: string; width: number; height: number }>(
      "/api/settings/watermark-image",
      { method: "POST", body: fd }
    );
  },
  deleteWatermarkImage: () =>
    request<{ deleted: boolean }>("/api/settings/watermark-image", { method: "DELETE" }),

  probeVideo: (url: string) =>
    request<ProbeVideoResponse>("/api/jobs/probe", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url }),
    }),

  createJob: (config: ClipJobConfig) =>
    request<JobDetail>("/api/jobs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ automation_type: "youtube_clipper", config }),
    }),

  listJobs: (limit = 50) => request<JobSummary[]>(`/api/jobs?limit=${limit}`),
  getJob: (jobId: string) => request<JobDetail>(`/api/jobs/${jobId}`),
  reanalyzeJob: (jobId: string, overrides?: Record<string, unknown>) =>
    request<JobDetail>(`/api/jobs/${jobId}/reanalyze`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(overrides || {}),
    }),
  cancelJob: (jobId: string) =>
    request<{ cancelled: boolean }>(`/api/jobs/${jobId}/cancel`, { method: "POST" }),

  updateClip: (clipId: string, payload: Record<string, unknown>) =>
    request<ClipDTO>(`/api/clips/${clipId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  rerenderClip: (clipId: string) =>
    request<ClipDTO>(`/api/clips/${clipId}/rerender`, { method: "POST" }),

  smartSnapClip: (clipId: string, startSec?: number, endSec?: number) =>
    request<{
      clip: ClipDTO;
      start_sec: number;
      end_sec: number;
      original_start: number;
      original_end: number;
      methods: string[];
    }>(`/api/clips/${clipId}/smart-snap`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ start_sec: startSec, end_sec: endSec }),
    }),

  uploadClip: (
    clipId: string,
    payload: { privacy_status?: PrivacyStatus; publish_at?: string | null; dry_run?: boolean }
  ) =>
    request<{ clip: ClipDTO; upload: { url: string; video_id: string; dry_run: boolean } }>(
      `/api/clips/${clipId}/upload`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }
    ),

  uploadAllClips: (
    jobId: string,
    payload: { privacy_status?: PrivacyStatus; dry_run?: boolean }
  ) =>
    request<{
      uploaded: { clip_id: string; url: string; dry_run: boolean }[];
      errors: { clip_id: string; error: string }[];
    }>(`/api/jobs/${jobId}/upload-all`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  discardClip: (clipId: string) =>
    request<{ discarded: boolean }>(`/api/clips/${clipId}`, { method: "DELETE" }),

  youtubeStatus: () => request<YouTubeAuthStatus>("/api/auth/youtube/status"),
  uploadClientSecrets: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<{ saved: boolean }>("/api/auth/youtube/credentials", {
      method: "POST",
      body: fd,
    });
  },
  importYoutubeToken: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<{ imported: boolean; status: YouTubeAuthStatus }>("/api/auth/youtube/token", {
      method: "POST",
      body: fd,
    });
  },
  youtubeLoginUrl: () => request<{ auth_url: string; state: string }>("/api/auth/youtube/login"),
  youtubeDisconnect: () =>
    request<{ disconnected: boolean }>("/api/auth/youtube/disconnect", { method: "POST" }),
};
