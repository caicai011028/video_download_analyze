"""在线优先、本地兜底的学习分析与问答服务测试。"""
from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.config import settings
from app.features.structured_summary import learning_service as service_module
from app.features.structured_summary.local_catalog import LocalSubtitleTask
from app.features.structured_summary.models import (
    SummaryChapter,
    SummaryHighlight,
    VideoSummaryResult,
)


URL = "https://www.bilibili.com/video/BV19P4i68Eqg"
TASK = LocalSubtitleTask(
    task_id="task-1",
    title="测试视频",
    subtitle_files=[Path("video.zh.vtt")],
    languages=["zh"],
    video_url=URL,
)


def _result() -> VideoSummaryResult:
    return VideoSummaryResult(
        source="local",
        summary="视频概述",
        highlights=[SummaryHighlight(text="要点一", timestamp="00:10", seconds=10)],
        chapters=[SummaryChapter(title="第一章", timestamp="00:00", seconds=0)],
    )


def _segments():
    return [
        SimpleNamespace(start=0.0, end=5.0, text="开场字幕"),
        SimpleNamespace(start=10.0, end=15.0, text="要点字幕"),
    ]


@pytest.fixture()
def patched(monkeypatch):
    monkeypatch.setattr(service_module, "scan_local_subtitle_tasks", lambda: [TASK])
    monkeypatch.setattr(service_module, "find_task_for_url", lambda url: TASK)
    monkeypatch.setattr(service_module.summary_security, "validate_bilibili_url", lambda url: url)
    monkeypatch.setattr(
        service_module,
        "get_subtitle_segments",
        lambda url, download_task_id, cookie_content=None: (_segments(), "bilibili_direct", None),
    )
    monkeypatch.setattr(
        service_module,
        "summarize_segments",
        lambda segments, subtitle_source, subtitle_notice, max_length: _result(),
    )
    monkeypatch.setattr(service_module, "load_download_task_subtitles", lambda task_id: _segments())
    return service_module


def test_analyze_builds_result_transcript_and_context(patched):
    response = patched.analyze(None, "task-1", 3000)

    assert response.mode == "sync"
    assert response.context_id
    assert response.source_task_id == "task-1"
    assert response.video_url == URL
    assert response.result.summary == "视频概述"
    assert [line.timestamp for line in response.transcript] == ["00:00", "00:10"]
    assert [line.seconds for line in response.transcript] == [0, 10]
    assert response.transcript[1].text == "要点字幕"


def test_analyze_uses_online_subtitles_first(patched):
    response = patched.analyze(URL, None, 3000)
    assert response.source_task_id is None
    assert response.video_url == URL
    assert [line.text for line in response.transcript] == ["开场字幕", "要点字幕"]


def test_analyze_passes_cookie_to_subtitle_chain(patched, monkeypatch):
    seen = {}

    def capture(url, download_task_id, cookie_content=None):
        seen.update(url=url, task=download_task_id, cookie=cookie_content)
        return (_segments(), "bilibili_direct", None)

    monkeypatch.setattr(service_module, "get_subtitle_segments", capture)
    patched.analyze(URL, None, 3000, "SESSDATA=abc; bili_jct=def")
    assert seen == {"url": URL, "task": None, "cookie": "SESSDATA=abc; bili_jct=def"}


def test_analyze_falls_back_to_local_when_online_fails(patched, monkeypatch):
    def fail_online(url, download_task_id, cookie_content=None):
        raise HTTPException(status_code=400, detail="该视频字幕需要登录")

    monkeypatch.setattr(service_module, "get_subtitle_segments", fail_online)
    response = patched.analyze(URL, None, 3000)
    assert response.source_task_id == "task-1"
    assert response.video_url == URL
    assert [line.text for line in response.transcript] == ["开场字幕", "要点字幕"]


def test_analyze_reports_both_failures(patched, monkeypatch):
    def fail_online(url, download_task_id, cookie_content=None):
        raise HTTPException(status_code=400, detail="该视频字幕需要登录")

    monkeypatch.setattr(service_module, "get_subtitle_segments", fail_online)
    monkeypatch.setattr(service_module, "find_task_for_url", lambda url: None)
    with pytest.raises(HTTPException) as exc:
        patched.analyze(URL, None, 3000)
    assert exc.value.status_code == 400
    assert "需要登录" in str(exc.value.detail)
    assert "本地也未找到" in str(exc.value.detail)


def test_analyze_rejects_missing_task(patched, monkeypatch):
    monkeypatch.setattr(service_module, "scan_local_subtitle_tasks", lambda: [])
    with pytest.raises(HTTPException) as exc:
        patched.analyze(None, "missing", 3000)
    assert exc.value.status_code == 404


def test_analyze_requires_url_or_task(patched):
    with pytest.raises(HTTPException) as exc:
        patched.analyze(None, None, 3000)
    assert exc.value.status_code == 400


