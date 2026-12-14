"""视频学习工作台 API 路由测试。"""
from __future__ import annotations

import importlib
import time
from types import SimpleNamespace

from app.features.structured_summary.models import VideoSummaryResult

router_module = importlib.import_module("app.features.structured_summary.learning_router")

URL = "https://www.bilibili.com/video/BV19P4i68Eqg"


def _result() -> VideoSummaryResult:
    return VideoSummaryResult(source="local", summary="视频概述")


def _analysis():
    return SimpleNamespace(
        mode="sync",
        status="done",
        progress=100,
        message="分析完成",
        context_id="context-123456",
        source_task_id="task-1",
        video_url=URL,
        result=_result(),
        transcript=[SimpleNamespace(seconds=0, timestamp="00:00", text="开场", start=0, end=5)],
    )


def test_learning_routes_require_auth(client):
    assert client.get("/api/learning/subtitle-tasks").status_code == 401
    assert client.post("/api/learning/analyze", json={}).status_code == 401
    assert client.post("/api/learning/ask", json={"context_id": "x" * 16, "question": "hi"}).status_code == 401


def test_list_subtitle_tasks(authed_client, monkeypatch):
    task = SimpleNamespace(
        task_id="task-1",
        title="测试视频",
        subtitle_files=[SimpleNamespace(name="video.zh.vtt")],
        languages=["zh"],
        updated_at=123.0,
        has_chinese=True,
        video_url=URL,
    )
    monkeypatch.setattr(router_module, "scan_local_subtitle_tasks", lambda: [task])

    response = authed_client.get("/api/learning/subtitle-tasks")

    assert response.status_code == 200
    data = response.json()
    assert len(data) == 1
    assert data[0]["task_id"] == "task-1"
    assert data[0]["subtitle_files"] == ["video.zh.vtt"]
    assert data[0]["has_chinese"] is True


def test_analyze_endpoint(authed_client, monkeypatch):
    seen = {}

    def fake_analyze(url, download_task_id, max_length, cookie_content=None):
        seen.update(url=url, task=download_task_id, max_length=max_length, cookie=cookie_content)
        return _analysis()

    monkeypatch.setattr(router_module, "analyze", fake_analyze)

    response = authed_client.post(
        "/api/learning/analyze",
        json={
            "download_task_id": "task-1",
            "max_length": 1500,
            "cookie_content": "SESSDATA=abc; bili_jct=def",
        },
    )

    assert response.status_code == 200
    data = response.json()
    assert data["context_id"] == "context-123456"
    assert data["transcript"][0]["timestamp"] == "00:00"
    assert data["result"]["summary"] == "视频概述"
    assert seen == {
        "url": None,
        "task": "task-1",
        "max_length": 1500,
        "cookie": "SESSDATA=abc; bili_jct=def",
    }


def test_analyze_uses_independent_learning_quota(authed_client, monkeypatch):
    monkeypatch.setattr(router_module, "analyze", lambda *args, **kwargs: _analysis())
    payload = {"download_task_id": "task-1"}
    codes = [
        authed_client.post("/api/learning/analyze", json=payload).status_code
        for _ in range(4)
    ]
    assert codes == [200, 200, 200, 429]


def test_learning_works_after_summary_quota_exhausted(client, monkeypatch):
    from app.features.membership import service as membership_service

    assert client.post("/api/auth/login", json={"password": "test-password"}).status_code == 200
    email = f"learning-quota-{time.time_ns()}@example.com"
    response = client.post(
        "/api/membership/register", json={"email": email, "password": "password123"}
    )
    user_id = response.json()["user"]["id"]

    # 模拟视频解析/总结把 3 次额度用尽
    for _ in range(3):
        membership_service.consume_summary_quota(f"user:{user_id}", 3)

    monkeypatch.setattr(router_module, "analyze", lambda *args, **kwargs: _analysis())
    response = client.post("/api/learning/analyze", json={"download_task_id": "task-1"})
    assert response.status_code == 200


def test_analyze_rejects_empty_payload(authed_client):
    response = authed_client.post("/api/learning/analyze", json={})
    assert response.status_code == 400
    assert "detail" in response.json()


def test_ask_endpoint(authed_client, monkeypatch):
    seen = {}

    def fake_ask(context_id, question, history):
        seen.update(context_id=context_id, question=question, history=history)
        return SimpleNamespace(
            context_id=context_id,
            answer="AI 回答",
            source="ai",
            notice=None,
            references=[
                SimpleNamespace(seconds=10, timestamp="00:10", text="引用字幕", start=10, end=15)
            ],
        )

    monkeypatch.setattr(router_module, "ask", fake_ask)

    response = authed_client.post(
        "/api/learning/ask",
        json={
            "context_id": "context-123456",
            "question": "这个视频讲了什么？",
            "history": [{"role": "user", "content": "你好"}],
        },
    )

    assert response.status_code == 200
    assert response.json()["answer"] == "AI 回答"
    assert response.json()["references"][0]["timestamp"] == "00:10"
    assert seen["question"] == "这个视频讲了什么？"
    assert seen["history"][0].role == "user"


def test_ask_stream_endpoint(authed_client, monkeypatch):
    seen = {}

    def fake_ask_stream(context_id, question, history):
        seen.update(context_id=context_id, question=question, history=history)
        yield 'data: {"type":"meta","references":[]}\n\n'
        yield 'data: {"type":"delta","content":"流式"}\n\n'
        yield 'data: {"type":"done","answer":"流式","source":"ai"}\n\n'

    monkeypatch.setattr(router_module, "ask_stream", fake_ask_stream)

    response = authed_client.post(
        "/api/learning/ask/stream",
        json={"context_id": "context-123456", "question": "流式为？"},
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert 'data: {"type":"delta","content":"流式"}' in response.text
    assert seen["question"] == "流式为？"


def test_ask_stream_rejects_expired_context(authed_client):
    response = authed_client.post(
        "/api/learning/ask/stream",
        json={"context_id": "expired-context-123", "question": "问题？"},
    )

    assert response.status_code == 404
    assert "分析上下文已过期" in response.json()["detail"]


def test_ask_endpoint_without_references_is_compatible(authed_client, monkeypatch):
    def fake_ask(context_id, question, history):
        return SimpleNamespace(context_id=context_id, answer="旧格式回答", source="ai", notice=None)

    monkeypatch.setattr(router_module, "ask", fake_ask)

    response = authed_client.post(
        "/api/learning/ask",
        json={"context_id": "context-123456", "question": "问题？"},
    )

    assert response.status_code == 200
    assert response.json()["references"] == []


def test_ask_rejects_short_context_id(authed_client):
    response = authed_client.post(
        "/api/learning/ask",
        json={"context_id": "short", "question": "问题？"},
    )
    assert response.status_code == 400


def test_learning_routes_in_openapi(client):
    paths = client.get("/openapi.json").json()["paths"]
    assert "/api/learning/subtitle-tasks" in paths
    assert "/api/learning/analyze" in paths
    assert "/api/learning/ask" in paths
