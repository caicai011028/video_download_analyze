"""视频学习工作台 API 路由。"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from ... import security as core_security
from ...features.membership import deps as membership_deps
from .learning_models import (
    AskRequest,
    AskResponse,
    LearningAnalysisResponse,
    LearningAnalyzeRequest,
    LocalSubtitleTaskView,
)
from .learning_service import analyze, ask, ask_stream
from .local_catalog import scan_local_subtitle_tasks

router = APIRouter(
    prefix="/api/learning",
    tags=["video-learning"],
    dependencies=[Depends(core_security.rate_limit)],
)


@router.get("/subtitle-tasks", response_model=list[LocalSubtitleTaskView], dependencies=[Depends(membership_deps.require_member)])
def list_subtitle_tasks() -> list[LocalSubtitleTaskView]:
    return [
        LocalSubtitleTaskView(
            task_id=task.task_id,
            title=task.title,
            subtitle_files=[path.name for path in task.subtitle_files],
            languages=task.languages,
            updated_at=task.updated_at,
            has_chinese=task.has_chinese,
            video_url=task.video_url,
        )
        for task in scan_local_subtitle_tasks()
    ]


@router.post(
    "/analyze",
    response_model=LearningAnalysisResponse,
    dependencies=[Depends(membership_deps.require_member), Depends(core_security.rate_limit_heavy), Depends(membership_deps.check_learning_quota)],
)
def analyze_video(payload: LearningAnalyzeRequest) -> LearningAnalysisResponse:
    return analyze(
        payload.url,
        payload.download_task_id,
        payload.max_length,
        payload.cookie_content,
    )


@router.post(
    "/ask",
    response_model=AskResponse,
    dependencies=[Depends(membership_deps.require_member)],
)
def ask_video(payload: AskRequest) -> AskResponse:
    return ask(payload.context_id, payload.question, payload.history)


@router.post(
    "/ask/stream",
    dependencies=[Depends(membership_deps.require_member)],
)
def ask_video_stream(payload: AskRequest) -> StreamingResponse:
    return StreamingResponse(
        ask_stream(payload.context_id, payload.question, payload.history),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
