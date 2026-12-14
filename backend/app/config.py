from __future__ import annotations

import os
import platform
import shutil
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


def _find_project_root() -> Path:
    """Resolve the repository root regardless of working directory."""
    here = Path(__file__).resolve()
    # backend/app/config.py -> backend -> repo root
    backend_dir = here.parent.parent
    repo_root = backend_dir.parent
    if (repo_root / "backend").is_dir():
        return repo_root
    return backend_dir


PROJECT_ROOT = _find_project_root()


def _resolve_path(raw: str) -> Path:
    p = Path(raw)
    if p.is_absolute():
        return p
    return (PROJECT_ROOT / p).resolve()


def resolve_binary(configured: str, default_name: str) -> str:
    """Resolve executable path across Linux, macOS, and Windows (including WinGet installs)."""
    candidate = (configured or default_name).strip()
    if candidate:
        p = Path(candidate)
        if p.is_file():
            return str(p)
        found = shutil.which(candidate)
        if found:
            return found

    found_default = shutil.which(default_name)
    if found_default:
        return found_default

    if platform.system() == "Windows":
        exe_name = f"{default_name}.exe" if not default_name.lower().endswith(".exe") else default_name
        local_app_data = os.environ.get("LOCALAPPDATA", "")
        search_roots = []
        if local_app_data:
            winget_root = Path(local_app_data) / "Microsoft" / "WinGet"
            link_candidate = winget_root / "Links" / exe_name
            if link_candidate.is_file():
                return str(link_candidate)
            packages_dir = winget_root / "Packages"
            if packages_dir.is_dir():
                for match in packages_dir.glob(f"*FFmpeg*/**/bin/{exe_name}"):
                    if match.is_file():
                        return str(match)
        for common in [
            Path("C:/ffmpeg/bin") / exe_name,
            Path("C:/Program Files/ffmpeg/bin") / exe_name,
        ]:
            if common.is_file():
                return str(common)

    return candidate or default_name


def default_subtitle_font() -> str:
    if platform.system() == "Windows":
        return "Arial"
    return "DejaVu Sans"


class EnvSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    llm_base_url: str = "http://localhost:20128/v1"
    llm_api_key: str = "9router"
    llm_default_model: str = ""

    data_dir: str = "data"
    backend_host: str = "127.0.0.1"
    backend_port: int = 8000
    ffmpeg_path: str = "ffmpeg"
    ffprobe_path: str = "ffprobe"
    subtitle_font: str = ""

    vps_basic_auth: str = ""

    youtube_client_secrets_file: str = "data/client_secrets.json"
    youtube_token_file: str = "data/youtube_token.json"
    youtube_oauth_redirect_uri: str = "http://127.0.0.1:8000/api/auth/youtube/callback"

    @property
    def data_path(self) -> Path:
        p = _resolve_path(self.data_dir)
        p.mkdir(parents=True, exist_ok=True)
        (p / "media").mkdir(parents=True, exist_ok=True)
        (p / "assets").mkdir(parents=True, exist_ok=True)
        return p

    @property
    def db_path(self) -> Path:
        return self.data_path / "mediajosjis.db"

    @property
    def media_dir(self) -> Path:
        p = self.data_path / "media"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def assets_dir(self) -> Path:
        p = self.data_path / "assets"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def default_watermark_image_path(self) -> Path:
        return self.assets_dir / "watermark.png"

    @property
    def client_secrets_path(self) -> Path:
        return _resolve_path(self.youtube_client_secrets_file)

    @property
    def token_path(self) -> Path:
        return _resolve_path(self.youtube_token_file)

    @property
    def frontend_dist_dir(self) -> Path:
        return PROJECT_ROOT / "frontend" / "dist"


env_settings = EnvSettings()
