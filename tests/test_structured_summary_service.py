"""结构化总结服务测试。"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.features.structured_summary import service as service_module
from app.features.structured_summary.bilibili_subtitles import SubtitleSegment


def _settings(api_key: str) -> SimpleNamespace:
    return SimpleNamespace(
        ai_api_key=api_key,
        ai_base_url="https://api.test.invalid/v1",
        ai_model="test-model",
    )


def _segments() -> list[SubtitleSegment]:
    return [
        SubtitleSegment(0, 1, "线性模型是基础。"),
        SubtitleSegment(65, 66, "反向传播计算梯度。"),
    ]


def test_local_fallback_uses_subtitle_source(monkeypatch):
    monkeypatch.setattr(
        service_module,
        "get_subtitle_segments",
        lambda url, download_task_id: (_segments(), "bilibili_direct", None),
    )
    monkeypatch.setattr(service_module, "settings", _settings(""))
    result, _ = service_module.summarize_structured(URL, None, 800)
    assert result.source == "local"
    assert result.subtitle_source == "bilibili_direct"
    assert result.chapters
    assert "本地结构化降级" in (result.notice or "")


URL = "https://www.bilibili.com/video/BV19P4i68Eqg"


def test_ai_json_result(monkeypatch):
    monkeypatch.setattr(
        service_module,
        "get_subtitle_segments",
        lambda url, download_task_id: (_segments(), "yt_dlp", None),
    )
    monkeypatch.setattr(service_module, "settings", _settings("sk-test"))
    payload = json.dumps({
        "summary": "视频讲解模型训练。",
        "highlights": [{"text": "反向传播关键", "timestamp": "01:05"}],
        "chapters": [{"timestamp": "00:00", "seconds": 0, "title": "开场"}],
    }, ensure_ascii=False)
    monkeypatch.setattr(service_module, "_call_ai", lambda *args, **kwargs: f"```json\n{payload}\n```")

    result, _ = service_module.summarize_structured(URL, None, 800)
    assert result.source == "ai"
    assert result.subtitle_source == "yt_dlp"
    assert result.highlights[0].seconds == 65
    assert result.chapters[0].title == "开场"


def test_split_segments_respects_max_chunks(monkeypatch):
    monkeypatch.setattr(
        service_module,
        "config",
        SimpleNamespace(chunk_chars=1000, max_chunks=2),
    )
    segments = [SubtitleSegment(i * 10, i * 10 + 1, "字幕内容" * 60) for i in range(6)]
    chunks = service_module.split_segments(segments)
    assert len(chunks) == 2
    assert [segment.start for chunk in chunks for segment in chunk] == [s.start for s in segments]


def test_no_subtitles_raises(monkeypatch):
    def no_subtitles(url, download_task_id):
        raise HTTPException(status_code=400, detail="未找到创作者上传字幕")

    monkeypatch.setattr(service_module, "get_subtitle_segments", no_subtitles)
    with pytest.raises(HTTPException) as exc_info:
        service_module.summarize_structured(URL, None, 800)
    assert exc_info.value.status_code == 400
