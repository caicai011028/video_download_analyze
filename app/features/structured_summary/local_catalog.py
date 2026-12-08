"""本地下载字幕目录扫描与链接匹配。"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from fastapi import HTTPException

from ...config import settings
from ...services import file_service

_BV_RE = re.compile(r"BV[0-9A-Za-z]{10}")
_AV_RE = re.compile(r"(?:^|/|\?|=)av(\d+)", re.IGNORECASE)
_LANGUAGE_RE = re.compile(r"^[A-Za-z0-9_-]+$")
_MEDIA_SUFFIXES = {".mp4", ".mkv", ".webm", ".mov", ".m4v"}


@dataclass
class LocalSubtitleTask:
    task_id: str
    title: str
    subtitle_files: list[Path] = field(default_factory=list)
    languages: list[str] = field(default_factory=list)
    updated_at: float = 0
    has_chinese: bool = False
    video_url: str | None = None


def extract_video_ids(url: str) -> set[str]:
    text = str(url or "")
    ids: set[str] = set()
    bv_match = _BV_RE.search(text)
    if bv_match:
        ids.add(bv_match.group(0).upper())
    av_match = _AV_RE.search(text)
    if av_match:
        ids.add(f"AV{av_match.group(1)}")
    return ids


def _safe_task_id(name: str) -> str | None:
    try:
        return file_service.validate_task_id(name)
    except HTTPException:
        return None


def _language_from_path(path: Path) -> str:
    parts = path.stem.split(".")
    language = parts[1] if len(parts) > 1 else parts[0]
    return language if _LANGUAGE_RE.fullmatch(language) else "unknown"


def _metadata_path(task_id: str) -> Path:
    return file_service.task_dir(task_id) / "metadata.json"


def write_metadata(task_id: str, urls: list[str], title: str = "") -> Path:
    """由下载流程后续调用：保存链接与任务映射，不影响媒体文件。"""
    _ = file_service.validate_task_id(task_id)
    folder = file_service.task_dir(task_id, create=True)
    ids: set[str] = set()
    for url in urls:
        ids |= extract_video_ids(url)
    payload = {
        "task_id": task_id,
        "urls": [str(url) for url in urls if url],
        "bvid": next((item for item in ids if item.startswith("BV")), None),
        "aid": next((item[2:] for item in ids if item.startswith("AV")), None),
        "title": title,
        "created_at": time.time(),
    }
    target = folder / "metadata.json"
    temp = folder / "metadata.json.tmp"
    temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(target)
    return target


def read_metadata(task_id: str) -> dict | None:
    _ = file_service.validate_task_id(task_id)
    path = _metadata_path(task_id)
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def _metadata_ids(metadata: dict | None) -> set[str]:
    if not metadata:
        return set()
    ids: set[str] = set()
    for url in metadata.get("urls") or []:
        ids |= extract_video_ids(str(url))
    bvid = metadata.get("bvid")
    if bvid:
        ids.add(str(bvid).upper())
    aid = metadata.get("aid")
    if aid:
        ids.add(f"AV{aid}")
    return ids


def _display_title(folder: Path, metadata: dict | None) -> str:
    if metadata and metadata.get("title"):
        return str(metadata["title"])
    for path in sorted(folder.iterdir()):
        if path.suffix.lower() in _MEDIA_SUFFIXES:
            return path.stem.split("_", 1)[-1]
    return folder.name


def scan_local_subtitle_tasks() -> list[LocalSubtitleTask]:
    if not settings.download_dir.is_dir():
        return []
    tasks: list[LocalSubtitleTask] = []
    for folder in settings.download_dir.iterdir():
        if not folder.is_dir():
            continue
        task_id = _safe_task_id(folder.name)
        if not task_id:
            continue
        subtitle_files = [
            path for path in folder.rglob("*")
            if path.is_file()
            and path.suffix.lower() in {".vtt", ".srt"}
            and "auto" not in path.stem.lower()
        ]
        if not subtitle_files:
            continue
        metadata = read_metadata(task_id)
        languages = sorted({_language_from_path(path) for path in subtitle_files})
        urls = metadata.get("urls") if metadata else None
        tasks.append(
            LocalSubtitleTask(
                task_id=task_id,
                title=_display_title(folder, metadata),
                subtitle_files=subtitle_files,
                languages=languages,
                updated_at=max(path.stat().st_mtime for path in subtitle_files),
                has_chinese=any("zh" in language.lower() for language in languages),
                video_url=str(urls[0]) if isinstance(urls, list) and urls else None,
            )
        )
    tasks.sort(key=lambda item: item.updated_at, reverse=True)
    return tasks


def find_task_for_url(url: str) -> LocalSubtitleTask | None:
    ids = extract_video_ids(url)
    if not ids:
        return None
    for task in scan_local_subtitle_tasks():
        metadata = read_metadata(task.task_id)
        if ids & _metadata_ids(metadata):
            return task
        filename_text = " ".join(path.name for path in task.subtitle_files)
        if ids & extract_video_ids(filename_text):
            return task
    return None
