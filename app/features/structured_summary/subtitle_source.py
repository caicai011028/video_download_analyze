"""统一字幕来源：B 站直连优先，yt-dlp 非自动字幕回退。"""
from __future__ import annotations

import html
import logging
import re
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

from fastapi import HTTPException

from ...config import settings
from ...services import file_service
from ...services.ytdlp_service import cookie_args, temporary_cookie_file, validate_cookie_content
from .bilibili_subtitles import (
    BilibiliSubtitleError,
    LoginRequiredSubtitle,
    NoCreatorSubtitle,
    SubtitleSegment,
    fetch_ai_subtitles,
    fetch_anonymous_ai_subtitles,
    fetch_creator_subtitles,
)
from .config import config
from .models import SubtitleSource

logger = logging.getLogger("whalesave.structured_summary.source")

_TAG_RE = re.compile(r"<[^>]+>")
_TIMING_RE = re.compile(
    r"(\d{1,2}:\d{2}:\d{2}[.,]\d{1,3}|\d{1,2}:\d{2}[.,]\d{1,3})\s*-->"
)
_LANGUAGE_RE = re.compile(r"^[A-Za-z0-9_-]+$")


def _timestamp_seconds(raw: str) -> float:
    parts = str(raw).strip().replace(",", ".").split(":")
    try:
        if len(parts) == 3:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
        if len(parts) == 2:
            return int(parts[0]) * 60 + float(parts[1])
    except (TypeError, ValueError):
        return 0.0
    return 0.0


def parse_subtitle_timeline(path: Path) -> list[SubtitleSegment]:
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    segments: list[SubtitleSegment] = []
    for index, raw in enumerate(lines):
        match = _TIMING_RE.search(raw)
        if not match:
            continue
        start = _timestamp_seconds(match.group(1))
        parts: list[str] = []
        cursor = index + 1
        while cursor < len(lines) and not _TIMING_RE.search(lines[cursor]):
            cleaned = html.unescape(_TAG_RE.sub("", lines[cursor])).strip()
            if (
                cleaned
                and not cleaned.isdigit()
                and not cleaned.upper().startswith(("WEBVTT", "NOTE"))
                and not cleaned.lower().startswith("kind:")
            ):
                parts.append(cleaned)
            cursor += 1
        if parts:
            segments.append(SubtitleSegment(start=start, end=start, text=" ".join(parts)))

    deduped: list[SubtitleSegment] = []
    previous = ""
    for segment in segments:
        text = segment.text.strip()
        if not text or text == previous:
            continue
        if previous and text.startswith(previous):
            text = text[len(previous):].strip()
        elif previous and previous.endswith(text):
            continue
        if not text:
            continue
        deduped.append(SubtitleSegment(start=segment.start, end=segment.end, text=text))
        previous = text
    return deduped


def _file_language(path: Path) -> str:
    parts = path.stem.split(".")
    language = parts[1] if len(parts) > 1 else parts[0]
    return language if _LANGUAGE_RE.fullmatch(language) else "unknown"


def _language_rank(language: str) -> int:
    lowered = language.lower()
    if "zh" in lowered:
        return 0
    if lowered.startswith("en"):
        return 1
    return 2


def _best_segments(files: list[Path]) -> list[SubtitleSegment]:
    candidates: list[tuple[str, list[SubtitleSegment]]] = []
    for path in files:
        if path.suffix.lower() not in {".vtt", ".srt"}:
            continue
        if "auto" in path.stem.lower():
            continue
        segments = parse_subtitle_timeline(path)
        if segments:
            candidates.append((_file_language(path), segments))
    if not candidates:
        return []
    candidates.sort(key=lambda item: _language_rank(item[0]))
    return candidates[0][1]


def fetch_ytdlp_manual_subtitles(url: str, cookie_content: str | None = None) -> list[SubtitleSegment]:
    """回退链路：只下载创作者/手动字幕，不下载自动字幕。"""
    workdir = settings.tmp_dir / f"structured_subs_{uuid.uuid4().hex}"
    workdir.mkdir(parents=True, exist_ok=True)
    normalized_cookie = validate_cookie_content(cookie_content, ".bilibili.com")
    cookie_path = None
    try:
        with temporary_cookie_file(normalized_cookie) as cookie_path:
            command = [
                sys.executable, "-m", "yt_dlp", "--skip-download", "--no-warnings",
                "--write-subs", "--sub-format", "vtt",
                "--sub-langs", "zh,zh-Hans,zh-CN,zh-HK,en",
                "-o", str(workdir / "%(id)s.%(ext)s"),
            ]
            command.extend(cookie_args(cookie_path, allow_global=False))
            command.append(url)
            completed = subprocess.run(
                command,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=config.subtitle_timeout_seconds,
                check=False,
            )
            if completed.returncode != 0:
                return []
            files = sorted([*workdir.glob("*.vtt"), *workdir.glob("*.srt")])
            return _best_segments(files)
    except (OSError, subprocess.TimeoutExpired):
        return []
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def load_download_task_subtitles(download_task_id: str) -> list[SubtitleSegment]:
    _ = file_service.validate_task_id(download_task_id)
    files = file_service.list_files(download_task_id)
    return _best_segments(files)


