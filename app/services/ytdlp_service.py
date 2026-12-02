"""yt-dlp 命令行封装：只调用开源项目，不修改其源码。"""
from __future__ import annotations

import json
import math
import re
import subprocess
import sys
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Callable
from urllib.parse import urljoin

from fastapi import HTTPException

from ..config import settings
from ..models import FormatOption, ProbeResult

ProgressCallback = Callable[[float], None]
CancelCheck = Callable[[], bool]

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_PROGRESS_RE = re.compile(r"\[download\]\s+(\d{1,3}(?:\.\d+)?)%")
_MAX_FORMATS = 40
_CONCURRENT_FRAGMENTS = 4


class DownloadError(Exception):
    """下载过程中可展示给用户的错误。"""


class DownloadCanceled(DownloadError):
    """任务被用户取消。"""


@dataclass(frozen=True)
class DownloadOutcome:
    file_path: Path | None
    message: str = ""


def _base_command() -> list[str]:
    command = [sys.executable, "-m", "yt_dlp", "--no-warnings", "--no-update", "--socket-timeout", "20"]
    if settings.ffmpeg_location:
        command.extend(["--ffmpeg-location", settings.ffmpeg_location])
    return command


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
        ("timed out", "连接目标站点超时，请稍后重试"),
    )
    for needle, hint in hints:
        if needle in lowered:
            return hint
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return (lines[-1] if lines else "下载失败，请检查链接是否可访问")[:200]


def _run_json(args: list[str], timeout: int, url: str) -> list[dict]:
    command = _base_command() + args + [url]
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


def probe(url: str) -> ProbeResult:
    info = _run_json(["--dump-single-json", "--no-playlist", "--skip-download"], settings.probe_timeout_seconds, url)[0]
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


def flatten(url: str, limit: int) -> list[dict[str, str]]:
    """展开播放列表；失败时回退为单条链接。"""
    try:
        infos = _run_json(
            ["--flat-playlist", "--dump-json", "--playlist-items", f"1-{limit}"],
            settings.probe_timeout_seconds,
            url,
        )
    except HTTPException:
        return [{"url": url, "title": ""}]
    entries: list[dict[str, str]] = []
    for info in infos:
        target = info.get("url") or info.get("webpage_url")
        if not target:
            continue
        target = str(target)
        if not target.startswith(("http://", "https://")):
            target = urljoin(url, target)
        entries.append({"url": target, "title": str(info.get("title") or "")[:200]})
    return entries or [{"url": url, "title": ""}]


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
) -> DownloadOutcome:
    target_dir.mkdir(parents=True, exist_ok=True)
    output_template = str(target_dir / "%(autonumber)s_%(title)s.%(ext)s")
    command = _base_command() + [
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
        format_id or "bv*+ba/b",
    ]
    if with_subtitles:
        command.append("--write-subs")
    if auto_subtitles:
        command.append("--write-auto-subs")
    if subtitle_langs:
        command.extend(["--sub-langs", ",".join(lang for lang in subtitle_langs if lang)])
    command.append(url)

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
        raise DownloadError(_friendly_error("\n".join(tail), url))

    candidates = [Path(item) for item in printed_paths if Path(item).is_file()]
    if not candidates:
        candidates = [item for item in target_dir.rglob("*") if item.is_file()]
    file_path = max(candidates, key=lambda item: item.stat().st_size, default=None)
    if file_path and file_path.stat().st_size > settings.max_file_size_mb * 1024 * 1024:
        file_path.unlink(missing_ok=True)
        raise DownloadError(f"文件超过 {settings.max_file_size_mb}MB 限制")
    return DownloadOutcome(file_path=file_path, message="下载完成")
