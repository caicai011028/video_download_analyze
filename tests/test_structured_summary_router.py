"""结构化总结扩展路由测试。"""
from __future__ import annotations

from types import SimpleNamespace

import importlib

router_module = importlib.import_module("app.features.structured_summary.router")
from app.features.structured_summary.models import SummaryTaskView, VideoSummaryResult

URL = "https://www.bilibili.com/video/BV19P4i68Eqg"


def _result() -> VideoSummaryResult:
    return VideoSummaryResult(
        source="ai",
        summary="视频概述",
        subtitle_source="bilibili_direct",
    )


def test_sync_structured_summary(authed_client, monkeypatch):
    monkeypatch.setattr(router_module.summary_security, "validate_bilibili_url", lambda url: url)
    monkeypatch.setattr(router_module.ytdlp_service, "probe", lambda url: SimpleNamespace(duration=60))
    monkeypatch.setattr(
        router_module,
        "summarize_structured",
        lambda url, download_task_id, max_length: (_result(), url),
    )

    response = authed_client.post("/api/summary/structured", json={"url": URL, "mode": "sync"})
    assert response.status_code == 200
    data = response.json()
    assert data["mode"] == "sync"
    assert data["status"] == "done"
    assert data["result"]["subtitle_source"] == "bilibili_direct"


def test_auto_mode_uses_async_for_long_video(authed_client, monkeypatch):
    monkeypatch.setattr(router_module.summary_security, "validate_bilibili_url", lambda url: url)
    monkeypatch.setattr(router_module.ytdlp_service, "probe", lambda url: SimpleNamespace(duration=3600))
    calls: list[dict] = []

    def fake_create(url, download_task_id=None, duration=None, max_length=800):
        calls.append({"url": url, "duration": duration, "max_length": max_length})
        return "task-1"

    view = SummaryTaskView(id="task-1", status="queued", created_at=0, video_url=URL)
    monkeypatch.setattr(router_module.summary_task_store, "create", fake_create)
    monkeypatch.setattr(router_module.summary_task_store, "get", lambda task_id: view)

    response = authed_client.post(
        "/api/summary/structured", json={"url": URL, "mode": "auto", "max_length": 900}
    )
    assert response.status_code == 200
    assert response.json()["mode"] == "async"
    assert response.json()["task_id"] == "task-1"
    assert calls == [{"url": URL, "duration": 3600, "max_length": 900}]


def test_get_summary_task(authed_client, monkeypatch):
    view = SummaryTaskView(
        id="task-1",
        status="done",
        progress=100,
        message="总结完成",
        created_at=0,
        result=_result(),
    )
    monkeypatch.setattr(router_module.summary_task_store, "get", lambda task_id: view)
    response = authed_client.get("/api/summary/tasks/task-1")
    assert response.status_code == 200
    assert response.json()["result"]["summary"] == "视频概述"


def test_structured_summary_requires_single_source(authed_client):
    response = authed_client.post("/api/summary/structured", json={})
    assert response.status_code == 400


def test_structured_summary_rejects_non_bilibili(authed_client, monkeypatch):
    monkeypatch.setattr(
        router_module.summary_security.core_security,
        "validate_media_url",
        lambda url: url,
    )
    response = authed_client.post(
        "/api/summary/structured", json={"url": "https://example.com/video/1"}
    )
    assert response.status_code == 400
    assert "B 站" in response.json()["detail"]


def test_structured_summary_requires_auth(client):
    response = client.post("/api/summary/structured", json={"url": URL, "mode": "sync"})
    assert response.status_code == 401
