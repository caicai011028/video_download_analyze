"""yt-dlp 封装的元数据清洗与进度解析测试。"""
from __future__ import annotations

import io
import json
import logging
import subprocess
import types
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


def test_to_format_estimates_filesize_from_duration():
    option = service._to_format({"format_id": "1", "tbr": 500}, 100)

    assert option is not None
    assert option.filesize_approx == 6250000


def test_probe_estimates_duration_and_filesize_from_hls(monkeypatch):
    info = {
        "id": "hls1",
        "title": "HLS 视频",
        "formats": [
            {
                "format_id": "hd-0",
                "url": "https://cdn.example.com/video.m3u8",
                "protocol": "m3u8_native",
                "tbr": 400,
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

    class FakeClient:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def get(self, _url, **_kwargs):
            return types.SimpleNamespace(
                status_code=200,
                text="#EXTINF:10.0\nseg1.ts\n#EXTINF:20.0\nseg2.ts\n",
            )

        def head(self, _url):
            return types.SimpleNamespace(status_code=404, headers={})

    monkeypatch.setattr(service.httpx, "Client", lambda **_kwargs: FakeClient())

    result = service.probe("https://example.com/v/hls1")
    assert result.duration == 30
    assert result.formats[0].filesize_approx == 1500000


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


def test_flatten_keeps_original_url_for_single_entry(monkeypatch):
    monkeypatch.setattr(service.douyin_service, "probe", lambda url: None)
    monkeypatch.setattr(
        service,
        "_run_json",
        lambda *_args, **_kwargs: [{"url": "https://cdn.example.com/direct.m3u8", "title": "视频标题"}],
    )

    assert service.flatten("https://v.qq.com/x/cover/abc/k3371mz0mt3.html", 10) == [
        {"url": "https://v.qq.com/x/cover/abc/k3371mz0mt3.html", "title": "视频标题"}
    ]


def test_tencent_thumbnail_fallback(monkeypatch):
    class FakeClient:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def head(self, _url):
            return types.SimpleNamespace(status_code=200, headers={"content-type": "image/jpeg"})

    monkeypatch.setattr(service.httpx, "Client", lambda **_kwargs: FakeClient())

    assert service._tencent_thumbnail("https://v.qq.com/x/cover/abc/k3371mz0mt3.html") == (
        "https://puui.qpic.cn/vpic_cover/k3371mz0mt3/k3371mz0mt3_hz.jpg/0"
    )
    assert service._tencent_thumbnail("https://example.com/v/1") is None


def test_probe_adds_tencent_thumbnail_when_missing(monkeypatch):
    info = {"id": "k3371mz0mt3", "title": "腾讯视频", "formats": []}
    monkeypatch.setattr(
        service.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(
            args[0], 0, stdout=json.dumps(info) + "\n", stderr=""
        ),
    )

    class FakeClient:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def head(self, _url):
            return types.SimpleNamespace(status_code=200, headers={"content-type": "image/jpeg"})

    monkeypatch.setattr(service.httpx, "Client", lambda **_kwargs: FakeClient())

    result = service.probe("https://v.qq.com/x/cover/abc/k3371mz0mt3.html")
    assert result.thumbnail == "https://puui.qpic.cn/vpic_cover/k3371mz0mt3/k3371mz0mt3_hz.jpg/0"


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


def test_friendly_error_hints_http_412():
    message = service._friendly_error(
        "ERROR: Unable to download webpage: HTTP Error 412: Precondition Failed",
        "https://example.com/watch?v=v1",
    )
    assert "412" in message
    assert "登录态" in message


def test_log_ytdlp_failure_redacts_cookie_and_url(caplog):
    url = "https://example.com/watch?v=secret-token"
    with caplog.at_level(logging.WARNING, logger="whalesave.ytdlp"):
        service._log_ytdlp_failure(
            f"Cookie: SESSDATA=super-secret\nERROR: HTTP Error 412\nURL: {url}",
            url,
        )
    assert "secret-token" not in caplog.text
    assert "super-secret" not in caplog.text
    assert "[已隐藏]" in caplog.text
    assert "412" in caplog.text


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


def test_run_download_switches_on_slow_line(monkeypatch, tmp_path: Path):
    class FakeProcess:
        returncode = 0

        def __init__(self) -> None:
            self.stdout = io.StringIO("[download]  1.0% of 10MiB at 1.00KiB/s ETA 01:00:00\n" * 25)

        def terminate(self) -> None:
            return None

        def wait(self, timeout: int | None = None) -> int:
            return 0

    monkeypatch.setattr(service.subprocess, "Popen", lambda *_args, **_kwargs: FakeProcess())

    with pytest.raises(service.DownloadError) as exc_info:
        service._run_download(["yt-dlp"], tmp_path, "https://example.com/v/1", None, None)

    assert "速度过慢" in str(exc_info.value)


def test_clear_partial_files(tmp_path: Path):
    (tmp_path / "video.mp4.part").write_bytes(b"")
    (tmp_path / "video.mp4.ytdl").write_bytes(b"")
    complete = tmp_path / "video.mp4"
    complete.write_bytes(b"video")

    service._clear_partial_files(tmp_path)

    assert not (tmp_path / "video.mp4.part").exists()
    assert not (tmp_path / "video.mp4.ytdl").exists()
    assert complete.exists()


def test_tencent_line_candidates_sorts_by_speed(monkeypatch):
    info = {
        "formats": [
            {"format_id": "shd-0", "url": "https://cdn.example/0/index.m3u8", "height": 536, "tbr": 100},
            {"format_id": "shd-1", "url": "https://cdn.example/1/index.m3u8", "height": 536, "tbr": 100},
        ]
    }
    monkeypatch.setattr(service, "_probe_cache", {})
    monkeypatch.setattr(service, "_run_json", lambda *_args, **_kwargs: [info])

    class FakeResponse:
        status_code = 200
        text = "#EXTINF:5.0\nseg.ts\n"

    class FakeStream:
        status_code = 200

        def __init__(self, size: int) -> None:
            self.size = size

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def iter_bytes(self, chunk_size: int = 8192):
            yield b"x" * self.size

    class FakeClient:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def get(self, _url, **_kwargs):
            return FakeResponse()

        def stream(self, _method, url, **_kwargs):
            return FakeStream(8192 if "/0/" in url else 32768)

    monkeypatch.setattr(service.httpx, "Client", lambda **_kwargs: FakeClient())

    candidates = service._tencent_line_candidates(
        "https://v.qq.com/x/cover/abc/def.html", "shd-0", None, True
    )

    assert [item["format_id"] for item in candidates] == ["shd-1", "shd-0"]


def test_download_one_retries_tencent_lines(monkeypatch, tmp_path: Path):
    target_file = tmp_path / "00001_video.mp4"
    target_file.write_bytes(b"video")
    lines = [
        {"url": "https://cdn.example/fast/index.m3u8", "format_id": "shd-1", "speed": 100.0},
        {"url": "https://cdn.example/slow/index.m3u8", "format_id": "shd-0", "speed": 1.0},
    ]
    monkeypatch.setattr(service, "_tencent_line_candidates", lambda *_args, **_kwargs: lines)
    commands: list[list[str]] = []

    def fake_run_download(command: list[str], *_args):
        commands.append(command)
        if len(commands) == 1:
            raise service.DownloadError("线路太慢")
        return service.DownloadOutcome(target_file)

    monkeypatch.setattr(service, "_run_download", fake_run_download)

    outcome = service.download_one(
        "https://v.qq.com/x/cover/abc/def.html", tmp_path, format_id="shd-0"
    )

    assert outcome.file_path == target_file
    assert len(commands) == 2
    assert commands[0][commands[0].index("-N") + 1] == "2"
    assert commands[0][-1] == "https://cdn.example/fast/index.m3u8"
    assert commands[1][-1] == "https://cdn.example/slow/index.m3u8"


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


def test_validate_cookie_content_header_with_bilibili_domain():
    normalized = service.validate_cookie_content("SESSDATA=abc; bili_jct=def", ".bilibili.com")
    assert normalized is not None
    assert ".bilibili.com\tTRUE\t/\tFALSE\t0\tSESSDATA\tabc" in normalized
    assert ".bilibili.com\tTRUE\t/\tFALSE\t0\tbili_jct\tdef" in normalized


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


def test_base_command_includes_ffmpeg_location(monkeypatch, tmp_path: Path):
    ffmpeg = tmp_path / "ffmpeg.exe"
    ffmpeg.write_bytes(b"")
    monkeypatch.setattr(service, "settings", replace(settings, ffmpeg_location=str(ffmpeg)))

    command = service._base_command()

    assert "--ffmpeg-location" in command
    assert str(ffmpeg) in command


def test_download_one_requires_ffmpeg(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(service, "settings", replace(settings, ffmpeg_location=""))

    with pytest.raises(HTTPException) as exc_info:
        service.download_one("https://example.com/v/1", tmp_path)

    assert "ffmpeg" in str(exc_info.value.detail)


def test_download_one_keeps_progress_output(monkeypatch, tmp_path: Path):
    ffmpeg = tmp_path / "ffmpeg.exe"
    ffmpeg.write_bytes(b"")
    target_file = tmp_path / "00001_video.mp4"
    target_file.write_bytes(b"video")
    monkeypatch.setattr(service, "settings", replace(settings, ffmpeg_location=str(ffmpeg)))
    captured: dict[str, list[str]] = {}

    class FakeProcess:
        returncode = 0

        def __init__(self) -> None:
            self.stdout = io.StringIO(f"[download]  42.5% of 1.20MiB\n{target_file}\n")

        def wait(self, timeout: int | None = None) -> int:
            return 0

    def fake_popen(command: list[str], **_kwargs):
        captured["command"] = command
        return FakeProcess()

    monkeypatch.setattr(service.subprocess, "Popen", fake_popen)
    progress: list[float] = []
    service.download_one("https://example.com/v/1", tmp_path, on_progress=progress.append)

    command = captured["command"]
    assert "--hls-prefer-ffmpeg" not in command
    assert "--print" not in command
    assert "--ffmpeg-location" in command
    assert progress == [42.5]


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


def test_base_command_includes_proxy_when_given():
    command = service._base_command(proxy="http://1.2.3.4:8080")
    assert "--proxy" in command
    assert command[command.index("--proxy") + 1] == "http://1.2.3.4:8080"


def test_base_command_omits_proxy_when_empty():
    assert "--proxy" not in service._base_command(proxy="")


def test_is_bilibili_url():
    assert service._is_bilibili_url("https://www.bilibili.com/video/BV1xx411c7mD") is True
    assert service._is_bilibili_url("https://b23.tv/abc") is True
    assert service._is_bilibili_url("https://www.douyin.com/video/123") is False
    assert service._is_bilibili_url("https://v.qq.com/x/cover/abc.html") is False


def test_probe_injects_proxy_for_bilibili(monkeypatch):
    monkeypatch.setattr(service.douyin_service, "probe", lambda url: None)
    monkeypatch.setattr(service.proxy_pool, "is_enabled", lambda: True)
    monkeypatch.setattr(service.proxy_pool, "get_proxy", lambda: "http://1.2.3.4:8080")
    captured = {}

    def fake_run(command, **kwargs):
        captured["command"] = command
        return types.SimpleNamespace(
            returncode=0,
            stdout=json.dumps({"id": "BV1", "title": "示例", "formats": []}),
            stderr="",
        )

    monkeypatch.setattr(service.subprocess, "run", fake_run)
    service.probe("https://www.bilibili.com/video/BV1xx411c7mD")
    assert "--proxy" in captured["command"]
    assert captured["command"][captured["command"].index("--proxy") + 1] == "http://1.2.3.4:8080"


def test_probe_no_proxy_for_non_bilibili(monkeypatch):
    monkeypatch.setattr(service.douyin_service, "probe", lambda url: None)
    monkeypatch.setattr(service.proxy_pool, "is_enabled", lambda: True)
    monkeypatch.setattr(service.proxy_pool, "get_proxy", lambda: "http://1.2.3.4:8080")
    captured = {}

    def fake_run(command, **kwargs):
        captured["command"] = command
        return types.SimpleNamespace(
            returncode=0,
            stdout=json.dumps({"id": "v1", "title": "示例", "formats": []}),
            stderr="",
        )

    monkeypatch.setattr(service.subprocess, "run", fake_run)
    service.probe("https://example.com/watch?v=v1")
    assert "--proxy" not in captured["command"]
