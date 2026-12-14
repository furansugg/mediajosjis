import httpx
import pytest
import respx

from app.automations.youtube_clipper.analyzer import analyze_highlights
from app.core.llm import NineRouterClient, extract_json_payload
from app.models import AppSettingsDTO, ClipJobConfig, HeatmapPoint, TranscriptSegment


def test_extract_json_payload_variants():
    assert extract_json_payload('{"a": 1}') == {"a": 1}
    fenced = 'Sure! Here is JSON:\n```json\n{"clips": [{"start_sec": 1}]}\n```\nHope this helps.'
    assert extract_json_payload(fenced)["clips"][0]["start_sec"] == 1


@pytest.mark.asyncio
async def test_9router_list_models_and_analyze():
    base_url = "http://localhost:20128/v1"
    with respx.mock(assert_all_called=True) as mock:
        mock.get(f"{base_url}/models").mock(
            return_value=httpx.Response(
                200,
                json={
                    "data": [
                        {"id": "combo/fast-free", "owned_by": "9router"},
                        {"id": "gemini-2.5-flash", "owned_by": "google"},
                    ]
                },
            )
        )
        mock.post(f"{base_url}/chat/completions").mock(
            return_value=httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "content": """```json
{
  "clips": [
    {
      "start_sec": 5.0,
      "end_sec": 40.0,
      "title": "Cara Cepat Automasi YouTube Shorts",
      "description": "Ringkasan langkah automasi.",
      "hashtags": ["automation", "youtube"],
      "viral_score": 92,
      "hook_reason": "Langsung masuk ke hasil akhir dalam 3 detik"
    },
    {
      "start_sec": 10.0,
      "end_sec": 42.0,
      "title": "Overlapping Duplicate Should Be Filtered",
      "description": "Duplicate",
      "hashtags": ["dup"],
      "viral_score": 70,
      "hook_reason": "Overlap"
    },
    {
      "start_sec": 60.0,
      "end_sec": 100.0,
      "title": "Tips Watermark Shorts Anti Ketutup UI",
      "description": "Posisi aman watermark.",
      "hashtags": ["#Shorts", "#Tips"],
      "viral_score": 88,
      "hook_reason": "Tips praktis langsung bisa dipakai"
    }
  ]
}
```"""
                            }
                        }
                    ]
                },
            )
        )

        client = NineRouterClient(base_url=base_url, api_key="9router")
        models = await client.list_models()
        assert len(models) == 2
        assert models[0].id == "combo/fast-free"

        # Reset mock route count by invoking analyze_highlights with explicit model
        mock.post(f"{base_url}/chat/completions").mock(
            return_value=httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "content": """{
  "clips": [
    {
      "start_sec": 5.0,
      "end_sec": 40.0,
      "title": "Cara Cepat Automasi YouTube Shorts",
      "description": "Ringkasan langkah automasi.",
      "hashtags": ["automation", "youtube"],
      "viral_score": 92,
      "hook_reason": "Langsung masuk ke hasil akhir"
    },
    {
      "start_sec": 10.0,
      "end_sec": 42.0,
      "title": "Overlap Duplicate",
      "description": "Overlap",
      "hashtags": ["dup"],
      "viral_score": 70,
      "hook_reason": "Overlap"
    },
    {
      "start_sec": 60.0,
      "end_sec": 100.0,
      "title": "Tips Watermark Shorts",
      "description": "Posisi aman.",
      "hashtags": ["#Shorts", "#Tips"],
      "viral_score": 88,
      "hook_reason": "Praktis"
    }
  ]
}"""
                            }
                        }
                    ]
                },
            )
        )

        transcript = [
            TranscriptSegment(start=0.0, end=45.0, text="Cara cepat automasi youtube shorts."),
            TranscriptSegment(start=55.0, end=105.0, text="Tips watermark shorts anti ketutup UI."),
        ]
        cfg = ClipJobConfig(
            url="https://youtu.be/demo1234567",
            clip_count=2,
            min_duration=20,
            max_duration=58,
            model="combo/fast-free",
        )
        settings = AppSettingsDTO(llm_base_url=base_url)

        clips, selector = await analyze_highlights(
            video_title="Demo Automation",
            video_duration=120.0,
            transcript=transcript,
            heatmap=[],
            config=cfg,
            settings=settings,
        )
        assert selector == "9router:combo/fast-free"
        assert len(clips) == 2
        assert clips[0].start_sec == 5.0
        assert "#Shorts" in clips[0].hashtags
        assert clips[1].start_sec == 60.0


@pytest.mark.asyncio
async def test_heatmap_fallback_when_9router_offline():
    base_url = "http://localhost:20128/v1"
    with respx.mock() as mock:
        mock.get(f"{base_url}/models").mock(side_effect=httpx.ConnectError("connection refused"))

        heatmap = [
            HeatmapPoint(start_time=15.0, end_time=20.0, value=0.95),
            HeatmapPoint(start_time=80.0, end_time=85.0, value=0.88),
        ]
        cfg = ClipJobConfig(
            url="https://youtu.be/demo1234567",
            clip_count=2,
            min_duration=20,
            max_duration=45,
        )
        settings = AppSettingsDTO(llm_base_url=base_url)

        clips, selector = await analyze_highlights(
            video_title="Podcast Seru",
            video_duration=120.0,
            transcript=[TranscriptSegment(start=0.0, end=120.0, text="Isi podcast")],
            heatmap=heatmap,
            config=cfg,
            settings=settings,
        )
        assert selector == "fallback"
        assert len(clips) == 2
        assert all(20.0 <= (c.end_sec - c.start_sec) <= 45.0 for c in clips)
