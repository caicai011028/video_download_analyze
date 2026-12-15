"""内存任务队列：创建、进度聚合、并发控制与取消。"""
from __future__ import annotations

import logging
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import cast

from fastapi import HTTPException

from .. import security
from ..config import settings
from ..features.structured_summary.local_catalog import write_metadata
from ..models import TaskItem, TaskStatus, TaskView
from . import file_service, ytdlp_service

_MAX_ITEMS = 100
_PROGRESS_THROTTLE_SECONDS = 0.1
logger = logging.getLogger("whalesave.tasks")


@dataclass
class _Task:
    id: str
    status: TaskStatus
    progress: float
    message: str
    created_at: float
    items: list[TaskItem]
    cancel_event: threading.Event = field(default_factory=threading.Event)
    format_id: str | None = None
    with_subtitles: bool = False
    auto_subtitles: bool = False
    subtitle_langs: list[str] = field(default_factory=list)
    cookie_content: str | None = None
    download_url: str | None = None
    zip_url: str | None = None
    lock: threading.Lock = field(default_factory=threading.Lock)


class TaskService:
    _tasks: dict[str, _Task]
    _lock: threading.Lock
    _semaphore: threading.BoundedSemaphore

    def __init__(self) -> None:
        self._tasks = {}
        self._lock = threading.Lock()
        self._semaphore = threading.BoundedSemaphore(settings.max_concurrent_tasks)

    def create(
        self,
        urls: list[str],
        *,
        format_id: str | None = None,
        playlist_limit: int = 20,
        with_subtitles: bool = False,
        auto_subtitles: bool = False,
        subtitle_langs: list[str] | None = None,
        cookie_content: str | None = None,
    ) -> str:
        entries: list[dict[str, str]] = []
        for url in urls:
            entries.extend(ytdlp_service.flatten(url, playlist_limit, cookie_content=cookie_content))
            if len(entries) >= _MAX_ITEMS:
                break
        items = [
            TaskItem(url=entry["url"], title=entry.get("title", ""))
            for entry in entries[:_MAX_ITEMS]
        ]
        task_id = uuid.uuid4().hex
        task = _Task(
            id=task_id,
            status=cast(TaskStatus, "queued"),
            progress=0,
            message="等待下载",
            created_at=time.time(),
            items=items,
            format_id=format_id,
            with_subtitles=with_subtitles,
            auto_subtitles=auto_subtitles,
            subtitle_langs=list(subtitle_langs or []),
            cookie_content=cookie_content,
        )
        with self._lock:
            self._tasks[task_id] = task
        threading.Thread(target=self._run, args=(task_id,), daemon=True).start()
        return task_id

    def _run(self, task_id: str) -> None:
        task = self._tasks.get(task_id)
        if task is None:
            return
        with self._semaphore:
            self._set_task(task, status=cast(TaskStatus, "running"), message="开始下载")
            for index, item in enumerate(task.items):
                if task.cancel_event.is_set():
                    self._set_item(task, index, status=cast(TaskStatus, "canceled"), message="任务已取消")
                    continue
                self._set_item(task, index, status=cast(TaskStatus, "running"), message="下载中", progress=0)
                last_update = [0.0]

                def on_progress(value: float, item_index: int = index) -> None:
                    now = time.monotonic()
                    if now - last_update[0] >= _PROGRESS_THROTTLE_SECONDS or value >= 100:
                        last_update[0] = now
                        self._set_item(task, item_index, progress=value)
                        self._aggregate(task, item_index, value)

                try:
                    _ = security.validate_media_url(item.url)
                    outcome = ytdlp_service.download_one(
                        item.url,
                        file_service.task_dir(task_id, create=True),
                        format_id=task.format_id,
                        with_subtitles=task.with_subtitles,
                        auto_subtitles=task.auto_subtitles,
                        subtitle_langs=task.subtitle_langs,
                        on_progress=on_progress,
                        should_cancel=task.cancel_event.is_set,
                        cookie_content=task.cookie_content,
                    )
                    self._set_item(
                        task,
                        index,
                        status=cast(TaskStatus, "done"),
                        progress=100,
                        message=outcome.message,
                        file_name=outcome.file_path.name if outcome.file_path else None,
                    )
                    self._aggregate(task, index, 100)
                except ytdlp_service.DownloadCanceled as exc:
                    self._set_item(task, index, status=cast(TaskStatus, "canceled"), message=str(exc))
                except ytdlp_service.DownloadError as exc:
                    self._set_item(task, index, status=cast(TaskStatus, "failed"), message=str(exc), error=str(exc))
                except HTTPException as exc:
                    message = str(exc.detail)
                    self._set_item(task, index, status=cast(TaskStatus, "failed"), message=message, error=message)
                except Exception:
                    message = "下载失败，请稍后重试"
                    self._set_item(task, index, status=cast(TaskStatus, "failed"), message=message, error=message)

            succeeded = [item for item in task.items if item.status == "done"]
            if succeeded:
                try:
                    write_metadata(
                        task_id,
                        [item.url for item in task.items],
                        succeeded[0].title or "",
                    )
                except Exception:
                    logger.debug("写入 metadata.json 失败: %s", task_id)
            if task.cancel_event.is_set():
                status = cast(TaskStatus, "canceled")
                message = "任务已取消"
            elif succeeded:
                status = cast(TaskStatus, "done")
                message = f"完成 {len(succeeded)}/{len(task.items)} 个视频"
            else:
                status = cast(TaskStatus, "failed")
                message = "没有视频下载成功"
            self._set_task(
                task,
                status=status,
                message=message,
                progress=100 if status == "done" else task.progress,
                download_url=f"/api/files/{task_id}" if succeeded else None,
                zip_url=f"/api/files/{task_id}?archive=1" if len(succeeded) > 1 else None,
            )
            task.cookie_content = None

    def _set_task(self, task: _Task, **updates: object) -> None:
        with task.lock:
            for key, value in updates.items():
                setattr(task, key, value)

    def _set_item(self, task: _Task, index: int, **updates: object) -> None:
        with task.lock:
            item = task.items[index]
            for key, value in updates.items():
                setattr(item, key, value)

    def _aggregate(self, task: _Task, index: int, value: float) -> None:
        with task.lock:
            finished = sum(1 for item in task.items[:index] if item.status in {"done", "failed", "canceled"})
            task.progress = min(100.0, (finished + value / 100) / max(len(task.items), 1) * 100)

    def get(self, task_id: str) -> TaskView | None:
        with self._lock:
            task = self._tasks.get(task_id)
        if task is None:
            return None
        with task.lock:
            return TaskView(
                id=task.id,
                status=task.status,
                progress=round(task.progress, 1),
                message=task.message,
                created_at=task.created_at,
                items=[item.model_copy(deep=True) for item in task.items],
                download_url=task.download_url,
                zip_url=task.zip_url,
            )

    def cancel(self, task_id: str) -> TaskView | None:
        with self._lock:
            task = self._tasks.get(task_id)
        if task is None:
            return None
        task.cancel_event.set()
        if task.status in {"queued", "running"}:
            self._set_task(task, status=cast(TaskStatus, "canceled"), message="任务已取消")
        return self.get(task_id)

    def cleanup_expired(self) -> int:
        threshold = time.time() - settings.task_ttl_hours * 3600
        removed = 0
        with self._lock:
            for task_id, task in list(self._tasks.items()):
                if task.created_at < threshold and task.status in {"done", "failed", "canceled"}:
                    del self._tasks[task_id]
                    removed += 1
        _ = file_service.cleanup_expired()
        return removed


task_service = TaskService()