def test_ask_uses_local_fallback_without_api_key(patched, monkeypatch):
    monkeypatch.setattr(service_module, "settings", replace(settings, ai_api_key=""))
    context_id = patched.analyze(None, "task-1", 3000).context_id

    response = patched.ask(context_id, "开场讲了什么？", [])

    assert response.source == "local"
    assert "开场字幕" in response.answer
    assert response.notice
    assert [ref.text for ref in response.references] == ["开场字幕"]
    assert set(response.references[0].model_dump()) == {"seconds", "timestamp", "text", "start", "end"}


def test_ask_uses_ai_when_configured(patched, monkeypatch):
    monkeypatch.setattr(service_module, "settings", replace(settings, ai_api_key="test-key"))

    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {"content": "AI 回答"}}]}

    def fake_post(url, **kwargs):
        captured["url"] = url
        captured["messages"] = kwargs["json"]["messages"]
        return FakeResponse()

    monkeypatch.setattr("httpx.post", fake_post)
    context_id = patched.analyze(None, "task-1", 3000).context_id
    history = [SimpleNamespace(role="user", content="上一个问题")]

    response = patched.ask(context_id, "新问题？", history)

    assert response.source == "ai"
    assert response.answer == "AI 回答"
    assert [ref.text for ref in response.references] == ["开场字幕", "要点字幕"]
    assert captured["url"].endswith("/chat/completions")
    assert captured["messages"][-1] == {"role": "user", "content": "新问题？"}
    assert captured["messages"][1] == {"role": "user", "content": "上一个问题"}


def test_ask_references_fallback_to_first_lines_without_keywords(patched, monkeypatch):
    monkeypatch.setattr(service_module, "settings", replace(settings, ai_api_key=""))
    context_id = patched.analyze(None, "task-1", 3000).context_id

    response = patched.ask(context_id, "量子物理？", [])

    assert [ref.text for ref in response.references] == ["开场字幕", "要点字幕"]


def test_select_references_limits_results(patched):
    transcript = [
        service_module.TranscriptLine(
            seconds=index,
            timestamp=f"00:{index:02d}",
            text=f"共同词 {index}",
            start=float(index),
            end=float(index + 1),
        )
        for index in range(5)
    ]
    context = SimpleNamespace(context_id="context-123456", transcript=transcript)

    references = service_module._select_references(context, "共同词", limit=3)

    assert len(references) == 3
    assert [ref.seconds for ref in references] == [0, 1, 2]


def test_ask_rejects_expired_context(patched):
    with pytest.raises(HTTPException) as exc:
        patched.ask("not-a-context", "问题？", [])
    assert exc.value.status_code == 404


def test_ask_stream_rejects_expired_context(patched):
    with pytest.raises(HTTPException) as exc:
        patched.ask_stream("not-a-context", "问题？", [])
    assert exc.value.status_code == 404


def _sse_events(chunks):
    events = []
    for chunk in chunks:
        for raw in chunk.strip().split("\n\n"):
            if raw.startswith("data: "):
                events.append(json.loads(raw[6:]))
    return events


def test_ask_stream_local_fallback(patched, monkeypatch):
    monkeypatch.setattr(service_module, "settings", replace(settings, ai_api_key=""))
    context_id = patched.analyze(None, "task-1", 3000).context_id

    events = _sse_events(patched.ask_stream(context_id, "开场讲了什么？", []))

    assert [item["type"] for item in events] == ["meta", "delta", "done"]
    assert events[0]["references"]
    assert events[2]["source"] == "local"
    assert "开场字幕" in events[2]["answer"]


def test_ask_stream_emits_ai_deltas(patched, monkeypatch):
    monkeypatch.setattr(service_module, "settings", replace(settings, ai_api_key="test-key"))
    captured = {}

    class FakeStreamResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def raise_for_status(self):
            return None

        def iter_lines(self):
            yield 'data: {"choices":[{"delta":{"content":"你好"}}]}'
            yield 'data: {"choices":[{"delta":{"content":"世界"}}]}'
            yield "data: [DONE]"

    class FakeClient:
        def __init__(self, **kwargs):
            return None

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def stream(self, method, url, **kwargs):
            captured["url"] = url
            captured["payload"] = kwargs["json"]
            return FakeStreamResponse()

    monkeypatch.setattr("httpx.Client", FakeClient)
    context_id = patched.analyze(None, "task-1", 3000).context_id

    events = _sse_events(patched.ask_stream(context_id, "新问题？", []))

    assert [item["type"] for item in events] == ["meta", "delta", "delta", "done"]
    assert "".join(item["content"] for item in events if item["type"] == "delta") == "你好世界"
    assert events[-1]["answer"] == "你好世界"
    assert events[-1]["source"] == "ai"
    assert captured["url"].endswith("/chat/completions")
    assert captured["payload"]["stream"] is True
