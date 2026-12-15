"""任务文件的安全存放、打包与清理。"""
from __future__ import annotations

import re
import shutil
import time
import zipfile
from pathlib import Path

from fastapi import HTTPException

from ..config import settings

_TASK_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_UNSAFE_NAME_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_INTERNAL_FILE_NAMES = {"metadata.json", "metadata.json.tmp"}


def validate_task_id(task_id: str) -> str:
    if not _TASK_ID_RE.fullmatch(task_id):
        raise HTTPException(status_code=400, detail="任务 ID 无效")
    return task_id


def task_dir(task_id: str, create: bool = False) -> Path:
    validate_task_id(task_id)
    path = settings.download_dir / task_id
    if create:
        path.mkdir(parents=True, exist_ok=True)
    return path


def safe_filename(name: str) -> str:
    cleaned = _UNSAFE_NAME_RE.sub("_", name).strip(" .")
    return (cleaned or "download")[:120]


def list_files(task_id: str) -> list[Path]:
    folder = task_dir(task_id)
    if not folder.is_dir():
        return []
    return sorted(
        (item for item in folder.rglob("*") if item.is_file() and item.name not in _INTERNAL_FILE_NAMES),
        key=lambda item: item.name,
    )


def build_archive(task_id: str) -> Path:
    files = list_files(task_id)
    if not files:
        raise HTTPException(status_code=404, detail="没有可打包的文件")
    settings.tmp_dir.mkdir(parents=True, exist_ok=True)
    archive_path = settings.tmp_dir / f"{task_id}.zip"
    used: set[str] = set()
    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for file_path in files:
            arcname = safe_filename(file_path.name)
            if arcname in used:
                arcname = f"{file_path.parent.name}_{arcname}"[:120]
            used.add(arcname)
            archive.write(file_path, arcname=arcname)
    return archive_path


def delete_task_files(task_id: str) -> None:
    folder = task_dir(task_id)
    if folder.is_dir():
        shutil.rmtree(folder, ignore_errors=True)
    archive_path = settings.tmp_dir / f"{task_id}.zip"
    archive_path.unlink(missing_ok=True)


def cleanup_expired(ttl_hours: int | None = None) -> int:
    ttl = settings.task_ttl_hours if ttl_hours is None else ttl_hours
    threshold = time.time() - ttl * 3600
    removed = 0
    for folder in settings.download_dir.iterdir():
        if not folder.is_dir() or not _TASK_ID_RE.fullmatch(folder.name):
            continue
        if folder.stat().st_mtime <= threshold:
            delete_task_files(folder.name)
            removed += 1
    for archive in settings.tmp_dir.glob("*.zip"):
        if archive.stat().st_mtime <= threshold:
            archive.unlink(missing_ok=True)
    return removed
