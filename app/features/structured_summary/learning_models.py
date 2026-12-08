"""视频学习工作台独立模型。"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from .models import VideoSummaryResult

ChatRole = Literal["user", "assistant"]


class LearningAnalyzeRequest(BaseModel):
    url: str | None = Field(default=None, max_length=2048)
    download_task_id: str | None = Field(default=None, max_length=128)
    max_length: int = Field(default=3000, ge=100, le=3000)
    cookie_content: str | None = Field(default=None, max_length=32768)


class TranscriptLine(BaseModel):
    seconds: int
    timestamp: str
    text: str
    start: float = 0
    end: float = 0


class AskMessage(BaseModel):
    role: ChatRole
    content: str = Field(max_length=4000)


class AskRequest(BaseModel):
    context_id: str = Field(min_length=8, max_length=128)
    question: str = Field(min_length=1, max_length=2000)
    history: list[AskMessage] = Field(default_factory=list, max_length=20)


class AskResponse(BaseModel):
    context_id: str
    answer: str
    source: Literal["ai", "local"] = "ai"
    notice: str | None = None
    references: list[TranscriptLine] = Field(default_factory=list)


class LocalSubtitleTaskView(BaseModel):
    task_id: str
    title: str
    subtitle_files: list[str] = Field(default_factory=list)
    languages: list[str] = Field(default_factory=list)
    updated_at: float = 0
    has_chinese: bool = False
    video_url: str | None = None


class LearningAnalysisResponse(BaseModel):
    mode: Literal["sync", "async"]
    task_id: str | None = None
    status: str | None = None
    progress: float = 0
    message: str = ""
    context_id: str | None = None
    source_task_id: str | None = None
    video_url: str | None = None
    result: VideoSummaryResult | None = None
    transcript: list[TranscriptLine] = Field(default_factory=list)
