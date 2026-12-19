"""统一 API 路由。"""
from __future__ import annotations

from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse

from . import security
from .features.membership import deps as membership_deps
from .services import ai_service, file_service, proxy_pool, ytdlp_service
from .services.task_service import task_service
from .config import settings
from .models import (
    AuthStatus,
    DownloadRequest,
    LoginRequest,
    ProbeRequest,
    ProbeResult,
    PublicConfig,
    SubtitleRequest,
    SubtitleResult,
    SummaryRequest,
    SummaryResult,
    TaskCreated,
    TaskView,
    TranslateRequest,
    TranslateResult,
)

router = APIRouter(prefix="/api", dependencies=[Depends(security.rate_limit)])


def _require_vip_for_download(
    payload: DownloadRequest,
    user=Depends(membership_deps.get_current_user),
) -> None:
    """下载参数中任一 Pro 特性都要 VIP：多链接、播放列表、字幕、指定清晰度。"""
    if len(payload.urls) == 1 and not payload.with_subtitles and not payload.auto_subtitles and not payload.format_id:
        return
    membership_deps.require_vip(user)


@router.get("/config", response_model=PublicConfig)
def get_config() -> PublicConfig:
    return PublicConfig(
        app_name=settings.app_name,
        password_required=bool(settings.access_password),
        max_batch_urls=settings.max_batch_urls,
        max_file_size_mb=settings.max_file_size_mb,
        playlist_limit_max=settings.playlist_limit_max,
        ai_enabled=bool(settings.ai_api_key),
        compliance_notice=settings.compliance_notice,
    )


@router.get("/auth/status", response_model=AuthStatus)
def auth_status(request: Request) -> AuthStatus:
    return AuthStatus(
        authenticated=security.is_authenticated(request),
        password_required=bool(settings.access_password),
    )


@router.post("/auth/login", response_model=AuthStatus)
def login(payload: LoginRequest, response: Response) -> AuthStatus:
    if not settings.access_password:
        return AuthStatus(authenticated=True, password_required=False)
    if not security.verify_password(payload.password):
        raise HTTPException(status_code=401, detail="访问密码错误")
    response.set_cookie(
        security.COOKIE_NAME,
        security.create_session_token(),
        max_age=security.SESSION_TTL_SECONDS,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
    )
    return AuthStatus(authenticated=True, password_required=True)


@router.post("/auth/logout", response_model=AuthStatus)
def logout(response: Response) -> AuthStatus:
    response.delete_cookie(security.COOKIE_NAME, path="/")
    return AuthStatus(authenticated=False, password_required=bool(settings.access_password))


@router.post("/probe", response_model=ProbeResult, dependencies=[Depends(membership_deps.require_member), Depends(security.rate_limit_heavy)])
def probe(payload: ProbeRequest) -> ProbeResult:
    _ = security.validate_media_url(payload.url)
    return ytdlp_service.probe(payload.url, cookie_content=payload.cookie_content)


@router.post(
    "/download",
    response_model=TaskCreated,
    dependencies=[
        Depends(membership_deps.require_member),
        Depends(security.rate_limit_heavy),
        Depends(_require_vip_for_download),
        Depends(membership_deps.check_download_quota),
    ],
)
def download(payload: DownloadRequest) -> TaskCreated:
    if len(payload.urls) > settings.max_batch_urls:
        raise HTTPException(status_code=400, detail=f"单次最多提交 {settings.max_batch_urls} 个链接")
    if payload.playlist_limit > settings.playlist_limit_max:
        raise HTTPException(status_code=400, detail=f"播放列表最多允许 {settings.playlist_limit_max} 条")
    for url in payload.urls:
        _ = security.validate_media_url(url)
    task_id = task_service.create(
        payload.urls,
        format_id=payload.format_id,
        playlist_limit=payload.playlist_limit,
        with_subtitles=payload.with_subtitles,
        auto_subtitles=payload.auto_subtitles,
        subtitle_langs=payload.subtitle_langs,
        cookie_content=payload.cookie_content,
    )
    return TaskCreated(task_id=task_id)


@router.get("/tasks/{task_id}", response_model=TaskView, dependencies=[Depends(membership_deps.require_member)])
def get_task(task_id: str) -> TaskView:
    view = task_service.get(task_id)
    if view is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    return view


@router.post("/tasks/{task_id}/cancel", response_model=TaskView, dependencies=[Depends(membership_deps.require_member)])
def cancel_task(task_id: str) -> TaskView:
    view = task_service.cancel(task_id)
    if view is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    return view


