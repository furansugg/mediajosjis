from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field, field_validator


JobStatus = Literal[
    "queued",
    "running",
    "waiting_review",
    "completed",
    "failed",
    "cancelled",
]

JobMode = Literal["semi_auto", "autopilot"]

ClipStatus = Literal[
    "proposed",
    "rendering",
    "ready",
    "uploading",
    "uploaded",
    "failed",
    "discarded",
]

CropMode = Literal["center_crop", "blur_bg"]
BgAnimation = Literal["none", "retro_grid"]
WatermarkType = Literal["none", "text", "image"]
WatermarkPosition = Literal[
    "top_left",
    "top_center",
    "top_right",
    "bottom_left",
    "bottom_right",
    "center",
]
SourceCreditPosition = Literal["below_video", "top_left", "top_right", "bottom_left"]
PrivacyStatus = Literal["private", "unlisted", "public"]


class SourceCreditConfig(BaseModel):
    enabled: bool = True
    prefix: str = "Source:"
    text: str = ""
    position: SourceCreditPosition = "below_video"
    opacity: float = Field(default=0.85, ge=0.2, le=1.0)
    font_size: int = Field(default=30, ge=18, le=64)
    include_in_description: bool = True

    @field_validator("prefix", "text")
    @classmethod
    def strip_credit_fields(cls, v: str) -> str:
        return v.strip()


class WatermarkConfig(BaseModel):
    enabled: bool = False
    type: WatermarkType = "none"
    text: str = ""
    image_path: str = ""
    position: WatermarkPosition = "top_right"
    opacity: float = Field(default=0.75, ge=0.1, le=1.0)
    scale_pct: int = Field(default=18, ge=5, le=45)
    font_size: int = Field(default=36, ge=16, le=96)

    @field_validator("text")
    @classmethod
    def strip_text(cls, v: str) -> str:
        return v.strip()


class ClipJobConfig(BaseModel):
    url: str = Field(..., min_length=5)
    clip_count: int = Field(default=3, ge=1, le=15)
    min_duration: int = Field(default=25, ge=5, le=175)
    max_duration: int = Field(default=58, ge=10, le=180)
    crop_mode: CropMode = "center_crop"
    bg_animation: BgAnimation = "retro_grid"
    subtitle_enabled: bool = True
    watermark: WatermarkConfig = Field(default_factory=WatermarkConfig)
    source_credit: SourceCreditConfig = Field(default_factory=SourceCreditConfig)
    model: str = ""
    use_ai: bool = True
    mode: JobMode = "semi_auto"
    privacy_status: PrivacyStatus = "private"
    dry_run: bool = False
    add_shorts_hashtag: bool = True
    smart_boundary_snap: bool = True
    language_preference: str = "auto"
    reuse_source_job_id: str | None = None

    @field_validator("max_duration")
    @classmethod
    def check_duration_range(cls, v: int, info: Any) -> int:
        min_d = info.data.get("min_duration", 25)
        if v < min_d:
            raise ValueError("max_duration must be >= min_duration")
        return v


class CreateJobRequest(BaseModel):
    automation_type: str = "youtube_clipper"
    config: ClipJobConfig


class ProbeVideoRequest(BaseModel):
    url: str = Field(..., min_length=5)


class ProbeVideoResponse(BaseModel):
    youtube_id: str
    url: str
    title: str
    channel: str
    duration_sec: float
    thumbnail_url: str
    has_manual_captions: bool
    has_auto_captions: bool
    caption_languages: list[str] = Field(default_factory=list)
    has_heatmap: bool = False


class TranscriptWord(BaseModel):
    text: str
    start: float
    end: float


class TranscriptSegment(BaseModel):
    start: float
    end: float
    text: str
    words: list[TranscriptWord] = Field(default_factory=list)


class HeatmapPoint(BaseModel):
    start_time: float
    end_time: float
    value: float


class ClipSuggestion(BaseModel):
    start_sec: float
    end_sec: float
    title: str
    description: str = ""
    hashtags: list[str] = Field(default_factory=list)
    viral_score: int = Field(default=75, ge=1, le=100)
    hook_reason: str = ""
    start_quote: str = ""
    end_quote: str = ""


class ClipDTO(BaseModel):
    id: str
    job_id: str
    source_video_id: str | None = None
    clip_index: int
    start_sec: float
    end_sec: float
    duration_sec: float
    title: str
    description: str
    hashtags: list[str] = Field(default_factory=list)
    viral_score: int
    hook_reason: str
    crop_mode: CropMode
    bg_animation: BgAnimation = "retro_grid"
    subtitle_enabled: bool
    watermark: WatermarkConfig
    source_credit: SourceCreditConfig = Field(default_factory=SourceCreditConfig)
    status: ClipStatus
    output_path: str | None = None
    subtitle_path: str | None = None
    video_url: str | None = None
    download_url: str | None = None
    upload_privacy: PrivacyStatus = "private"
    youtube_video_id: str | None = None
    youtube_url: str | None = None
    error: str | None = None
    created_at: str
    updated_at: str


