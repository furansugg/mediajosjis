import subprocess
from pathlib import Path

from app.automations.youtube_clipper.boundary_optimizer import (
    detect_silence_near,
    optimize_clip_boundaries,
)
from app.config import resolve_binary
from app.models import TranscriptSegment, TranscriptWord


def _build_word_transcript() -> list[TranscriptSegment]:
    return [
        TranscriptSegment(
            start=0.5,
            end=6.8,
            text="Halo teman teman hari ini kita bahas topik seru.",
            words=[
                TranscriptWord(text="Halo", start=0.5, end=1.0),
                TranscriptWord(text="teman", start=1.1, end=1.6),
                TranscriptWord(text="teman", start=1.7, end=2.2),
                TranscriptWord(text="hari", start=2.3, end=2.9),
                TranscriptWord(text="ini", start=3.0, end=3.5),
                TranscriptWord(text="kita", start=3.6, end=4.1),
                TranscriptWord(text="bahas", start=4.2, end=4.9),
                TranscriptWord(text="topik", start=5.0, end=5.7),
                TranscriptWord(text="seru.", start=5.8, end=6.8),
            ],
        ),
        TranscriptSegment(
            start=8.0,
            end=16.5,
            text="Rahasia utama biar video shorts langsung naik adalah hook tiga detik pertama.",
            words=[
                TranscriptWord(text="Rahasia", start=8.0, end=8.7),
                TranscriptWord(text="utama", start=8.8, end=9.4),
                TranscriptWord(text="biar", start=9.5, end=10.0),
                TranscriptWord(text="video", start=10.1, end=10.7),
                TranscriptWord(text="shorts", start=10.8, end=11.4),
                TranscriptWord(text="langsung", start=11.5, end=12.2),
                TranscriptWord(text="naik", start=12.3, end=12.9),
                TranscriptWord(text="adalah", start=13.0, end=13.7),
                TranscriptWord(text="hook", start=13.8, end=14.3),
                TranscriptWord(text="tiga", start=14.4, end=14.9),
                TranscriptWord(text="detik", start=15.0, end=15.6),
                TranscriptWord(text="pertama.", start=15.7, end=16.5),
            ],
        ),
        TranscriptSegment(
            start=17.4,
            end=26.2,
            text="Kalau pembukaannya lambat penonton pasti skip dalam sekejap dan tidak jadi nonton.",
            words=[
                TranscriptWord(text="Kalau", start=17.4, end=18.0),
                TranscriptWord(text="pembukaannya", start=18.1, end=19.2),
                TranscriptWord(text="lambat", start=19.3, end=20.0),
                TranscriptWord(text="penonton", start=20.1, end=20.9),
                TranscriptWord(text="pasti", start=21.0, end=21.6),
                TranscriptWord(text="skip", start=21.7, end=22.3),
                TranscriptWord(text="dalam", start=22.4, end=23.0),
                TranscriptWord(text="sekejap", start=23.1, end=24.0),
                TranscriptWord(text="dan", start=24.1, end=24.4),
                TranscriptWord(text="tidak", start=24.5, end=25.0),
                TranscriptWord(text="jadi", start=25.1, end=25.5),
                TranscriptWord(text="nonton.", start=25.6, end=26.2),
            ],
        ),
        TranscriptSegment(
            start=27.8,
            end=32.0,
            text="Terima kasih sudah menonton sampai jumpa.",
            words=[
                TranscriptWord(text="Terima", start=27.8, end=28.5),
                TranscriptWord(text="kasih", start=28.6, end=29.2),
                TranscriptWord(text="sudah", start=29.3, end=29.9),
                TranscriptWord(text="menonton", start=30.0, end=30.8),
                TranscriptWord(text="sampai", start=30.9, end=31.4),
                TranscriptWord(text="jumpa.", start=31.5, end=32.0),
            ],
        ),
    ]


def test_quote_anchored_word_alignment():
    transcript = _build_word_transcript()
    # LLM approximate timestamps are off by ~2 seconds, but quotes match exact opening/closing words
    res = optimize_clip_boundaries(
        start_sec=10.2,
        end_sec=24.0,
        video_duration=35.0,
        min_duration=10.0,
        max_duration=30.0,
        transcript=transcript,
        start_quote="Rahasia utama biar video",
        end_quote="tidak jadi nonton.",
        use_audio_silence=False,
    )
    assert "start_quote" in res.methods
    assert "end_quote" in res.methods
    # Word "Rahasia" starts at 8.0s (with ~0.14s pre-pad -> ~7.86s)
    assert 7.7 <= res.start_sec <= 8.05
    # Word "nonton." ends at 26.2s (with ~0.24s post-pad -> ~26.44s)
    assert 26.2 <= res.end_sec <= 26.6


