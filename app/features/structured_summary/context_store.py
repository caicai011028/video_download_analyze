"""当前视频临时上下文存储，刷新页面后自然失效。"""
from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass

from .learning_config import learning_config
from .learning_models import TranscriptLine
from .models import VideoSummaryResult


@dataclass(frozen=True)
class LearningContext:
    context_id: str
    result: VideoSummaryResult
    transcript: tuple[TranscriptLine, ...]
    video_url: str | None
    source_task_id: str | None
    created_at: float


class LearningContextStore:
    def __init__(self) -> None:
        self._items: dict[str, LearningContext] = {}
        self._lock = threading.Lock()

    def create(
        self,
        result: VideoSummaryResult,
        transcript: list[TranscriptLine],
        video_url: str | None,
        source_task_id: str | None,
    ) -> str:
        self.cleanup_expired()
        context_id = uuid.uuid4().hex
        entry = LearningContext(
            context_id=context_id,
            result=result,
            transcript=tuple(transcript),
            video_url=video_url,
            source_task_id=source_task_id,
            created_at=time.time(),
        )
        with self._lock:
            self._items[context_id] = entry
            while len(self._items) > learning_config.context_max_entries:
                oldest = min(self._items.values(), key=lambda item: item.created_at)
                del self._items[oldest.context_id]
        return context_id

    def get(self, context_id: str) -> LearningContext | None:
        with self._lock:
            entry = self._items.get(context_id)
            if entry is None:
                return None
            ttl = learning_config.context_ttl_minutes * 60
            if time.time() - entry.created_at > ttl:
                del self._items[context_id]
                return None
            return entry

    def cleanup_expired(self) -> int:
        threshold = time.time() - learning_config.context_ttl_minutes * 60
        with self._lock:
            expired = [key for key, item in self._items.items() if item.created_at < threshold]
            for key in expired:
                del self._items[key]
        return len(expired)


learning_context_store = LearningContextStore()
