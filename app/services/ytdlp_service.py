"""yt-dlp 命令行封装：只调用开源项目，不修改其源码。"""
from __future__ import annotations

import httpx
import json
import logging
import math
import re
import subprocess
import sys
import uuid
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterator
from urllib.parse import parse_qs, urljoin, urlparse

from fastapi import HTTPException

from ..config import settings
from ..models import FormatOption, ProbeResult
from ..security import validate_media_url
from . import douyin_service

ProgressCallback = Callable[[float], None]
CancelCheck = Callable[[], bool]
logger = logging.getLogger("whalesave.ytdlp")
_COOKIE_ERROR = "该视频暂不可用，请粘贴你的 Cookie 后重试"
_COOKIE_MAX_LENGTH = 262144
_NETSCAPE_HEADERS = ("# Netscape HTTP Cookie File", "# HTTP Cookie File")

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_PROGRESS_RE = re.compile(r"\[download\]\s+(\d{1,3}(?:\.\d+)?)%")
_MAX_FORMATS = 40
_CONCURRENT_FRAGMENTS = 4
_DOUYIN_VIDEO_RE = re.compile(r"^https?://(?:www\.)?douyin\.com/video/(\d+)(?:[/?#]|$)")
_DOUYIN_SHARE_RE = re.compile(r"^https?://(?:www\.)?iesdouyin\.com/share/video/(\d+)(?:[/?#]|$)")
_DOUYIN_SHORT_HOSTS = {"v.douyin.com", "vt.douyin.com"}
_DOUYIN_REDIRECT_HOSTS = {
    "v.douyin.com", "vt.douyin.com", "www.iesdouyin.com", "iesdouyin.com", "www.douyin.com", "douyin.com",
}
_MAX_SHORT_LINK_REDIRECTS = 5
_SHORT_LINK_TIMEOUT_SECONDS = 10


class DownloadError(Exception):
    """下载过程中可展示给用户的错误。"""


class DownloadCanceled(DownloadError):
    """任务被用户取消。"""


@dataclass(frozen=True)
class DownloadOutcome:
    file_path: Path | None
    message: str = ""


def _cookie_line(name: str, value: str, domain: str = ".douyin.com", path: str = "/") -> str:
    clean = lambda item: str(item).replace("\t", " ").replace("\n", " ").replace("\r", " ")
    return "\t".join([clean(domain), "TRUE", clean(path), "FALSE", "0", clean(name), clean(value)])


def validate_cookie_content(content: str | None) -> str | None:
    """把用户粘贴的 Cookie 文本标准化为 Netscape 格式。"""
    if content is None:
        return None
    text = content.strip()
    if not text:
        return None
    if len(text) > _COOKIE_MAX_LENGTH:
        logger.warning("用户 Cookie 内容超过长度限制")
        raise HTTPException(status_code=400, detail="Cookie 内容太长，请重新复制")
    if text.startswith(_NETSCAPE_HEADERS):
        return text if "\t" in text else None

    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        parsed = None
    if isinstance(parsed, list):
        lines = []
        for item in parsed:
            if not isinstance(item, dict):
                continue
            name = item.get("name")
            value = item.get("value")
            if not name or value is None:
                continue
            lines.append(
                _cookie_line(
                    str(name),
                    str(value),
                    str(item.get("domain") or ".douyin.com"),
                    str(item.get("path") or "/"),
                )
            )
        if lines:
            return "\n".join((_NETSCAPE_HEADERS[0], *lines))
        logger.info("用户 Cookie JSON 中没有可用条目")
        raise HTTPException(status_code=400, detail="Cookie 内容格式不正确，请重新复制")

    if "=" in text and ";" not in text[:1]:
        lines = []
        for chunk in text.split(";"):
            name, sep, value = chunk.strip().partition("=")
            if sep and name:
                lines.append(_cookie_line(name, value))
        if lines:
            return "\n".join((_NETSCAPE_HEADERS[0], *lines))
    logger.info("用户 Cookie 内容无法识别格式")
    raise HTTPException(status_code=400, detail="Cookie 内容格式不正确，请重新复制")


