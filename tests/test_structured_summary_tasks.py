"""独立总结任务注册表测试。"""
from __future__ import annotations

import time

from app.features.structured_summary import service as service_module
from app.features.structured_summary import task_store as store_module
from app.features.structured_summary.models import VideoSummaryResult
from app.features.structured_summary.task_store import SummaryTaskStore

URL = "https://www.bilibili.com/video/BV19P4i68Eqg"


def _wait(store: SummaryTaskStore, task_id: str, status: str = "done"):
    deadline = time.time() + 5
    while time.time() < deadline:
        view = store.get(task_id)
        if view and view.status == status:
            return view
        time.sleep(0.02)
    return store.get(task_id)


def test_summary_task_saves_result(monkeypatch):
    monkeypatch.setattr(store_module, "validate_bilibili_url", lambda url: url)
    result = VideoSummaryResult(source="ai", summary="总结", subtitle_source="bilibili_direct")
    progress: list[str] = []

    def fake_summary(url, download_task_id, max_length, on_progress=None):
        if on_progress:
            on_progress(85, "完成")
            progress.append("reported")
        return result, url

    monkeypatch.setattr(service_module, "summarize_structured", fake_summary)
    store = SummaryTaskStore()
    task_id = store.create(URL)
    view = _wait(store, task_id)
    assert view is not None
    assert view.status == "done"
    assert view.progress == 100
    assert view.result is not None
    assert view.result.summary == "总结"
    assert progress == ["reported"]


def test_summary_task_can_be_canceled(monkeypatch):
    monkeypatch.setattr(store_module, "validate_bilibili_url", lambda url: url)

    def slow_summary(url, download_task_id, max_length, on_progress=None):
        time.sleep(0.3)
        if on_progress:
            on_progress(60, "稍后完成")
        return VideoSummaryResult(source="local", summary="不会保存"), url

    monkeypatch.setattr(service_module, "summarize_structured", slow_summary)
    store = SummaryTaskStore()
    task_id = store.create(URL)
    time.sleep(0.05)
    canceled = store.cancel(task_id)
    assert canceled is not None
    final = _wait(store, task_id, "canceled")
    assert final is not None
    assert final.status == "canceled"
    assert final.result is None


def test_cleanup_expired_tasks(monkeypatch):
    monkeypatch.setattr(store_module, "validate_bilibili_url", lambda url: url)
    monkeypatch.setattr(
        service_module,
        "summarize_structured",
        lambda url, download_task_id, max_length, on_progress=None: (
            VideoSummaryResult(source="local", summary="完成"),
            url,
        ),
    )
    store = SummaryTaskStore()
    task_id = store.create(URL)
    _wait(store, task_id)
    assert store.cleanup_expired(ttl_hours=0) >= 1
    assert store.get(task_id) is None
