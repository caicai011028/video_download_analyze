"""本地字幕目录扫描与链接匹配测试。"""
from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

from app.config import settings
from app.features.structured_summary import local_catalog
from app.services import file_service


def _isolate(monkeypatch, tmp_path: Path) -> Path:
    download_dir = tmp_path / "downloads"
    download_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(local_catalog, "settings", replace(settings, download_dir=download_dir))
    monkeypatch.setattr(file_service, "settings", replace(settings, download_dir=download_dir))
    return download_dir


def test_extract_video_ids():
    assert local_catalog.extract_video_ids(
        "https://www.bilibili.com/video/BV19P4i68Eqg?spm_id_from=1"
    ) == {"BV19P4I68EQG"}
    assert local_catalog.extract_video_ids("https://b23.tv/av12345") == {"AV12345"}
    assert local_catalog.extract_video_ids("https://example.com/plain") == set()


def test_scan_local_subtitle_tasks_filters_auto_and_danmaku(monkeypatch, tmp_path: Path):
    download_dir = _isolate(monkeypatch, tmp_path)
    folder = download_dir / "task-1"
    folder.mkdir()
    (folder / "video.zh-Hans.vtt").write_text("WEBVTT\n", encoding="utf-8")
    (folder / "video.en.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nHi\n", encoding="utf-8")
    (folder / "video.auto-zh.vtt").write_text("WEBVTT\n", encoding="utf-8")
    (folder / "video.danmaku.xml").write_text("<i><chatserver/></i>", encoding="utf-8")

    tasks = local_catalog.scan_local_subtitle_tasks()

    assert len(tasks) == 1
    task = tasks[0]
    assert task.task_id == "task-1"
    assert sorted(path.name for path in task.subtitle_files) == ["video.en.srt", "video.zh-Hans.vtt"]
    assert task.languages == ["en", "zh-Hans"]
    assert task.has_chinese is True


def test_scan_skips_tasks_without_subtitles(monkeypatch, tmp_path: Path):
    download_dir = _isolate(monkeypatch, tmp_path)
    (download_dir / "task-2").mkdir()
    (download_dir / "task-2" / "video.mp4").write_bytes(b"data")
    assert local_catalog.scan_local_subtitle_tasks() == []


def test_write_read_metadata_and_match_url(monkeypatch, tmp_path: Path):
    download_dir = _isolate(monkeypatch, tmp_path)
    folder = download_dir / "task-3"
    folder.mkdir()
    (folder / "video.zh.vtt").write_text("WEBVTT\n", encoding="utf-8")
    url = "https://www.bilibili.com/video/BV19P4i68Eqg"

    target = local_catalog.write_metadata("task-3", [url], title="测试视频")
    payload = json.loads(target.read_text(encoding="utf-8"))

    assert payload["task_id"] == "task-3"
    assert payload["bvid"] == "BV19P4I68EQG"
    assert payload["urls"] == [url]
    assert payload["title"] == "测试视频"
    assert local_catalog.read_metadata("task-3") == payload

    matched = local_catalog.find_task_for_url(url)
    assert matched is not None
    assert matched.task_id == "task-3"
    assert matched.title == "测试视频"
    assert matched.video_url == url
    assert local_catalog.find_task_for_url("https://example.com/none") is None


def test_metadata_write_overwrites_atomically(monkeypatch, tmp_path: Path):
    download_dir = _isolate(monkeypatch, tmp_path)
    local_catalog.write_metadata("task-4", ["https://www.bilibili.com/video/av111"], title="旧标题")
    local_catalog.write_metadata("task-4", ["https://www.bilibili.com/video/av222"], title="新标题")
    payload = local_catalog.read_metadata("task-4")
    assert payload is not None
    assert payload["title"] == "新标题"
    assert payload["aid"] == "222"
    assert not (download_dir / "task-4" / "metadata.json.tmp").exists()