class UpdateClipRequest(BaseModel):
    title: str | None = Field(default=None, max_length=100)
    description: str | None = Field(default=None, max_length=5000)
    hashtags: list[str] | None = None
    start_sec: float | None = Field(default=None, ge=0.0)
    end_sec: float | None = Field(default=None, gt=0.0)
    crop_mode: CropMode | None = None
    bg_animation: BgAnimation | None = None
    subtitle_enabled: bool | None = None
    watermark: WatermarkConfig | None = None
    source_credit: SourceCreditConfig | None = None
    upload_privacy: PrivacyStatus | None = None


class UploadClipRequest(BaseModel):
    privacy_status: PrivacyStatus | None = None
    publish_at: str | None = None
    dry_run: bool = False


class SourceVideoDTO(BaseModel):
    id: str
    job_id: str
    youtube_id: str
    url: str
    title: str
    channel: str
    duration_sec: float
    thumbnail_url: str
    video_path: str | None = None


class JobLogDTO(BaseModel):
    id: int
    job_id: str
    level: str
    stage: str
    message: str
    created_at: str


class JobSummary(BaseModel):
    id: str
    automation_type: str
    status: JobStatus
    mode: JobMode
    progress: int
    current_stage: str
    error: str | None = None
    config: dict[str, Any]
    source_title: str | None = None
    source_thumbnail: str | None = None
    clip_count: int = 0
    uploaded_count: int = 0
    created_at: str
    updated_at: str


class JobDetail(JobSummary):
    source_video: SourceVideoDTO | None = None
    clips: list[ClipDTO] = Field(default_factory=list)
    logs: list[JobLogDTO] = Field(default_factory=list)


class ModelInfo(BaseModel):
    id: str
    owned_by: str = "9router"


class AppSettingsDTO(BaseModel):
    llm_base_url: str = "http://localhost:20128/v1"
    llm_api_key: str = "9router"
    llm_default_model: str = ""
    ffmpeg_path: str = "ffmpeg"
    ffprobe_path: str = "ffprobe"
    subtitle_font: str = "DejaVu Sans"
    default_clip_count: int = 3
    default_min_duration: int = 25
    default_max_duration: int = 58
    default_crop_mode: CropMode = "center_crop"
    default_bg_animation: BgAnimation = "retro_grid"
    default_subtitle_enabled: bool = True
    default_privacy_status: PrivacyStatus = "private"
    default_dry_run: bool = False
    default_add_shorts_hashtag: bool = True
    default_watermark: WatermarkConfig = Field(default_factory=WatermarkConfig)
    default_source_credit: SourceCreditConfig = Field(default_factory=SourceCreditConfig)
    has_watermark_image: bool = False


class UpdateSettingsRequest(BaseModel):
    llm_base_url: str | None = None
    llm_api_key: str | None = None
    llm_default_model: str | None = None
    ffmpeg_path: str | None = None
    ffprobe_path: str | None = None
    subtitle_font: str | None = None
    default_clip_count: int | None = Field(default=None, ge=1, le=15)
    default_min_duration: int | None = Field(default=None, ge=5, le=175)
    default_max_duration: int | None = Field(default=None, ge=10, le=180)
    default_crop_mode: CropMode | None = None
    default_bg_animation: BgAnimation | None = None
    default_subtitle_enabled: bool | None = None
    default_privacy_status: PrivacyStatus | None = None
    default_dry_run: bool | None = None
    default_add_shorts_hashtag: bool | None = None
    default_watermark: WatermarkConfig | None = None
    default_source_credit: SourceCreditConfig | None = None


class YouTubeAuthStatus(BaseModel):
    has_client_secrets: bool
    authenticated: bool
    channel_id: str | None = None
    channel_title: str | None = None
    channel_thumbnail: str | None = None
    redirect_uri: str
    error: str | None = None


class ComponentCheck(BaseModel):
    ok: bool
    detail: str
    path: str | None = None
    version: str | None = None


class HealthReport(BaseModel):
    status: Literal["ok", "degraded"]
    platform: str
    ffmpeg: ComponentCheck
    ffprobe: ComponentCheck
    libass: ComponentCheck
    yt_dlp: ComponentCheck
    nine_router: ComponentCheck
    youtube_oauth: ComponentCheck
    available_models: list[ModelInfo] = Field(default_factory=list)
