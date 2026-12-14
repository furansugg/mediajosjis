from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.config import EnvSettings, default_subtitle_font, env_settings
from app.models import (
    AppSettingsDTO,
    ClipDTO,
    JobDetail,
    JobLogDTO,
    JobSummary,
    SourceCreditConfig,
    SourceVideoDTO,
    UpdateSettingsRequest,
    WatermarkConfig,
)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


SCHEMA_SQL = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    automation_type TEXT NOT NULL,
    status TEXT NOT NULL,
    mode TEXT NOT NULL,
    config_json TEXT NOT NULL,
    progress INTEGER NOT NULL DEFAULT 0,
    current_stage TEXT NOT NULL DEFAULT 'queued',
    error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS source_videos (
    id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL UNIQUE,
    youtube_id TEXT NOT NULL,
    url TEXT NOT NULL,
    title TEXT NOT NULL,
    channel TEXT NOT NULL,
    duration_sec REAL NOT NULL,
    thumbnail_url TEXT NOT NULL,
    video_path TEXT,
    transcript_json TEXT,
    heatmap_json TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY(job_id) REFERENCES jobs(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS clips (
    id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL,
    source_video_id TEXT,
    clip_index INTEGER NOT NULL,
    start_sec REAL NOT NULL,
    end_sec REAL NOT NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    hashtags_json TEXT NOT NULL DEFAULT '[]',
    viral_score INTEGER NOT NULL DEFAULT 75,
    hook_reason TEXT NOT NULL DEFAULT '',
    crop_mode TEXT NOT NULL DEFAULT 'center_crop',
    bg_animation TEXT NOT NULL DEFAULT 'retro_grid',
    subtitle_enabled INTEGER NOT NULL DEFAULT 1,
    watermark_config_json TEXT NOT NULL DEFAULT '{}',
    source_credit_config_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'proposed',
    output_path TEXT,
    subtitle_path TEXT,
    upload_privacy TEXT NOT NULL DEFAULT 'private',
    youtube_video_id TEXT,
    youtube_url TEXT,
    error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(job_id) REFERENCES jobs(id) ON DELETE CASCADE,
    FOREIGN KEY(source_video_id) REFERENCES source_videos(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS job_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT NOT NULL,
    level TEXT NOT NULL DEFAULT 'info',
    stage TEXT NOT NULL DEFAULT 'general',
    message TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY(job_id) REFERENCES jobs(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_clips_job_id ON clips(job_id);
CREATE INDEX IF NOT EXISTS idx_logs_job_id ON job_logs(job_id);
"""


class Database:
    def __init__(self, db_path: Path | None = None, settings_cfg: EnvSettings | None = None) -> None:
        self.env = settings_cfg or env_settings
        self.db_path = db_path or self.env.db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self.init_schema()

    def init_schema(self) -> None:
        with self._lock:
            self._conn.executescript(SCHEMA_SQL)
            # Safe schema migration for existing SQLite databases
            cols = {
                row["name"]
                for row in self._conn.execute("PRAGMA table_info(clips)").fetchall()
            }
            if "bg_animation" not in cols:
                self._conn.execute(
                    "ALTER TABLE clips ADD COLUMN bg_animation TEXT NOT NULL DEFAULT 'retro_grid'"
                )
            else:
                self._conn.execute(
                    "UPDATE clips SET bg_animation = 'retro_grid' WHERE bg_animation = 'ambient_wave'"
                )
            if "source_credit_config_json" not in cols:
                self._conn.execute(
                    "ALTER TABLE clips ADD COLUMN source_credit_config_json TEXT NOT NULL DEFAULT '{}'"
                )
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # -------------------- SETTINGS --------------------

    def get_raw_settings(self) -> dict[str, str]:
        with self._lock:
            rows = self._conn.execute("SELECT key, value FROM settings").fetchall()
            return {row["key"]: row["value"] for row in rows}

    def set_raw_setting(self, key: str, value: str) -> None:
        now = utc_now()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at
                """,
                (key, value, now),
            )
            self._conn.commit()

    def get_runtime_settings(self) -> AppSettingsDTO:
        raw = self.get_raw_settings()
        base = AppSettingsDTO(
            llm_base_url=self.env.llm_base_url,
            llm_api_key=self.env.llm_api_key,
            llm_default_model=self.env.llm_default_model,
            ffmpeg_path=self.env.ffmpeg_path,
            ffprobe_path=self.env.ffprobe_path,
            subtitle_font=self.env.subtitle_font or default_subtitle_font(),
            has_watermark_image=self.env.default_watermark_image_path.is_file(),
        )
        data = base.model_dump()
        for key, val in raw.items():
            if key == "default_watermark":
                try:
                    data[key] = WatermarkConfig.model_validate_json(val).model_dump()
                except Exception:
                    pass
            elif key == "default_source_credit":
                try:
                    data[key] = SourceCreditConfig.model_validate_json(val).model_dump()
                except Exception:
                    pass
            elif key in data:
                try:
                    parsed_val = json.loads(val)
                except Exception:
                    parsed_val = val
                if key == "default_bg_animation" and parsed_val == "ambient_wave":
                    parsed_val = "retro_grid"
                data[key] = parsed_val
        data["has_watermark_image"] = self.env.default_watermark_image_path.is_file()
        return AppSettingsDTO.model_validate(data)

    def update_runtime_settings(self, req: UpdateSettingsRequest) -> AppSettingsDTO:
        updates = req.model_dump(exclude_none=True)
        for key, val in updates.items():
            if key == "default_watermark":
                wm = WatermarkConfig.model_validate(val)
                self.set_raw_setting(key, wm.model_dump_json())
            elif key == "default_source_credit":
                sc = SourceCreditConfig.model_validate(val)
                self.set_raw_setting(key, sc.model_dump_json())
            else:
                self.set_raw_setting(key, json.dumps(val))
        return self.get_runtime_settings()

    # -------------------- JOBS --------------------

    def create_job(self, automation_type: str, mode: str, config: dict[str, Any]) -> str:
        job_id = uuid.uuid4().hex[:12]
        now = utc_now()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO jobs (id, automation_type, status, mode, config_json, progress, current_stage, created_at, updated_at)
                VALUES (?, ?, 'queued', ?, ?, 0, 'queued', ?, ?)
                """,
                (job_id, automation_type, mode, json.dumps(config), now, now),
            )
            self._conn.commit()
        return job_id

    def update_job(
        self,
        job_id: str,
        *,
        status: str | None = None,
        progress: int | None = None,
        current_stage: str | None = None,
        error: str | None = None,
        clear_error: bool = False,
    ) -> None:
        fields: list[str] = ["updated_at = ?"]
        params: list[Any] = [utc_now()]
        if status is not None:
            fields.append("status = ?")
            params.append(status)
        if progress is not None:
            fields.append("progress = ?")
            params.append(max(0, min(100, int(progress))))
        if current_stage is not None:
            fields.append("current_stage = ?")
            params.append(current_stage)
        if clear_error:
            fields.append("error = NULL")
        elif error is not None:
            fields.append("error = ?")
            params.append(error)
        params.append(job_id)
        with self._lock:
            self._conn.execute(f"UPDATE jobs SET {', '.join(fields)} WHERE id = ?", params)
            self._conn.commit()

    def get_job_row(self, job_id: str) -> sqlite3.Row | None:
        with self._lock:
            return self._conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()

    def list_jobs(self, limit: int = 50) -> list[JobSummary]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT j.*,
                       s.title AS source_title,
                       s.thumbnail_url AS source_thumbnail,
                       (SELECT COUNT(*) FROM clips c WHERE c.job_id = j.id AND c.status != 'discarded') AS clip_count,
                       (SELECT COUNT(*) FROM clips c WHERE c.job_id = j.id AND c.status = 'uploaded') AS uploaded_count
                FROM jobs j
                LEFT JOIN source_videos s ON s.job_id = j.id
                ORDER BY j.created_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [self._row_to_job_summary(r) for r in rows]

    def get_job_detail(self, job_id: str) -> JobDetail | None:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT j.*,
                       s.title AS source_title,
                       s.thumbnail_url AS source_thumbnail,
                       (SELECT COUNT(*) FROM clips c WHERE c.job_id = j.id AND c.status != 'discarded') AS clip_count,
                       (SELECT COUNT(*) FROM clips c WHERE c.job_id = j.id AND c.status = 'uploaded') AS uploaded_count
                FROM jobs j
                LEFT JOIN source_videos s ON s.job_id = j.id
                WHERE j.id = ?
                """,
                (job_id,),
            ).fetchone()
            if not row:
                return None
            src_row = self._conn.execute(
                "SELECT * FROM source_videos WHERE job_id = ?", (job_id,)
            ).fetchone()
            clip_rows = self._conn.execute(
                "SELECT * FROM clips WHERE job_id = ? ORDER BY clip_index ASC", (job_id,)
            ).fetchall()
            log_rows = self._conn.execute(
                "SELECT * FROM job_logs WHERE job_id = ? ORDER BY id ASC LIMIT 300", (job_id,)
            ).fetchall()

        summary = self._row_to_job_summary(row)
        source_video = self._row_to_source_video(src_row) if src_row else None
        clips = [self._row_to_clip(c) for c in clip_rows]
        logs = [
            JobLogDTO(
                id=l["id"],
                job_id=l["job_id"],
                level=l["level"],
                stage=l["stage"],
                message=l["message"],
                created_at=l["created_at"],
            )
            for l in log_rows
        ]
        return JobDetail(
            **summary.model_dump(),
            source_video=source_video,
            clips=clips,
            logs=logs,
        )

    def _row_to_job_summary(self, row: sqlite3.Row) -> JobSummary:
        return JobSummary(
            id=row["id"],
            automation_type=row["automation_type"],
            status=row["status"],
            mode=row["mode"],
            progress=row["progress"],
            current_stage=row["current_stage"],
            error=row["error"],
            config=json.loads(row["config_json"]),
            source_title=row["source_title"],
            source_thumbnail=row["source_thumbnail"],
            clip_count=row["clip_count"] or 0,
            uploaded_count=row["uploaded_count"] or 0,
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    # -------------------- SOURCE VIDEOS --------------------

    def save_source_video(
        self,
        job_id: str,
        *,
        youtube_id: str,
        url: str,
        title: str,
        channel: str,
        duration_sec: float,
        thumbnail_url: str,
        video_path: str | None = None,
        transcript: list[dict[str, Any]] | None = None,
        heatmap: list[dict[str, Any]] | None = None,
    ) -> str:
        src_id = uuid.uuid4().hex[:12]
        now = utc_now()
        with self._lock:
            existing = self._conn.execute(
                "SELECT id FROM source_videos WHERE job_id = ?", (job_id,)
            ).fetchone()
            if existing:
                src_id = existing["id"]
                self._conn.execute(
                    """
                    UPDATE source_videos
                    SET youtube_id=?, url=?, title=?, channel=?, duration_sec=?, thumbnail_url=?,
                        video_path=?, transcript_json=?, heatmap_json=?
                    WHERE id=?
                    """,
                    (
                        youtube_id,
                        url,
                        title,
                        channel,
                        duration_sec,
                        thumbnail_url,
                        video_path,
                        json.dumps(transcript or []),
                        json.dumps(heatmap or []),
                        src_id,
                    ),
                )
            else:
                self._conn.execute(
                    """
                    INSERT INTO source_videos
                    (id, job_id, youtube_id, url, title, channel, duration_sec, thumbnail_url,
                     video_path, transcript_json, heatmap_json, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        src_id,
                        job_id,
                        youtube_id,
                        url,
                        title,
                        channel,
                        duration_sec,
                        thumbnail_url,
                        video_path,
                        json.dumps(transcript or []),
                        json.dumps(heatmap or []),
                        now,
                    ),
                )
            self._conn.commit()
        return src_id

    def get_source_video_full(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM source_videos WHERE job_id = ?", (job_id,)
            ).fetchone()
            if not row:
                return None
            return {
                "id": row["id"],
                "job_id": row["job_id"],
                "youtube_id": row["youtube_id"],
                "url": row["url"],
                "title": row["title"],
                "channel": row["channel"],
                "duration_sec": row["duration_sec"],
                "thumbnail_url": row["thumbnail_url"],
                "video_path": row["video_path"],
                "transcript": json.loads(row["transcript_json"] or "[]"),
                "heatmap": json.loads(row["heatmap_json"] or "[]"),
            }

    def _row_to_source_video(self, row: sqlite3.Row) -> SourceVideoDTO:
        return SourceVideoDTO(
            id=row["id"],
            job_id=row["job_id"],
            youtube_id=row["youtube_id"],
            url=row["url"],
            title=row["title"],
            channel=row["channel"],
            duration_sec=row["duration_sec"],
            thumbnail_url=row["thumbnail_url"],
            video_path=row["video_path"],
        )

    # -------------------- CLIPS --------------------

    def create_clip(
        self,
        *,
        job_id: str,
        source_video_id: str | None,
        clip_index: int,
        start_sec: float,
        end_sec: float,
        title: str,
        description: str,
        hashtags: list[str],
        viral_score: int,
        hook_reason: str,
        crop_mode: str,
        bg_animation: str = "retro_grid",
        subtitle_enabled: bool,
        watermark: WatermarkConfig,
        source_credit: SourceCreditConfig | None = None,
        upload_privacy: str = "private",
    ) -> ClipDTO:
        clip_id = uuid.uuid4().hex[:12]
        now = utc_now()
        sc = source_credit or SourceCreditConfig()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO clips (
                    id, job_id, source_video_id, clip_index, start_sec, end_sec,
                    title, description, hashtags_json, viral_score, hook_reason,
                    crop_mode, bg_animation, subtitle_enabled, watermark_config_json,
                    source_credit_config_json, status,
                    upload_privacy, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'proposed', ?, ?, ?)
                """,
                (
                    clip_id,
                    job_id,
                    source_video_id,
                    clip_index,
                    round(float(start_sec), 3),
                    round(float(end_sec), 3),
                    title,
                    description,
                    json.dumps(hashtags),
                    int(viral_score),
                    hook_reason,
                    crop_mode,
                    bg_animation,
                    1 if subtitle_enabled else 0,
                    watermark.model_dump_json(),
                    sc.model_dump_json(),
                    upload_privacy,
                    now,
                    now,
                ),
            )
            self._conn.commit()
        clip = self.get_clip(clip_id)
        assert clip is not None
        return clip

    def get_clip(self, clip_id: str) -> ClipDTO | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM clips WHERE id = ?", (clip_id,)).fetchone()
            return self._row_to_clip(row) if row else None

    def list_clips_for_job(self, job_id: str) -> list[ClipDTO]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM clips WHERE job_id = ? ORDER BY clip_index ASC", (job_id,)
            ).fetchall()
            return [self._row_to_clip(r) for r in rows]

    def update_clip(self, clip_id: str, **kwargs: Any) -> ClipDTO | None:
        allowed = {
            "start_sec",
            "end_sec",
            "title",
            "description",
            "hashtags",
            "viral_score",
            "hook_reason",
            "crop_mode",
            "bg_animation",
            "subtitle_enabled",
            "watermark",
            "source_credit",
            "status",
            "output_path",
            "subtitle_path",
            "upload_privacy",
            "youtube_video_id",
            "youtube_url",
            "error",
        }
        fields: list[str] = ["updated_at = ?"]
        params: list[Any] = [utc_now()]
        for key, val in kwargs.items():
            if key not in allowed:
                continue
            if key == "hashtags":
                fields.append("hashtags_json = ?")
                params.append(json.dumps(val))
            elif key == "subtitle_enabled":
                fields.append("subtitle_enabled = ?")
                params.append(1 if val else 0)
            elif key == "watermark":
                wm = val if isinstance(val, WatermarkConfig) else WatermarkConfig.model_validate(val)
                fields.append("watermark_config_json = ?")
                params.append(wm.model_dump_json())
            elif key == "source_credit":
                sc = (
                    val
                    if isinstance(val, SourceCreditConfig)
                    else SourceCreditConfig.model_validate(val)
                )
                fields.append("source_credit_config_json = ?")
                params.append(sc.model_dump_json())
            else:
                fields.append(f"{key} = ?")
                params.append(val)
        params.append(clip_id)
        with self._lock:
            self._conn.execute(f"UPDATE clips SET {', '.join(fields)} WHERE id = ?", params)
            self._conn.commit()
        return self.get_clip(clip_id)

    def _row_to_clip(self, row: sqlite3.Row) -> ClipDTO:
        wm_raw = row["watermark_config_json"] or "{}"
        try:
            wm = WatermarkConfig.model_validate_json(wm_raw)
        except Exception:
            wm = WatermarkConfig()

        sc_raw = row["source_credit_config_json"] if "source_credit_config_json" in row.keys() else "{}"
        try:
            sc = SourceCreditConfig.model_validate_json(sc_raw or "{}")
        except Exception:
            sc = SourceCreditConfig()

        output_path = row["output_path"]
        has_file = bool(output_path and Path(output_path).is_file())
        start_sec = float(row["start_sec"])
        end_sec = float(row["end_sec"])
        raw_bg_anim = row["bg_animation"] if "bg_animation" in row.keys() else "retro_grid"
        bg_anim = "none" if raw_bg_anim == "none" else "retro_grid"
        return ClipDTO(
            id=row["id"],
            job_id=row["job_id"],
            source_video_id=row["source_video_id"],
            clip_index=row["clip_index"],
            start_sec=start_sec,
            end_sec=end_sec,
            duration_sec=round(max(0.0, end_sec - start_sec), 2),
            title=row["title"],
            description=row["description"] or "",
            hashtags=json.loads(row["hashtags_json"] or "[]"),
            viral_score=row["viral_score"],
            hook_reason=row["hook_reason"] or "",
            crop_mode=row["crop_mode"],
            bg_animation=bg_anim,
            subtitle_enabled=bool(row["subtitle_enabled"]),
            watermark=wm,
            source_credit=sc,
            status=row["status"],
            output_path=output_path,
            subtitle_path=row["subtitle_path"],
            video_url=f"/api/media/clips/{row['id']}/video" if has_file else None,
            download_url=f"/api/media/clips/{row['id']}/download" if has_file else None,
            upload_privacy=row["upload_privacy"],
            youtube_video_id=row["youtube_video_id"],
            youtube_url=row["youtube_url"],
            error=row["error"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    # -------------------- LOGS --------------------

    def add_log(self, job_id: str, stage: str, message: str, level: str = "info") -> JobLogDTO:
        now = utc_now()
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO job_logs (job_id, level, stage, message, created_at) VALUES (?, ?, ?, ?, ?)",
                (job_id, level, stage, message, now),
            )
            self._conn.commit()
            log_id = int(cur.lastrowid or 0)
        return JobLogDTO(
            id=log_id,
            job_id=job_id,
            level=level,
            stage=stage,
            message=message,
            created_at=now,
        )
