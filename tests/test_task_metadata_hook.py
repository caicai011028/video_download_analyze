"""下载成功后 metadata.json 写入挂接测试。"""
from __future__ import annotations

import json
import time
from pathlib import Path

from app.config import Settings
from app.services import file_service, task_service as task_module
from app.services import ytdlp_service


def _isolate(monkeypatch, tmp_path: Path):
    settings = Settings(
        download_dir=tmp_path / "downloads",
        tmp_dir=tmp_path / "tmp",
        access_password="test-password",
        secret_key="test-secret-key",
    )
    monkeypatch.setattr(file_service, "settings", settings)
    monkeypatch.setattr(task_module.security, "validate_media_url", lambda url: url)
    monkeypatch.setattr(
        task_module.ytdlp_service,
        "flatten",
        lambda url, limit, **kwargs: [{"url": url, "title": "视频标题"}],
    )
    return settings


def _wait_until_done(service, task_id, timeout=5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        view = service.get(task_id)
        if view and view.status in {"done", "failed", "canceled"}:
            return view
        time.sleep(0.01)
    raise AssertionError("任务未在超时时间内完成")


def test_success_writes_metadata_with_urls_and_title(monkeypatch, tmp_path: Path):
    settings = _isolate(monkeypatch, tmp_path)

    def fake_download(url, target_dir, **kwargs):
        path = target_dir / "video.mp4"
        path.write_bytes(b"data")
        kwargs["on_progress"](100)
        return ytdlp_service.DownloadOutcome(path)

    monkeypatch.setattr(task_module.ytdlp_service, "download_one", fake_download)
    service = task_module.TaskService()
    url = "https://www.bilibili.com/video/BV19P4i68Eqg"
    task_id = service.create([url])

    view = _wait_until_done(service, task_id)
    assert view.status == "done"

    target = settings.download_dir / task_id / "metadata.json"
    assert target.is_file()
    payload = json.loads(target.read_text(encoding="utf-8"))
    assert payload["task_id"] == task_id
    assert payload["urls"] == [url]
    assert payload["bvid"] == "BV19P4I68EQG"
    assert payload["title"] == "视频标题"


def test_failed_download_does_not_write_metadata(monkeypatch, tmp_path: Path):
    settings = _isolate(monkeypatch, tmp_path)

    def failed_download(url, target_dir, **kwargs):
        raise ytdlp_service.DownloadError("下载失败")

    monkeypatch.setattr(task_module.ytdlp_service, "download_one", failed_download)
    service = task_module.TaskService()
    task_id = service.create(["https://example.com/a"])

    assert _wait_until_done(service, task_id).status == "failed"
    assert not (settings.download_dir / task_id / "metadata.json").exists()


def test_metadata_is_excluded_from_downloadable_files(monkeypatch, tmp_path: Path):
    _isolate(monkeypatch, tmp_path)
    service = task_module.TaskService()
    task_id = "task-local"
    folder = file_service.task_dir(task_id, create=True)
    (folder / "video.mp4").write_bytes(b"data")
    (folder / "metadata.json").write_text("{}", encoding="utf-8")

    assert [path.name for path in file_service.list_files(task_id)] == ["video.mp4"]


def test_metadata_failure_does_not_break_task(monkeypatch, tmp_path: Path):
    _isolate(monkeypatch, tmp_path)

    def fake_download(url, target_dir, **kwargs):
        path = target_dir / "video.mp4"
        path.write_bytes(b"data")
        kwargs["on_progress"](100)
        return ytdlp_service.DownloadOutcome(path)

    monkeypatch.setattr(task_module.ytdlp_service, "download_one", fake_download)
    monkeypatch.setattr(task_module, "write_metadata", lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("boom")))
    service = task_module.TaskService()
    task_id = service.create(["https://example.com/a"])

    view = _wait_until_done(service, task_id)
    assert view.status == "done"
    assert all(item.status == "done" for item in view.items)