def _require_vip_for_archive(
    archive: bool = False,
    user=Depends(membership_deps.get_current_user),
) -> None:
    if archive:
        membership_deps.require_vip(user)


@router.get("/files/{task_id}", dependencies=[Depends(membership_deps.require_member), Depends(_require_vip_for_archive)])
def get_file(task_id: str, archive: bool = False) -> FileResponse:
    _ = file_service.validate_task_id(task_id)
    files = file_service.list_files(task_id)
    if not files:
        raise HTTPException(status_code=404, detail="文件不存在或已被清理")
    if len(files) == 1 and not archive:
        target = files[0]
        filename = target.name
    else:
        target = file_service.build_archive(task_id)
        filename = f"{task_id}.zip"
    return FileResponse(
        target,
        filename=file_service.safe_filename(filename),
        media_type="application/octet-stream",
    )


@router.post("/subtitles", response_model=SubtitleResult, dependencies=[Depends(membership_deps.require_member), Depends(security.rate_limit_heavy), Depends(membership_deps.require_vip)])
def subtitles(payload: SubtitleRequest) -> SubtitleResult:
    url = payload.url
    if url:
        _ = security.validate_media_url(url)
    else:
        view = task_service.get(payload.task_id or "")
        if view is None:
            raise HTTPException(status_code=404, detail="任务不存在")
        done_items = [item for item in view.items if item.status == "done"]
        if not done_items:
            raise HTTPException(status_code=400, detail="该任务没有可分析的字幕")
        url = done_items[0].url
    tracks = ai_service.fetch_subtitles(url, payload.langs, payload.auto, payload.max_lines)
    return SubtitleResult(
        tracks=tracks,
        notice=None if tracks else "未找到可用字幕，可先解析一个带字幕的视频或直接粘贴文本",
    )


@router.post("/summary", response_model=SummaryResult, dependencies=[Depends(membership_deps.require_member), Depends(security.rate_limit_heavy), Depends(membership_deps.check_summary_quota)])
def summary(payload: SummaryRequest) -> SummaryResult:
    if payload.url:
        _ = security.validate_media_url(payload.url)
    return ai_service.summarize(payload.url, payload.task_id, payload.text, payload.max_length)


@router.post("/translate", response_model=TranslateResult, dependencies=[Depends(membership_deps.require_member), Depends(security.rate_limit_heavy), Depends(membership_deps.require_vip)])
def translate(payload: TranslateRequest) -> TranslateResult:
    return ai_service.translate(payload.text, payload.target_lang, payload.source_lang)


@router.get("/cover", dependencies=[Depends(membership_deps.require_member)])
def cover(url: str) -> Response:
    """代理视频封面，规避部分平台的防盗链限制。"""
    _ = security.validate_media_url(url)
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    referer = (
        "https://www.bilibili.com/"
        if "bilibili" in host or "hdslb" in host
        else f"{parsed.scheme}://{host}/"
    )
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
        "Referer": referer,
    }
    is_bilibili = "bilibili" in host or "hdslb" in host
    use_proxy = is_bilibili and proxy_pool.is_enabled()
    proxy = proxy_pool.get_proxy() if use_proxy else ""
    try:
        client_kwargs = {"timeout": 10.0, "follow_redirects": True}
        if proxy:
            client_kwargs["proxy"] = proxy
        with httpx.Client(**client_kwargs) as client:
            upstream = client.get(url, headers=headers)
            _ = upstream.raise_for_status()
    except httpx.HTTPError as exc:
        if not use_proxy or not proxy:
            raise HTTPException(status_code=502, detail="封面加载失败") from exc
        proxy_pool.mark_bad(proxy)
        new_kwargs = {"timeout": 10.0, "follow_redirects": True, "proxy": proxy_pool.get_proxy()}
        try:
            with httpx.Client(**new_kwargs) as client:
                upstream = client.get(url, headers=headers)
                _ = upstream.raise_for_status()
        except httpx.HTTPError as retry_exc:
            raise HTTPException(status_code=502, detail="封面加载失败") from retry_exc

    content_type: str = str(upstream.headers.get("content-type") or "image/jpeg").split(";")[0].strip()
    if not content_type.startswith("image/"):
        raise HTTPException(status_code=502, detail="封面地址未返回图片")
    if len(upstream.content) > 5 * 1024 * 1024:
        raise HTTPException(status_code=502, detail="封面文件过大")
    return Response(
        content=upstream.content,
        media_type=content_type,
        headers={"Cache-Control": "public, max-age=3600"},
    )
