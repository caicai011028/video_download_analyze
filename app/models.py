"""请求与响应数据模型。"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator

TaskStatus = Literal["queued", "running", "done", "failed", "canceled"]


class LoginRequest(BaseModel):
    password: str = Field(min_length=1, max_length=128)


class AuthStatus(BaseModel):
    authenticated: bool
    password_required: bool


class PublicConfig(BaseModel):
    app_name: str
    password_required: bool
    max_batch_urls: int
    max_file_size_mb: int
    playlist_limit_max: int
    ai_enabled: bool
    vip_demo_enabled: bool = True
    vip_demo_code: str = ""
    compliance_notice: str = ""


_COOKIE_MAX_LENGTH = 262144


class ProbeRequest(BaseModel):
    url: str = Field(min_length=8, max_length=2048)
    cookie_content: str | None = Field(default=None, max_length=_COOKIE_MAX_LENGTH)


class FormatOption(BaseModel):
    format_id: str
    ext: str = ""
    resolution: str | None = None
    height: int | None = None
    vcodec: str | None = None
    acodec: str | None = None
    filesize: int | None = None
    filesize_approx: int | None = None
    protocol: str | None = None
    note: str | None = None


class ProbeResult(BaseModel):
    id: str
    title: str
    thumbnail: str | None = None
    duration: int | None = None
    uploader: str | None = None
    description: str = ""
    formats: list[FormatOption] = Field(default_factory=list)
    subtitles: list[str] = Field(default_factory=list)
    automatic_captions: list[str] = Field(default_factory=list)


class DownloadRequest(BaseModel):
    urls: list[str] = Field(min_length=1, max_length=50)
    format_id: str | None = None
    playlist_limit: int = Field(default=20, ge=1, le=50)
    with_subtitles: bool = False
    auto_subtitles: bool = False
    subtitle_langs: list[str] = Field(default_factory=list)
    cookie_content: str | None = Field(default=None, max_length=_COOKIE_MAX_LENGTH)


class TaskItem(BaseModel):
    url: str
    title: str = ""
    status: TaskStatus = "queued"
    progress: float = 0
    message: str = ""
    file_name: str | None = None
    error: str | None = None


class TaskView(BaseModel):
    id: str
    status: TaskStatus
    progress: float = 0
    message: str = ""
    created_at: float
    items: list[TaskItem] = Field(default_factory=list)
    download_url: str | None = None
    zip_url: str | None = None


class TaskCreated(BaseModel):
    task_id: str


class SummaryRequest(BaseModel):
    url: str | None = None
    task_id: str | None = None
    text: str | None = None
    max_length: int = Field(default=600, ge=100, le=4000)

    @model_validator(mode="after")
    def _require_source(self) -> "SummaryRequest":
        if not any((self.url, self.task_id, self.text)):
            raise ValueError("需要提供 url、task_id 或 text 中的一项")
        return self


class SummaryResult(BaseModel):
    source: Literal["ai", "local"]
    summary: str
    highlights: list[str] = Field(default_factory=list)
    notice: str | None = None


class TranslateRequest(BaseModel):
    text: str = Field(min_length=1, max_length=20000)
    target_lang: str = Field(default="zh-CN", max_length=20)
    source_lang: str | None = Field(default=None, max_length=20)


class TranslateResult(BaseModel):
    source: Literal["ai", "local"]
    translated: str
    notice: str | None = None


class SubtitleRequest(BaseModel):
    url: str | None = None
    task_id: str | None = None
    langs: list[str] = Field(default_factory=lambda: ["zh", "zh-Hans", "en"])
    auto: bool = True
    max_lines: int = Field(default=80, ge=10, le=300)

    @model_validator(mode="after")
    def _require_source(self) -> "SubtitleRequest":
        if not any((self.url, self.task_id)):
            raise ValueError("需要提供 url 或 task_id")
        return self


class SubtitleTrack(BaseModel):
    language: str
    auto_generated: bool = False
    lines: list[str] = Field(default_factory=list)


class SubtitleResult(BaseModel):
    tracks: list[SubtitleTrack] = Field(default_factory=list)
    notice: str | None = None


class ErrorResponse(BaseModel):
    detail: str
    code: str = "error"