@contextmanager
def temporary_cookie_file(content: str | None) -> Iterator[Path | None]:
    if not content:
        yield None
        return
    settings.tmp_dir.mkdir(parents=True, exist_ok=True)
    path = settings.tmp_dir / f"cookie-{uuid.uuid4().hex}.txt"
    try:
        path.write_text(content, encoding="utf-8")
        yield path
    finally:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            logger.warning("临时 Cookie 文件清理失败")


def cookie_args(cookie_path: Path | None = None, *, allow_global: bool = True) -> list[str]:
    if cookie_path is not None:
        return ["--cookies", str(cookie_path)]
    if not allow_global:
        return []
    configured = settings.yt_dlp_cookies_file
    if not configured:
        return []
    path = Path(configured)
    if not path.is_absolute():
        path = settings.base_dir / path
    if not path.is_file():
        logger.info("全局 Cookie 文件不存在：%s", path)
        raise HTTPException(status_code=400, detail=_COOKIE_ERROR)
    return ["--cookies", str(path)]


def _base_command(cookie_path: Path | None = None, *, allow_global: bool = True) -> list[str]:
    command = [sys.executable, "-m", "yt_dlp", "--no-warnings", "--no-update", "--socket-timeout", "20"]
    if settings.ffmpeg_location:
        command.extend(["--ffmpeg-location", settings.ffmpeg_location])
    command.extend(cookie_args(cookie_path, allow_global=allow_global))
    return command


def _douyin_video_id(url: str) -> str | None:
    match = _DOUYIN_VIDEO_RE.match(url.strip())
    return match.group(1) if match else None


def _douyin_share_id(url: str) -> str | None:
    match = _DOUYIN_SHARE_RE.match(url.strip())
    return match.group(1) if match else None


def _douyin_modal_id(url: str) -> str | None:
    host = (urlparse(url).hostname or "").lower().rstrip(".")
    if host not in {"douyin.com", "www.douyin.com"}:
        return None
    modal_id = parse_qs(urlparse(url).query).get("modal_id", [None])[0]
    return modal_id if modal_id and modal_id.isdigit() else None


def _build_douyin_video_url(video_id: str) -> str:
    normalized = f"https://www.douyin.com/video/{video_id}"
    _ = validate_media_url(normalized)
    return normalized


def _expand_douyin_short_link(url: str) -> str:
    current = url
    try:
        with httpx.Client(follow_redirects=False, timeout=_SHORT_LINK_TIMEOUT_SECONDS) as client:
            for _ in range(_MAX_SHORT_LINK_REDIRECTS + 1):
                host = (urlparse(current).hostname or "").lower().rstrip(".")
                if host not in _DOUYIN_REDIRECT_HOSTS:
                    raise HTTPException(status_code=400, detail="抖音短链跳转到非抖音地址，已阻止")
                response = client.get(current)
                if response.status_code >= 400:
                    raise HTTPException(status_code=400, detail="抖音短链无法访问，请改用标准链接")
                location: str | None = response.headers.get("location")
                if not location:
                    return current
                current = urljoin(current, location)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=400, detail="抖音短链展开失败，请稍后重试或改用标准链接") from exc
    raise HTTPException(status_code=400, detail="抖音短链重定向次数过多，请改用标准链接")


def normalize_media_url(url: str) -> str:
    cleaned = url.strip()
    video_id = _douyin_video_id(cleaned)
    if video_id:
        return cleaned
    share_id = _douyin_share_id(cleaned)
    if share_id:
        return _build_douyin_video_url(share_id)
    modal_id = _douyin_modal_id(cleaned)
    if modal_id:
        return _build_douyin_video_url(modal_id)
    host = (urlparse(cleaned).hostname or "").lower().rstrip(".")
    if host not in _DOUYIN_SHORT_HOSTS:
        return cleaned
    final_url = _expand_douyin_short_link(cleaned)
    video_id = _douyin_video_id(final_url)
    if video_id:
        return _build_douyin_video_url(video_id)
    share_id = _douyin_share_id(final_url)
    if share_id:
        return _build_douyin_video_url(share_id)
    modal_id = _douyin_modal_id(final_url)
    if modal_id:
        return _build_douyin_video_url(modal_id)
    raise HTTPException(status_code=400, detail="抖音短链无法解析为视频链接，请改用标准链接")


def _clean_line(raw: str) -> str:
    return _ANSI_RE.sub("", raw).rstrip()


