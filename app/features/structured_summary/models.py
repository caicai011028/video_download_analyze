"""结构化总结扩展的数据模型。"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

TaskStatus = Literal["queued", "running", "done", "failed", "canceled"]
SubtitleSource = Literal["bilibili_direct", "bilibili_ai", "yt_dlp", "local_task", "unknown"]


class StructuredSummaryRequest(BaseModel):
    url: str | None = Field(default=None, max_length=2048)
    download_task_id: str | None = Field(default=None, max_length=128)
    duration: int | None = Field(default=None, ge=0, le=86400)
    max_length: int = Field(default=800, ge=100, le=3000)
    mode: Literal["auto", "sync", "async"] = "auto"


class SummaryHighlight(BaseModel):
    text: str
    timestamp: str | None = None
    seconds: int | None = None


class SummaryChapter(BaseModel):
    timestamp: str
    seconds: int
    title: str


class VideoSummaryResult(BaseModel):
    source: Literal["ai", "local"]
    summary: str
    highlights: list[SummaryHighlight] = Field(default_factory=list)
    chapters: list[SummaryChapter] = Field(default_factory=list)
    notice: str | None = None
    subtitle_source: SubtitleSource = "unknown"


class StructuredSummaryResponse(BaseModel):
    mode: Literal["sync", "async"]
    task_id: str | None = None
    status: TaskStatus | None = None
    progress: float = 0
    message: str = ""
    result: VideoSummaryResult | None = None
    video_url: str | None = None


class SummaryTaskView(BaseModel):
    id: str
    status: TaskStatus
    progress: float = 0
    message: str = ""
    created_at: float
    result: VideoSummaryResult | None = None
    video_url: str | None = None
    subtitle_source: SubtitleSource = "unknown"


class StructuredSummaryConfigView(BaseModel):
    sync_max_minutes: int
    chunk_chars: int
    max_chunks: int
    subtitle_timeout_seconds: int
