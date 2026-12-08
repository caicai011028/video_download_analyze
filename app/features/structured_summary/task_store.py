"""结构化总结的独立内存任务注册表。"""
from __future__ import annotations

import logging
import threading
import time
import uuid
from dataclasses import dataclass, field

from fastapi import HTTPException

from ...config import settings
from .models import SummaryTaskView
from .security import validate_bilibili_url

logger = logging.getLogger("whalesave.structured_summary.tasks")


class _SummaryCanceled(Exception):
    pass


@dataclass
class _SummaryTask:
    id: str
    status: str
    progress: float
    message: str
    created_at: float
    video_url: str | None
    download_task_id: str | None
    duration: int | None
    max_length: int
    cancel_event: threading.Event = field(default_factory=threading.Event)
    result: object | None = None
    subtitle_source: str = "unknown"
    lock: threading.Lock = field(default_factory=threading.Lock)


class SummaryTaskStore:
    def __init__(self) -> None:
        self._tasks: dict[str, _SummaryTask] = {}
        self._lock = threading.Lock()
        self._semaphore = threading.BoundedSemaphore(max(1, settings.max_concurrent_tasks))

    def create(
        self,
        url: str | None,
        download_task_id: str | None = None,
        duration: int | None = None,
        max_length: int = 800,
    ) -> str:
        task_id = uuid.uuid4().hex
        task = _SummaryTask(
            id=task_id,
            status="queued",
            progress=0,
            message="等待总结",
            created_at=time.time(),
            video_url=url,
            download_task_id=download_task_id,
            duration=duration,
            max_length=max_length,
        )
        with self._lock:
            self._tasks[task_id] = task
        threading.Thread(target=self._run, args=(task_id,), daemon=True).start()
        logger.info("summary task created: %s", task_id)
        return task_id

    def _set(
        self,
        task: _SummaryTask,
        *,
        status: str | None = None,
        progress: float | None = None,
        message: str | None = None,
        result: object | None = None,
        subtitle_source: str | None = None,
    ) -> None:
        with task.lock:
            if status is not None:
                task.status = status
            if progress is not None:
                task.progress = round(float(progress), 1)
            if message is not None:
                task.message = message
            if result is not None:
                task.result = result
            if subtitle_source is not None:
                task.subtitle_source = subtitle_source

    def _run(self, task_id: str) -> None:
        task = self._tasks.get(task_id)
        if task is None:
            return
        with self._semaphore:
            self._set(task, status="running", message="开始总结")

            def on_progress(value: float, message: str) -> None:
                if task.cancel_event.is_set():
                    raise _SummaryCanceled
                self._set(task, progress=value, message=message)

            try:
                if task.video_url:
                    _ = validate_bilibili_url(task.video_url)
                from .service import summarize_structured

                result, video_url = summarize_structured(
                    task.video_url,
                    task.download_task_id,
                    task.max_length,
                    on_progress,
                )
                if task.cancel_event.is_set():
                    raise _SummaryCanceled
                self._set(
                    task,
                    status="done",
                    progress=100,
                    message="总结完成",
                    result=result,
                    subtitle_source=result.subtitle_source,
                )
                if video_url:
                    task.video_url = video_url
                logger.info("summary task done: %s", task_id)
            except _SummaryCanceled:
                self._set(task, status="canceled", message="任务已取消")
            except HTTPException as exc:
                message = str(exc.detail)
                self._set(task, status="failed", message=message)
                logger.warning("summary task failed: %s reason=%s", task_id, message)
            except Exception:
                message = "总结失败，请稍后重试"
                self._set(task, status="failed", message=message)
                logger.exception("summary task failed: %s", task_id)

    def get(self, task_id: str) -> SummaryTaskView | None:
        task = self._tasks.get(task_id)
        if task is None:
            return None
        with task.lock:
            return SummaryTaskView(
                id=task.id,
                status=task.status,  # type: ignore[arg-type]
                progress=task.progress,
                message=task.message,
                created_at=task.created_at,
                result=task.result,  # type: ignore[arg-type]
                video_url=task.video_url,
                subtitle_source=task.subtitle_source,  # type: ignore[arg-type]
            )

    def cancel(self, task_id: str) -> SummaryTaskView | None:
        task = self._tasks.get(task_id)
        if task is None:
            return None
        task.cancel_event.set()
        if task.status in {"queued", "running"}:
            self._set(task, message="任务取消中")
        return self.get(task_id)

    def cleanup_expired(self, ttl_hours: int | None = None) -> int:
        ttl = settings.task_ttl_hours if ttl_hours is None else ttl_hours
        threshold = time.time() - ttl * 3600
        with self._lock:
            expired = [task_id for task_id, task in self._tasks.items() if task.created_at <= threshold]
            for task_id in expired:
                del self._tasks[task_id]
        return len(expired)


summary_task_store = SummaryTaskStore()