def _friendly_error(stderr: str, url: str) -> str:
    text = stderr.replace(url, "[链接]")
    lowered = text.lower()
    hints = (
        ("private video", "视频为私密内容，无法访问"),
        ("video unavailable", "视频不可用或已被删除"),
        ("sign in to confirm", "平台要求登录验证，请使用可公开访问的链接"),
        ("unsupported url", "不支持该链接或平台"),
        ("http error 403", "目标站点拒绝访问"),
        ("http error 404", "资源不存在"),
        ("ffmpeg", "缺少 ffmpeg，无法合并音视频，请检查 FFMPEG_LOCATION 配置"),
        ("fresh cookies", _COOKIE_ERROR),
        ("timed out", "连接目标站点超时，请稍后重试"),
    )
    for needle, hint in hints:
        if needle in lowered:
            return hint
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return (lines[-1] if lines else "下载失败，请检查链接是否可访问")[:200]


def _run_json(
    args: list[str],
    timeout: int,
    url: str,
    *,
    cookie_path: Path | None = None,
    allow_global_cookie: bool = True,
) -> list[dict]:
    command = _base_command(cookie_path, allow_global=allow_global_cookie) + args + [url]
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise HTTPException(status_code=504, detail="解析超时，请稍后重试") from exc
    if completed.returncode != 0:
        raise HTTPException(status_code=400, detail=_friendly_error(completed.stderr, url))
    results: list[dict] = []
    for line in completed.stdout.splitlines():
        try:
            results.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    if not results:
        raise HTTPException(status_code=400, detail="未能解析视频信息")
    return results


def _as_int(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and math.isfinite(value):
        return int(round(value))
    return None


def _to_format(option: dict) -> FormatOption | None:
    if option.get("vcodec") == "none" and option.get("acodec") == "none":
        return None
    raw_width = option.get("width")
    raw_height = option.get("height")
    height = _as_int(raw_height)
    resolution = f"{raw_width}x{raw_height}" if raw_width and raw_height else None
    return FormatOption(
        format_id=str(option.get("format_id") or ""),
        ext=str(option.get("ext") or ""),
        resolution=resolution,
        height=height,
        vcodec=option.get("vcodec"),
        acodec=option.get("acodec"),
        filesize=_as_int(option.get("filesize")),
        filesize_approx=_as_int(option.get("filesize_approx")),
        protocol=option.get("protocol"),
        note=option.get("format_note"),
    )


def probe(url: str, cookie_content: str | None = None) -> ProbeResult:
    target_url = normalize_media_url(url)
    direct = douyin_service.probe(target_url)
    if direct is not None:
        return direct
    normalized_cookie = validate_cookie_content(cookie_content)
    with temporary_cookie_file(normalized_cookie) as cookie_path:
        info = _run_json(
            ["--dump-single-json", "--no-playlist", "--skip-download"],
            settings.probe_timeout_seconds,
            target_url,
            cookie_path=cookie_path,
        )[0]
    formats = [item for item in (_to_format(fmt) for fmt in info.get("formats") or []) if item is not None]
    formats.sort(key=lambda item: (item.height or 0, item.filesize or item.filesize_approx or 0), reverse=True)
    if not formats and info.get("format_id"):
        formats.append(FormatOption(format_id=str(info["format_id"]), ext=str(info.get("ext") or "")))
    return ProbeResult(
        id=str(info.get("id") or ""),
        title=str(info.get("title") or "未命名视频")[:200],
        thumbnail=info.get("thumbnail"),
        duration=_as_int(info.get("duration")),
        uploader=info.get("uploader"),
        description=str(info.get("description") or "")[:1000],
        formats=formats[:_MAX_FORMATS],
        subtitles=sorted((info.get("subtitles") or {}).keys())[:20],
        automatic_captions=sorted((info.get("automatic_captions") or {}).keys())[:20],
    )


def flatten(url: str, limit: int, cookie_content: str | None = None) -> list[dict[str, str]]:
    """展开播放列表；失败时回退为单条链接。"""
    target_url = normalize_media_url(url)
    direct = douyin_service.probe(target_url)
    if direct is not None:
        return [{"url": target_url, "title": direct.title}]
    normalized_cookie = validate_cookie_content(cookie_content)
    with temporary_cookie_file(normalized_cookie) as cookie_path:
        try:
            infos = _run_json(
                ["--flat-playlist", "--dump-json", "--playlist-items", f"1-{limit}"],
                settings.probe_timeout_seconds,
                target_url,
                cookie_path=cookie_path,
            )
        except HTTPException:
            return [{"url": target_url, "title": ""}]
    entries: list[dict[str, str]] = []
    for info in infos:
        target = info.get("url") or info.get("webpage_url")
        if not target:
            continue
        target = str(target)
        if not target.startswith(("http://", "https://")):
            target = urljoin(target_url, target)
        entries.append({"url": target, "title": str(info.get("title") or "")[:200]})
    return entries or [{"url": target_url, "title": ""}]


def _run_download(
    command: list[str],
    target_dir: Path,
    display_url: str,
    on_progress: ProgressCallback | None,
    should_cancel: CancelCheck | None,
) -> DownloadOutcome:
    printed_paths: list[str] = []
    tail: deque[str] = deque(maxlen=30)
    process = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )
    if process.stdout is None:
        raise DownloadError("无法读取下载进度")

    for raw_line in process.stdout:
        line = _clean_line(raw_line)
        tail.append(line)
        if on_progress:
            match = _PROGRESS_RE.search(line)
            if match:
                on_progress(min(100.0, float(match.group(1))))
        candidate = line.strip()
        if "Destination: " in candidate:
            candidate = candidate.split("Destination: ", 1)[1].strip()
        if candidate and Path(candidate).is_absolute() and Path(candidate).exists():
            if candidate not in printed_paths:
                printed_paths.append(candidate)
        if should_cancel and should_cancel():
            process.terminate()
            break

    try:
        process.wait(timeout=settings.download_timeout_seconds)
    except subprocess.TimeoutExpired as exc:
        process.kill()
        raise DownloadError("下载超时，请稍后重试") from exc

    if should_cancel and should_cancel():
        raise DownloadCanceled("任务已取消")
    if process.returncode != 0:
        raise DownloadError(_friendly_error("\n".join(tail), display_url))

    candidates = [Path(item) for item in printed_paths if Path(item).is_file()]
    if not candidates:
        candidates = [item for item in target_dir.rglob("*") if item.is_file()]
    file_path = max(candidates, key=lambda item: item.stat().st_size, default=None)
    if file_path and file_path.stat().st_size > settings.max_file_size_mb * 1024 * 1024:
        file_path.unlink(missing_ok=True)
        raise DownloadError(f"文件超过 {settings.max_file_size_mb}MB 限制")
    return DownloadOutcome(file_path=file_path, message="下载完成")


