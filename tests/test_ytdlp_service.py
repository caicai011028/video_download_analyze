"""yt-dlp 封装的元数据清洗与进度解析测试。"""
from __future__ import annotations

import io
import json
import subprocess
from pathlib import Path

import pytest
from fastapi import HTTPException

from app.services import ytdlp_service as service


def test_probe_cleans_formats_and_subtitles(monkeypatch):
    info = {
        "id": "v1",
        "title": "示例视频",
        "duration": 42,
        "formats": [
            {"format_id": "1", "ext": "mp4", "width": 1920, "height": 1080, "vcodec": "avc1", "acodec": "none"},
            {"format_id": "2", "ext": "m4a", "vcodec": "none", "acodec": "aac"},
            {"format_id": "3", "ext": "mp4", "width": 640, "height": 360, "vcodec": "avc1", "acodec": "aac"},
        ],
        "subtitles": {"en": [], "zh": []},
        "automatic_captions": {"ja": []},
    }
    monkeypatch.setattr(
        service.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(
            args[0], 0, stdout=json.dumps(info) + "\n", stderr=""
        ),
    )
    result = service.probe("https://example.com/watch?v=v1")
    assert result.title == "示例视频"
    assert result.duration == 42
    assert result.formats[0].height == 1080
    assert result.subtitles == ["en", "zh"]
    assert result.automatic_captions == ["ja"]


def test_probe_accepts_float_duration_and_filesize(monkeypatch):
    info = {
        "id": "bv1",
        "title": "B 站视频",
        "duration": 2953.951,
        "formats": [
            {
                "format_id": "100026",
                "ext": "mp4",
                "width": 1920,
                "height": 1080.0,
                "vcodec": "av01",
                "acodec": "mp4a",
                "filesize": 1234.7,
                "filesize_approx": 1235.4,
            }
        ],
    }
    monkeypatch.setattr(
        service.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(
            args[0], 0, stdout=json.dumps(info) + "\n", stderr=""
        ),
    )
    result = service.probe("https://www.bilibili.com/video/BV1jg1xzhEeF/")
    assert result.duration == 2954
    assert result.formats[0].height == 1080
    assert result.formats[0].filesize == 1235


def test_probe_error_message_hides_url_and_token(monkeypatch):
    url = "https://example.com/private?token=secret"
    monkeypatch.setattr(
        service.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(
            args[0], 1, stdout="", stderr=f"ERROR: Private video {url}"
        ),
    )
    with pytest.raises(HTTPException) as exc_info:
        service.probe(url)
    assert "私密" in exc_info.value.detail
    assert "secret" not in exc_info.value.detail


def test_flatten_falls_back_to_original_url(monkeypatch):
    monkeypatch.setattr(
        service.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(args[0], 1, stdout="", stderr="ERROR"),
    )
    assert service.flatten("https://example.com/v/1", 10) == [
        {"url": "https://example.com/v/1", "title": ""}
    ]


def test_progress_regex():
    match = service._PROGRESS_RE.search("[download]  42.5% of 1.20MiB at 1MiB/s")
    assert match is not None
    assert match.group(1) == "42.5"


def test_download_one_tracks_progress_and_returns_file(monkeypatch, tmp_path: Path):
    target_file = tmp_path / "00001_video.mp4"
    target_file.write_bytes(b"video")

    class FakeProcess:
        returncode = 0

        def __init__(self) -> None:
            self.stdout = io.StringIO(f"[download] 10.0%\n[download] 100%\n{target_file}\n")

        def wait(self, timeout: int | None = None) -> int:
            return 0

    monkeypatch.setattr(service.subprocess, "Popen", lambda *args, **kwargs: FakeProcess())
    progress: list[float] = []
    outcome = service.download_one(
        "https://example.com/v/1",
        tmp_path,
        on_progress=progress.append,
    )
    assert outcome.file_path == target_file
    assert progress == [10.0, 100.0]


def test_download_one_honors_cancel(monkeypatch, tmp_path: Path):
    class FakeProcess:
        returncode = 0

        def __init__(self) -> None:
            self.stdout = io.StringIO("[download] 50%\n")
            self.terminated = False

        def terminate(self) -> None:
            self.terminated = True

        def wait(self, timeout: int | None = None) -> int:
            return 0

    process = FakeProcess()
    monkeypatch.setattr(service.subprocess, "Popen", lambda *args, **kwargs: process)
    with pytest.raises(service.DownloadCanceled):
        service.download_one("https://example.com/v/1", tmp_path, should_cancel=lambda: True)
    assert process.terminated is True
