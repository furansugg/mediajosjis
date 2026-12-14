from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, urlparse

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow, InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

from app.config import EnvSettings, env_settings
from app.models import ClipDTO, YouTubeAuthStatus
from app.uploaders.base import BaseUploader, UploadOptions, UploadResult

YOUTUBE_SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]

# Keep active web OAuth flows by state so PKCE code_verifier persists cleanly across callback
_pending_web_flows: dict[str, Flow] = {}


def format_shorts_metadata(clip: ClipDTO, add_shorts_hashtag: bool = True) -> tuple[str, str, list[str]]:
    title = clip.title.strip() or f"Highlight Clip #{clip.clip_index}"
    tags_clean = [h.lstrip("#").strip() for h in clip.hashtags if h.lstrip("#").strip()]
    hashtag_str = " ".join(f"#{t}" for t in tags_clean)

    if add_shorts_hashtag and "#shorts" not in title.lower() and "#shorts" not in hashtag_str.lower():
        hashtag_str = ("#Shorts " + hashtag_str).strip()
        if "Shorts" not in tags_clean:
            tags_clean.insert(0, "Shorts")

    if len(title) > 100:
        title = title[:97].rstrip() + "..."

    desc_parts = [clip.description.strip()] if clip.description.strip() else []
    if hashtag_str:
        desc_parts.append(hashtag_str)
    description = "\n\n".join(desc_parts)[:4900]
    return title, description, tags_clean[:15]