_NON_CHINESE_NOTICE = "当前字幕为非中文来源，该视频暂无可用的中文字幕。"


def _is_chinese_text(text: str) -> bool:
    """判断文本是否包含中文字符（用于确认字幕内容语言，而非仅依赖轨道标签）。"""
    return bool(re.search(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]", text))


def _content_is_chinese(segments: list[SubtitleSegment]) -> bool:
    """抽样统计字幕内容，中文字符占多数的片段超过一半即视为中文字幕。"""
    if not segments:
        return False
    sample = segments[: min(len(segments), 50)]
    chinese_lines = sum(1 for segment in sample if _is_chinese_text(segment.text))
    return chinese_lines > len(sample) / 2


def _join_notices(*parts: str | None) -> str | None:
    merged = "；".join(part for part in parts if part)
    return merged or None


def _with_language_notice(
    segments: list[SubtitleSegment], base_notice: str | None
) -> str | None:
    """中文优先策略下，若最终字幕内容非中文则明确标注，避免误以为是中文字幕。"""
    if _content_is_chinese(segments):
        return base_notice
    return _join_notices(base_notice, _NON_CHINESE_NOTICE)


def get_subtitle_segments(
    url: str | None,
    download_task_id: str | None,
    cookie_content: str | None = None,
) -> tuple[list[SubtitleSegment], SubtitleSource, str | None]:
    """返回字幕片段、来源标签与用户提示。中文轨道严格优先，非中文结果会标注。"""
    if download_task_id:
        segments = load_download_task_subtitles(download_task_id)
        if not segments:
            raise HTTPException(status_code=400, detail="该下载任务没有可总结的字幕文件")
        return segments, "local_task", _with_language_notice(segments, None)

    if not url:
        raise HTTPException(status_code=400, detail="需要提供 B 站视频链接")

    notices: list[str] = []
    try:
        segments = fetch_creator_subtitles(url, cookie_content=cookie_content)
        if segments:
            return segments, "bilibili_direct", _with_language_notice(segments, None)
        notices.append("未找到创作者上传字幕")
    except LoginRequiredSubtitle:
        notices.append("该视频字幕需要登录")
    except NoCreatorSubtitle:
        notices.append("未找到创作者上传字幕")
    except BilibiliSubtitleError as exc:
        logger.info("bilibili direct subtitles failed: %s", type(exc).__name__)
        notices.append("B 站字幕接口暂不可用")

    try:
        segments = fetch_anonymous_ai_subtitles(url)
        if segments:
            return (
                segments,
                "bilibili_ai",
                _with_language_notice(
                    segments, "当前使用 B站 AI 字幕，内容可能不完全准确。"
                ),
            )
        notices.append("未找到可读取的公开 AI 字幕")
    except NoCreatorSubtitle:
        notices.append("未找到可读取的公开 AI 字幕轨道")
    except BilibiliSubtitleError as exc:
        logger.info("bilibili anonymous ai subtitles failed: %s", type(exc).__name__)
        notices.append("公开 AI 字幕读取失败")

    if cookie_content:
        try:
            segments = fetch_ai_subtitles(url, cookie_content=cookie_content)
            if segments:
                return (
                    segments,
                    "bilibili_ai",
                    _with_language_notice(
                        segments, "当前使用 B站 AI 字幕，内容可能不完全准确。"
                    ),
                )
            notices.append("未找到可读取的 AI 字幕")
        except BilibiliSubtitleError as exc:
            logger.info("bilibili ai subtitles failed: %s", type(exc).__name__)
            notices.append("AI 字幕读取失败")

    segments = fetch_ytdlp_manual_subtitles(url, cookie_content)
    if segments:
        return segments, "yt_dlp", _with_language_notice(
            segments, "；".join(notices) or None
        )
    raise HTTPException(
        status_code=400,
        detail="；".join(notices) or "未找到可读取的字幕，且公开字幕回退为空。",
    )