def download_one(
    url: str,
    target_dir: Path,
    *,
    format_id: str | None = None,
    with_subtitles: bool = False,
    auto_subtitles: bool = False,
    subtitle_langs: list[str] | None = None,
    on_progress: ProgressCallback | None = None,
    should_cancel: CancelCheck | None = None,
    cookie_content: str | None = None,
) -> DownloadOutcome:
    target_dir.mkdir(parents=True, exist_ok=True)
    target_url = normalize_media_url(url)
    normalized_cookie = validate_cookie_content(cookie_content)
    download_format = format_id or "bv*+ba/b"
    use_global_cookie = True

    if format_id and format_id.startswith(douyin_service.DIRECT_PREFIX):
        direct_url = douyin_service.resolve_direct_url(format_id)
        if direct_url:
            target_url = direct_url
            download_format = "best"
            use_global_cookie = False
        else:
            download_format = "bv*+ba/b"

    output_template = str(target_dir / "%(autonumber)s_%(title)s.%(ext)s")
    with temporary_cookie_file(normalized_cookie) as cookie_path:
        command = _base_command(cookie_path, allow_global=use_global_cookie) + [
            "--no-playlist",
            "--newline",
            "--max-filesize",
            f"{settings.max_file_size_mb}M",
            "-N",
            str(_CONCURRENT_FRAGMENTS),
            "--print",
            "after_move:filepath",
            "-o",
            output_template,
            "-f",
            download_format,
        ]
        if with_subtitles:
            command.append("--write-subs")
        if auto_subtitles:
            command.append("--write-auto-subs")
        if subtitle_langs:
            command.extend(["--sub-langs", ",".join(lang for lang in subtitle_langs if lang)])
        command.append(target_url)
        return _run_download(command, target_dir, target_url, on_progress, should_cancel)
