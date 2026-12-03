"""内存任务队列与文件服务测试。"""
from __future__ import annotations

import time
import zipfile
from pathlib import Path

from app.config import Settings
from app.services import file_service, task_service as task_module
from app.services import ytdlp_service


def _wait_until_done(service: task_module.TaskService, task_id: str, timeout: float = 5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        view = service.get(task_id)
        if view and view.status in {"done", "failed", "canceled"}:
            return view
        time.sleep(0.01)
    raise AssertionError("任务未在超时时间内完成")


def test_task_queue_completes_batch(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(
        task_module.file_service,
        "settings",
        Settings(
            download_dir=tmp_path / "downloads",
            tmp_dir=tmp_path / "tmp",
            access_password="test-password",
            secret_key="test-secret-key",
        ),
    )
    monkeypatch.setattr(task_module.security, "validate_media_url", lambda url: url)
    monkeypatch.setattr(
        task_module.ytdlp_service,
        "flatten",
        lambda url, limit, **kwargs: [{"url": url, "title": "视频"}],
    )

    def fake_download(url: str, target_dir: Path, **kwargs):
        file_path = target_dir / f"{url.rsplit('/', 1)[-1]}.mp4"
        file_path.write_bytes(b"data")
        kwargs["on_progress"](100)
        return ytdlp_service.DownloadOutcome(file_path)

    monkeypatch.setattr(task_module.ytdlp_service, "download_one", fake_download)
    service = task_module.TaskService()
    task_id = service.create(
        ["https://example.com/a", "https://example.com/b"],
        cookie_content="msToken=secret-cookie",
    )
    view = _wait_until_done(service, task_id)
    assert "secret-cookie" not in view.model_dump_json()
    assert view.status == "done"
    assert view.progress == 100
    assert all(item.status == "done" for item in view.items)
    assert view.download_url == f"/api/files/{task_id}"
    assert view.zip_url == f"/api/files/{task_id}?archive=1"


def test_task_can_be_canceled(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(
        task_module.file_service,
        "settings",
        Settings(
            download_dir=tmp_path / "downloads",
            tmp_dir=tmp_path / "tmp",
            access_password="test-password",
            secret_key="test-secret-key",
        ),
    )
    monkeypatch.setattr(task_module.security, "validate_media_url", lambda url: url)
    monkeypatch.setattr(
        task_module.ytdlp_service,
        "flatten",
        lambda url, limit, **kwargs: [{"url": url, "title": ""}],
    )

    def slow_download(url: str, target_dir: Path, **kwargs):
        time.sleep(0.5)
        return ytdlp_service.DownloadOutcome(None)

    monkeypatch.setattr(task_module.ytdlp_service, "download_one", slow_download)
    service = task_module.TaskService()
    task_id = service.create(["https://example.com/a"])
    time.sleep(0.05)
    view = service.cancel(task_id)
    assert view is not None
    assert view.status == "canceled"
    assert _wait_until_done(service, task_id).status == "canceled"


def test_archive_and_safe_filename(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(
        file_service,
        "settings",
        Settings(
            download_dir=tmp_path / "downloads",
            tmp_dir=tmp_path / "tmp",
            access_password="test-password",
            secret_key="test-secret-key",
        ),
    )
    folder = file_service.task_dir("task1", create=True)
    (folder / "a.mp4").write_bytes(b"a")
    (folder / "b.mp4").write_bytes(b"b")
    archive = file_service.build_archive("task1")
    with zipfile.ZipFile(archive) as opened:
        assert sorted(opened.namelist()) == ["a.mp4", "b.mp4"]
    assert file_service.safe_filename("../unsafe:name.mp4") == "_unsafe_name.mp4"