class YouTubeUploader(BaseUploader):
    platform_name = "youtube_shorts"

    def __init__(self, cfg: EnvSettings | None = None) -> None:
        self.env = cfg or env_settings

    @property
    def client_secrets_path(self) -> Path:
        return self.env.client_secrets_path

    @property
    def token_path(self) -> Path:
        return self.env.token_path

    def has_client_secrets(self) -> bool:
        return self.client_secrets_path.is_file()

    def save_client_secrets(self, raw_json: bytes | str) -> None:
        text = raw_json.decode("utf-8") if isinstance(raw_json, bytes) else raw_json
        data = json.loads(text)
        if not isinstance(data, dict) or not ("web" in data or "installed" in data):
            raise ValueError("Invalid Google OAuth client_secrets.json (missing 'web' or 'installed' key)")
        self.client_secrets_path.parent.mkdir(parents=True, exist_ok=True)
        self.client_secrets_path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def import_token_json(self, raw_json: bytes | str) -> None:
        text = raw_json.decode("utf-8") if isinstance(raw_json, bytes) else raw_json
        data = json.loads(text)
        if not isinstance(data, dict) or ("refresh_token" not in data and "token" not in data):
            raise ValueError("Invalid youtube_token.json (missing token / refresh_token)")
        self.token_path.parent.mkdir(parents=True, exist_ok=True)
        self.token_path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def disconnect(self) -> None:
        if self.token_path.is_file():
            self.token_path.unlink()

    def load_credentials(self) -> Credentials | None:
        if not self.token_path.is_file():
            return None
        try:
            creds = Credentials.from_authorized_user_file(str(self.token_path), YOUTUBE_SCOPES)
        except Exception:
            return None

        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
            self._save_credentials(creds)
        return creds if (creds and creds.valid) else None

    def _save_credentials(self, creds: Credentials) -> None:
        self.token_path.parent.mkdir(parents=True, exist_ok=True)
        self.token_path.write_text(creds.to_json(), encoding="utf-8")

    def is_authenticated(self) -> bool:
        return self.load_credentials() is not None

    # -------------------- WEB OAUTH FLOW --------------------

    def create_web_auth_url(self, redirect_uri: str | None = None) -> tuple[str, str]:
        if not self.has_client_secrets():
            raise RuntimeError(
                f"Google OAuth client_secrets.json not found at {self.client_secrets_path}. "
                "Upload it in Settings first."
            )
        target_redirect = redirect_uri or self.env.youtube_oauth_redirect_uri
        flow = Flow.from_client_secrets_file(
            str(self.client_secrets_path),
            scopes=YOUTUBE_SCOPES,
            redirect_uri=target_redirect,
        )
        auth_url, state = flow.authorization_url(
            access_type="offline",
            include_granted_scopes="true",
            prompt="consent",
        )
        _pending_web_flows[state] = flow
        return auth_url, state

    def exchange_web_code(self, state: str, code: str, redirect_uri: str | None = None) -> Credentials:
        flow = _pending_web_flows.pop(state, None)
        if flow is None:
            if not self.has_client_secrets():
                raise RuntimeError("client_secrets.json missing")
            flow = Flow.from_client_secrets_file(
                str(self.client_secrets_path),
                scopes=YOUTUBE_SCOPES,
                redirect_uri=redirect_uri or self.env.youtube_oauth_redirect_uri,
            )
        os.environ["OAUTHLIB_RELAX_TOKEN_SCOPE"] = "1"
        flow.fetch_token(code=code)
        creds = flow.credentials
        self._save_credentials(creds)
        return creds

    # -------------------- HEADLESS / CLI OAUTH FLOWS --------------------

    def authorize_local_server(self, port: int = 0) -> Credentials:
        if not self.has_client_secrets():
            raise RuntimeError(f"client_secrets.json not found at {self.client_secrets_path}")
        flow = InstalledAppFlow.from_client_secrets_file(str(self.client_secrets_path), YOUTUBE_SCOPES)
        creds = flow.run_local_server(port=port, access_type="offline", prompt="consent")
        self._save_credentials(creds)
        return creds

    def start_console_auth(self, redirect_uri: str | None = None) -> tuple[Flow, str]:
        """For headless Linux VPS without a local browser."""
        if not self.has_client_secrets():
            raise RuntimeError(f"client_secrets.json not found at {self.client_secrets_path}")
        target_redirect = redirect_uri or self.env.youtube_oauth_redirect_uri
        flow = Flow.from_client_secrets_file(
            str(self.client_secrets_path),
            scopes=YOUTUBE_SCOPES,
            redirect_uri=target_redirect,
        )
        auth_url, _ = flow.authorization_url(
            access_type="offline",
            include_granted_scopes="true",
            prompt="consent",
        )
        return flow, auth_url

    def finish_console_auth(self, flow: Flow, pasted_code_or_url: str) -> Credentials:
        raw = pasted_code_or_url.strip()
        code = raw
        if raw.startswith("http://") or raw.startswith("https://"):
            qs = parse_qs(urlparse(raw).query)
            if "code" in qs and qs["code"]:
                code = qs["code"][0]
        os.environ["OAUTHLIB_RELAX_TOKEN_SCOPE"] = "1"
        flow.fetch_token(code=code)
        creds = flow.credentials
        self._save_credentials(creds)
        return creds

    # -------------------- CHANNEL STATUS & UPLOAD --------------------

    def get_status(self) -> YouTubeAuthStatus:
        has_secrets = self.has_client_secrets()
        creds = self.load_credentials()
        if not creds:
            return YouTubeAuthStatus(
                has_client_secrets=has_secrets,
                authenticated=False,
                redirect_uri=self.env.youtube_oauth_redirect_uri,
            )
        try:
            youtube = build("youtube", "v3", credentials=creds, cache_discovery=False)
            resp = youtube.channels().list(part="snippet", mine=True).execute()
            items = resp.get("items") or []
            if not items:
                return YouTubeAuthStatus(
                    has_client_secrets=has_secrets,
                    authenticated=True,
                    redirect_uri=self.env.youtube_oauth_redirect_uri,
                    error="Authenticated, but no YouTube channel found for this Google account",
                )
            ch = items[0]
            snippet = ch.get("snippet") or {}
            thumb = (snippet.get("thumbnails") or {}).get("default", {}).get("url")
            return YouTubeAuthStatus(
                has_client_secrets=has_secrets,
                authenticated=True,
                channel_id=ch.get("id"),
                channel_title=snippet.get("title"),
                channel_thumbnail=thumb,
                redirect_uri=self.env.youtube_oauth_redirect_uri,
            )
        except Exception as exc:
            return YouTubeAuthStatus(
                has_client_secrets=has_secrets,
                authenticated=True,
                redirect_uri=self.env.youtube_oauth_redirect_uri,
                error=f"Token saved, channel lookup failed: {exc}",
            )

    def upload(
        self,
        clip: ClipDTO,
        options: UploadOptions,
        on_progress: Callable[[int], None] | None = None,
    ) -> UploadResult:
        if not clip.output_path or not Path(clip.output_path).is_file():
            raise FileNotFoundError(f"Rendered clip file missing: {clip.output_path}")

        title, description, tags = format_shorts_metadata(
            clip, add_shorts_hashtag=options.add_shorts_hashtag
        )

        if options.dry_run:
            if on_progress:
                on_progress(50)
                on_progress(100)
            fake_id = f"dryrun_{clip.id}"
            return UploadResult(
                platform=self.platform_name,
                video_id=fake_id,
                url=f"https://www.youtube.com/shorts/{fake_id}",
                privacy_status=options.privacy_status,
                dry_run=True,
            )

        creds = self.load_credentials()
        if not creds:
            raise RuntimeError(
                "YouTube account is not connected. Sign in via Settings UI or `mediajosjis auth youtube`."
            )

        status_body: dict[str, Any] = {
            "privacyStatus": options.privacy_status,
            "selfDeclaredMadeForKids": False,
        }
        if options.publish_at:
            # YouTube Data API requires privacyStatus='private' when publishAt is set
            status_body["privacyStatus"] = "private"
            status_body["publishAt"] = options.publish_at

        body = {
            "snippet": {
                "title": title,
                "description": description,
                "tags": tags,
                "categoryId": "22",  # People & Blogs (safe general default)
            },
            "status": status_body,
        }

        youtube = build("youtube", "v3", credentials=creds, cache_discovery=False)
        media = MediaFileUpload(
            str(clip.output_path),
            mimetype="video/mp4",
            chunksize=2 * 1024 * 1024,
            resumable=True,
        )
        request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)

        response = None
        while response is None:
            status_chunk, response = request.next_chunk()
            if status_chunk and on_progress:
                on_progress(int(status_chunk.progress() * 100))

        video_id = str(response.get("id") or "")
        if not video_id:
            raise RuntimeError(f"YouTube API upload returned unexpected response: {response}")

        if on_progress:
            on_progress(100)

        return UploadResult(
            platform=self.platform_name,
            video_id=video_id,
            url=f"https://www.youtube.com/shorts/{video_id}",
            privacy_status=status_body["privacyStatus"],
            dry_run=False,
        )