def test_sentence_and_pause_snapping_without_quotes():
    transcript = _build_word_transcript()
    # Rough mid-sentence start (9.2s inside sentence 2) and mid-sentence end (24.7s before "nonton.")
    res = optimize_clip_boundaries(
        start_sec=9.2,
        end_sec=24.7,
        video_duration=35.0,
        min_duration=10.0,
        max_duration=30.0,
        transcript=transcript,
        use_audio_silence=False,
    )
    assert "start_sentence_snap" in res.methods
    assert "end_sentence_snap" in res.methods
    # Should snap cleanly back to sentence start "Rahasia" (~8.0s) and forward to "nonton." (~26.2s)
    assert 7.7 <= res.start_sec <= 8.1
    assert 26.1 <= res.end_sec <= 26.6


def test_ffmpeg_acoustic_silence_refinement(tmp_path: Path):
    """Create a real audio/video file with silence [0-1.5s], tone [1.5-6.5s], silence [6.5-8.5s]."""
    ffmpeg_bin = resolve_binary("ffmpeg", "ffmpeg")
    media = tmp_path / "speech_and_silence.mp4"
    subprocess.run(
        [
            ffmpeg_bin,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=640x360:rate=30:duration=8.5",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=44100:cl=mono:d=1.5",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=44100:duration=5.0",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=44100:cl=mono:d=2.0",
            "-filter_complex",
            "[1:a][2:a][3:a]concat=n=3:v=0:a=1[aout]",
            "-map",
            "0:v",
            "-map",
            "[aout]",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(media),
        ],
        check=True,
    )

    silences_start = detect_silence_near(media, 1.5, video_duration=8.5, window_radius=2.0)
    assert any(iv.start <= 0.1 and iv.end >= 1.35 for iv in silences_start)

    # Rough start at 2.2s (inside active tone) and rough end at 5.8s (before tone ends at 6.5s)
    res = optimize_clip_boundaries(
        start_sec=2.2,
        end_sec=5.8,
        video_duration=8.5,
        min_duration=3.0,
        max_duration=7.0,
        transcript=[],
        media_path=media,
        use_audio_silence=True,
    )
    assert "audio_silence_start" in res.methods
    assert "audio_silence_end" in res.methods
    # Start should snap just before tone onset (~1.38s), end just after tone finishes (~6.68s)
    assert 1.2 <= res.start_sec <= 1.55
    assert 6.45 <= res.end_sec <= 6.85


def test_smart_snap_api_endpoint(tmp_path: Path):
    from fastapi.testclient import TestClient

    from app.config import EnvSettings
    from app.main import create_app
    from app.models import WatermarkConfig
    from app.runtime import build_runtime

    env = EnvSettings(data_dir=str(tmp_path / "data"))
    rt = build_runtime(env)
    app = create_app(runtime=rt, headless=True)

    transcript = _build_word_transcript()
    job_id = rt.db.create_job("youtube_clipper", "semi_auto", {"url": "https://youtu.be/demo1234567"})
    src_id = rt.db.save_source_video(
        job_id,
        youtube_id="demo1234567",
        url="https://youtu.be/demo1234567",
        title="Demo",
        channel="Lab",
        duration_sec=35.0,
        thumbnail_url="",
        transcript=[s.model_dump() for s in transcript],
    )
    clip = rt.db.create_clip(
        job_id=job_id,
        source_video_id=src_id,
        clip_index=1,
        start_sec=9.2,
        end_sec=24.7,
        title="Test",
        description="",
        hashtags=["#Shorts"],
        viral_score=85,
        hook_reason="",
        crop_mode="center_crop",
        subtitle_enabled=True,
        watermark=WatermarkConfig(),
    )

    with TestClient(app) as client:
        resp = client.post(
            f"/api/clips/{clip.id}/smart-snap",
            json={"start_sec": 9.2, "end_sec": 24.7},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert 7.7 <= body["start_sec"] <= 8.1
        assert 26.1 <= body["end_sec"] <= 26.6
        assert "start_sentence_snap" in body["methods"]

    rt.db.close()


def test_normalize_youtube_json3_rolling_end_inflation():
    from app.automations.youtube_clipper.boundary_optimizer import normalize_word_timings

    # Mimics real YouTube json3 where 'massa.' inherits a 3.36s display duration overlapping 'Fisikawan'
    raw = [
        TranscriptWord(text="dengan", start=510.00, end=512.48),
        TranscriptWord(text="massa.", start=510.64, end=514.00),
        TranscriptWord(text="Fisikawan", start=512.48, end=513.00),
        TranscriptWord(text="Inggris", start=513.00, end=513.28),
    ]
    norm = normalize_word_timings(raw)
    assert norm[0].end <= 510.64
    assert norm[1].end < 511.50  # True ~1.2s pause before 'Fisikawan' at 512.48 is recovered!
    assert (norm[2].start - norm[1].end) >= 0.8
