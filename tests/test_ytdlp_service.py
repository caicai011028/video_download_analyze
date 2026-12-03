"""yt-dlp 封装的元数据清洗与进度解析测试。"""
from __future__ import annotations

import io
import json
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi import HTTPException

from app.config import settings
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


def test_cookie_args_uses_configured_file(monkeypatch, tmp_path: Path):
    cookie_file = tmp_path / "cookies.txt"
    cookie_file.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
    monkeypatch.setattr(service, "settings", replace(settings, yt_dlp_cookies_file=str(cookie_file)))
    assert service.cookie_args() == ["--cookies", str(cookie_file)]


def test_cookie_args_missing_file_raises(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(service, "settings", replace(settings, yt_dlp_cookies_file=str(tmp_path / "missing.txt")))
    with pytest.raises(HTTPException) as exc_info:
        service.cookie_args()
    assert exc_info.value.status_code == 400
    assert str(exc_info.value.detail) == "该视频暂不可用，请粘贴你的 Cookie 后重试"
    assert "YTDLP_COOKIES_FILE" not in str(exc_info.value.detail)


def test_base_command_includes_cookie_args(monkeypatch, tmp_path: Path):
    cookie_file = tmp_path / "cookies.txt"
    cookie_file.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
    monkeypatch.setattr(service, "settings", replace(settings, yt_dlp_cookies_file=str(cookie_file)))
    command = service._base_command()
    assert "--cookies" in command
    assert str(cookie_file) in command


def test_normalize_media_url_standard_and_share(monkeypatch):
    monkeypatch.setattr(service, "validate_media_url", lambda url: url)
    standard = "https://www.douyin.com/video/6961737553342991651?from=tab"
    assert service.normalize_media_url(standard) == standard
    share = "https://www.iesdouyin.com/share/video/6961737553342991651/?region=CN"
    assert service.normalize_media_url(share) == "https://www.douyin.com/video/6961737553342991651"


def test_normalize_media_url_modal_id(monkeypatch):
    monkeypatch.setattr(service, "validate_media_url", lambda url: url)
    url = "https://www.douyin.com/jingxuan/game?modal_id=7710911852628151578"
    assert service.normalize_media_url(url) == "https://www.douyin.com/video/7710911852628151578"


def test_normalize_media_url_expands_short_link(monkeypatch):
    class FakeResponse:
        def __init__(self, status_code: int = 200, location: str | None = None):
            self.status_code = status_code
            self.headers = {"location": location} if location else {}

    class FakeClient:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def get(self, url):
            if url == "https://v.douyin.com/abc123/":
                return FakeResponse(302, "https://www.douyin.com/video/6961737553342991651?from=share")
            return FakeResponse()

    monkeypatch.setattr(service.httpx, "Client", lambda **_kwargs: FakeClient())
    monkeypatch.setattr(service, "validate_media_url", lambda url: url)
    assert service.normalize_media_url("https://v.douyin.com/abc123/") == (
        "https://www.douyin.com/video/6961737553342991651"
    )


def test_normalize_media_url_blocks_external_redirect(monkeypatch):
    class FakeResponse:
        status_code = 302
        headers = {"location": "https://evil.example.com/video/6961737553342991651"}

    class FakeClient:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def get(self, _url):
            return FakeResponse()

    monkeypatch.setattr(service.httpx, "Client", lambda **_kwargs: FakeClient())
    with pytest.raises(HTTPException) as exc_info:
        service.normalize_media_url("https://v.douyin.com/abc123/")
    assert "非抖音地址" in str(exc_info.value.detail)


def test_friendly_error_hints_cookie_config():
    message = service._friendly_error(
        "ERROR: [Douyin] Fresh cookies (not necessarily logged in) are needed",
        "https://www.douyin.com/video/1",
    )
    assert message == "该视频暂不可用，请粘贴你的 Cookie 后重试"
    assert "YTDLP_COOKIES_FILE" not in message


def test_flatten_fails_fast_on_short_link_error(monkeypatch):
    def fail(_url):
        raise HTTPException(status_code=400, detail="抖音短链无法解析为视频链接，请改用标准链接")

    monkeypatch.setattr(service, "normalize_media_url", fail)
    with pytest.raises(HTTPException) as exc_info:
        service.flatten("https://v.douyin.com/abc123/", 10)
    assert "标准链接" in str(exc_info.value.detail)


def test_validate_cookie_content_netscape():
    text = "# Netscape HTTP Cookie File\n.douyin.com\tTRUE\t/\tFALSE\t0\tmsToken\tabc"
    assert service.validate_cookie_content(text) == text


def test_validate_cookie_content_json():
    content = '[{"name":"msToken","value":"abc","domain":".douyin.com","path":"/"}]'
    normalized = service.validate_cookie_content(content)
    assert normalized is not None
    assert normalized.startswith("# Netscape HTTP Cookie File")
    assert ".douyin.com\tTRUE\t/\tFALSE\t0\tmsToken\tabc" in normalized


def test_validate_cookie_content_header():
    normalized = service.validate_cookie_content("msToken=abc; ttwid=xyz")
    assert normalized is not None
    assert "msToken\tabc" in normalized
    assert "ttwid\txyz" in normalized


def test_validate_cookie_content_invalid():
    with pytest.raises(HTTPException) as exc_info:
        service.validate_cookie_content("不是 Cookie")
    assert "格式不正确" in str(exc_info.value.detail)


def test_temporary_cookie_file_cleanup(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(service, "settings", replace(settings, tmp_dir=tmp_path))
    with service.temporary_cookie_file("# Netscape HTTP Cookie File\n") as path:
        assert path is not None
        assert path.is_file()
    assert not path.exists()


def test_base_command_prefers_explicit_cookie_path(monkeypatch, tmp_path: Path):
    cookie_file = tmp_path / "user-cookies.txt"
    cookie_file.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
    monkeypatch.setattr(service, "settings", replace(settings, yt_dlp_cookies_file=""))
    command = service._base_command(cookie_file)
    assert "--cookies" in command
    assert str(cookie_file) in command


def test_probe_falls_back_with_user_cookie(monkeypatch):
    monkeypatch.setattr(service.douyin_service, "probe", lambda url: None)
    captured = {}

    def fake_run_json(_args, _timeout, _url, *, cookie_path=None, **_kwargs):
        captured["cookie_path"] = cookie_path
        captured["existed"] = bool(cookie_path and cookie_path.is_file())
        return [{"id": "v1", "title": "示例", "formats": []}]

    monkeypatch.setattr(service, "_run_json", fake_run_json)
    result = service.probe("https://example.com/watch?v=v1", cookie_content="msToken=abc")
    assert result.title == "示例"
    assert captured["existed"] is True
