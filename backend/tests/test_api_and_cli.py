import base64
import io
import json
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image
from typer.testing import CliRunner

from app.cli import app as cli_app
from app.config import EnvSettings
from app.main import create_app
from app.runtime import build_runtime


def test_api_core_endpoints_and_watermark_upload(tmp_path: Path):
    env = EnvSettings(data_dir=str(tmp_path / "data"))
    rt = build_runtime(env)
    app = create_app(runtime=rt, headless=True)

    with TestClient(app) as client:
        assert client.get("/api/health/ping").json() == {"status": "ok"}

        autos = client.get("/api/automations").json()
        assert any(a["name"] == "youtube_clipper" for a in autos)

        # Settings read & update
        s = client.get("/api/settings").json()
        assert s["llm_base_url"] == "http://localhost:20128/v1"
        updated = client.put(
            "/api/settings",
            json={
                "default_clip_count": 4,
                "default_watermark": {
                    "enabled": True,
                    "type": "text",
                    "text": "@josjis",
                    "position": "top_left",
                    "opacity": 0.8,
                    "scale_pct": 18,
                    "font_size": 34,
                },
            },
        ).json()
        assert updated["default_clip_count"] == 4
        assert updated["default_watermark"]["text"] == "@josjis"

        # Upload watermark PNG image
        buf = io.BytesIO()
        Image.new("RGBA", (120, 60), (255, 0, 128, 200)).save(buf, format="PNG")
        resp = client.post(
            "/api/settings/watermark-image",
            files={"file": ("logo.png", buf.getvalue(), "image/png")},
        )
        assert resp.status_code == 200
        assert resp.json()["saved"] is True

        img_resp = client.get("/api/media/watermark")
        assert img_resp.status_code == 200
        assert img_resp.headers["content-type"] == "image/png"

        del_resp = client.delete("/api/settings/watermark-image")
        assert del_resp.status_code == 200
        assert client.get("/api/media/watermark").status_code == 404

        # Jobs list initially empty
        assert client.get("/api/jobs").json() == []

    rt.db.close()


def test_vps_basic_auth_guard(tmp_path: Path):
    env = EnvSettings(data_dir=str(tmp_path / "data"), vps_basic_auth="admin:secret123")
    rt = build_runtime(env)
    app = create_app(runtime=rt, headless=True)

    with TestClient(app) as client:
        # Health ping always allowed for Docker healthcheck
        assert client.get("/api/health/ping").status_code == 200
        # Protected route rejects missing credentials
        assert client.get("/api/settings").status_code == 401
        # Correct credentials pass
        token = base64.b64encode(b"admin:secret123").decode("ascii")
        assert (
            client.get("/api/settings", headers={"Authorization": f"Basic {token}"}).status_code
            == 200
        )

    rt.db.close()


def test_cli_doctor_and_status_json():
    runner = CliRunner()
    res = runner.invoke(cli_app, ["doctor", "--json"])
    assert res.exit_code == 0
    data = json.loads(res.stdout)
    assert data["ffmpeg"]["ok"] is True
    assert data["libass"]["ok"] is True

    st_res = runner.invoke(cli_app, ["status", "--json"])
    assert st_res.exit_code == 0
    assert isinstance(json.loads(st_res.stdout), list)
