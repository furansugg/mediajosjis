export type JobStatus =
  | "queued"
  | "running"
  | "waiting_review"
  | "completed"
  | "failed"
  | "cancelled";

export type JobMode = "semi_auto" | "autopilot";

export type ClipStatus =
  | "proposed"
  | "rendering"
  | "ready"
  | "uploading"
  | "uploaded"
  | "failed"
  | "discarded";

export type CropMode = "center_crop" | "blur_bg";
export type BgAnimation = "none" | "retro_grid";
export type WatermarkType = "none" | "text" | "image";
export type WatermarkPosition =
  | "top_left"
  | "top_center"
  | "top_right"
  | "bottom_left"
  | "bottom_right"
  | "center";
export type SourceCreditPosition = "below_video" | "top_left" | "top_right" | "bottom_left";
export type PrivacyStatus = "private" | "unlisted" | "public";

export interface SourceCreditConfig {
  enabled: boolean;
  prefix: string;
  text: string;
  position: SourceCreditPosition;
  opacity: number;
  font_size: number;
  include_in_description: boolean;
}

export interface WatermarkConfig {
  enabled: boolean;
  type: WatermarkType;
  text: string;
  image_path: string;
  position: WatermarkPosition;
  opacity: number;
  scale_pct: number;
  font_size: number;
}

export interface ClipJobConfig {
  url: string;
  clip_count: number;
  min_duration: number;
  max_duration: number;
  crop_mode: CropMode;
  bg_animation: BgAnimation;
  subtitle_enabled: boolean;
  watermark: WatermarkConfig;
  source_credit: SourceCreditConfig;
  model: string;
  use_ai: boolean;
  mode: JobMode;
  privacy_status: PrivacyStatus;
  dry_run: boolean;
  add_shorts_hashtag: boolean;
  smart_boundary_snap: boolean;
  language_preference: string;
}

export interface ProbeVideoResponse {
  youtube_id: string;
  url: string;
  title: string;
  channel: string;
  duration_sec: number;
  thumbnail_url: string;
  has_manual_captions: boolean;
  has_auto_captions: boolean;
  caption_languages: string[];
  has_heatmap: boolean;
}

export interface ClipDTO {
  id: string;
  job_id: string;
  source_video_id?: string | null;
  clip_index: number;
  start_sec: number;
  end_sec: number;
  duration_sec: number;
  title: string;
  description: string;
  hashtags: string[];
  viral_score: number;
  hook_reason: string;
  crop_mode: CropMode;
  bg_animation: BgAnimation;
  subtitle_enabled: boolean;
  watermark: WatermarkConfig;
  source_credit: SourceCreditConfig;
  status: ClipStatus;
  output_path?: string | null;
  subtitle_path?: string | null;
  video_url?: string | null;
  download_url?: string | null;
  upload_privacy: PrivacyStatus;
  youtube_video_id?: string | null;
  youtube_url?: string | null;
  error?: string | null;
  created_at: string;
  updated_at: string;
}

export interface SourceVideoDTO {
  id: string;
  job_id: string;
  youtube_id: string;
  url: string;
  title: string;
  channel: string;
  duration_sec: number;
  thumbnail_url: string;
  video_path?: string | null;
}

export interface JobLogDTO {
  id: number;
  job_id: string;
  level: string;
  stage: string;
  message: string;
  created_at: string;
}

export interface JobSummary {
  id: string;
  automation_type: string;
  status: JobStatus;
  mode: JobMode;
  progress: number;
  current_stage: string;
  error?: string | null;
  config: Record<string, unknown>;
  source_title?: string | null;
  source_thumbnail?: string | null;
  clip_count: number;
  uploaded_count: number;
  created_at: string;
  updated_at: string;
}

export interface JobDetail extends JobSummary {
  source_video?: SourceVideoDTO | null;
  clips: ClipDTO[];
  logs: JobLogDTO[];
}

export interface ModelInfo {
  id: string;
  owned_by: string;
}

export interface AppSettingsDTO {
  llm_base_url: string;
  llm_api_key: string;
  llm_default_model: string;
  ffmpeg_path: string;
  ffprobe_path: string;
  subtitle_font: string;
  default_clip_count: number;
  default_min_duration: number;
  default_max_duration: number;
  default_crop_mode: CropMode;
  default_bg_animation: BgAnimation;
  default_subtitle_enabled: boolean;
  default_privacy_status: PrivacyStatus;
  default_dry_run: boolean;
  default_add_shorts_hashtag: boolean;
  default_watermark: WatermarkConfig;
  default_source_credit: SourceCreditConfig;
  has_watermark_image: boolean;
}

export interface YouTubeAuthStatus {
  has_client_secrets: boolean;
  authenticated: boolean;
  channel_id?: string | null;
  channel_title?: string | null;
  channel_thumbnail?: string | null;
  redirect_uri: string;
  error?: string | null;
}

export interface ComponentCheck {
  ok: boolean;
  detail: string;
  path?: string | null;
  version?: string | null;
}

export interface HealthReport {
  status: "ok" | "degraded";
  platform: string;
  ffmpeg: ComponentCheck;
  ffprobe: ComponentCheck;
  libass: ComponentCheck;
  yt_dlp: ComponentCheck;
  nine_router: ComponentCheck;
  youtube_oauth: ComponentCheck;
  available_models: ModelInfo[];
}
