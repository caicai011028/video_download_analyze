"""结构化总结扩展路由。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from ... import security as core_security
from ...features.membership import deps as membership_deps
from ...services import file_service, task_service, ytdlp_service
from . import security as summary_security
from .config import config
from .models import (
    StructuredSummaryConfigView,
    StructuredSummaryRequest,
    StructuredSummaryResponse,
)
from .service import summarize_structured
from .task_store import summary_task_store

router = APIRouter(
    prefix="/api/summary",
    tags=["structured-summary"],
    dependencies=[Depends(core_security.rate_limit)],
)


@router.get("/config", response_model=StructuredSummaryConfigView)
def get_summary_config() -> StructuredSummaryConfigView:
    return StructuredSummaryConfigView(
        sync_max_minutes=config.sync_max_minutes,
        chunk_chars=config.chunk_chars,
        max_chunks=config.max_chunks,
        subtitle_timeout_seconds=config.subtitle_timeout_seconds,
    )


@router.post(
    "/structured",
    response_model=StructuredSummaryResponse,
    dependencies=[Depends(membership_deps.require_member), Depends(core_security.rate_limit_heavy), Depends(membership_deps.check_summary_quota)],
)
def structured_summary(payload: StructuredSummaryRequest) -> StructuredSummaryResponse:
    if bool(payload.url) == bool(payload.download_task_id):
        raise HTTPException(status_code=400, detail="需要提供 url 或 download_task_id 中的一项，且不能同时提供")

    local_video_url: str | None = None
    if payload.url:
        normalized = summary_security.validate_bilibili_url(payload.url)
        payload.url = normalized
    else:
        task_id = payload.download_task_id or ""
        _ = file_service.validate_task_id(task_id)
        view = task_service.get(task_id)
        if view is None:
            raise HTTPException(status_code=404, detail="下载任务不存在")
        if view.status != "done":
            raise HTTPException(status_code=400, detail="只能总结已完成的下载任务字幕")
        local_video_url = next((item.url for item in view.items if item.status == "done"), None)

    duration = payload.duration
    if duration is None and payload.url:
        try:
            duration = ytdlp_service.probe(payload.url).duration
        except Exception:
            duration = None

    if payload.mode == "async":
        use_async = True
    elif payload.mode == "sync":
        use_async = False
    else:
        use_async = duration is None or duration * 60 > config.sync_max_minutes * 60

    if use_async:
        created_id = summary_task_store.create(
            payload.url,
            download_task_id=payload.download_task_id,
            duration=duration,
            max_length=payload.max_length,
        )
        view = summary_task_store.get(created_id)
        return StructuredSummaryResponse(
            mode="async",
            task_id=created_id,
            status=view.status if view else "queued",
            progress=view.progress if view else 0,
            message=view.message if view else "等待总结",
            video_url=payload.url or local_video_url,
        )

    result, video_url = summarize_structured(payload.url, payload.download_task_id, payload.max_length)
    return StructuredSummaryResponse(
        mode="sync",
        status="done",
        progress=100,
        message="总结完成",
        result=result,
        video_url=video_url or local_video_url,
    )


@router.get(
    "/tasks/{task_id}",
    response_model=StructuredSummaryResponse,
    dependencies=[Depends(membership_deps.require_member)],
)
def get_summary_task(task_id: str) -> StructuredSummaryResponse:
    view = summary_task_store.get(task_id)
    if view is None:
        raise HTTPException(status_code=404, detail="总结任务不存在")
    return StructuredSummaryResponse(
        mode="async",
        task_id=task_id,
        status=view.status,
        progress=view.progress,
        message=view.message,
        result=view.result,
        video_url=view.video_url,
    )


@router.post(
    "/tasks/{task_id}/cancel",
    response_model=StructuredSummaryResponse,
    dependencies=[Depends(membership_deps.require_member)],
)
def cancel_summary_task(task_id: str) -> StructuredSummaryResponse:
    view = summary_task_store.cancel(task_id)
    if view is None:
        raise HTTPException(status_code=404, detail="总结任务不存在")
    return StructuredSummaryResponse(
        mode="async",
        task_id=task_id,
        status=view.status,
        progress=view.progress,
        message=view.message,
        result=view.result,
        video_url=view.video_url,
    )
