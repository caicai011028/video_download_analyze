"""FastAPI 应用入口。"""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from .config import settings
from .features.membership import install as install_membership
from .features.membership.service import MembershipError
from .features.structured_summary import install as install_structured_summary
from .routes import router as api_router
from .services.task_service import task_service

logger = logging.getLogger("whalesave")


async def _periodic_cleanup() -> None:
    while True:
        await asyncio.sleep(settings.cleanup_interval_minutes * 60)
        try:
            removed = await asyncio.to_thread(task_service.cleanup_expired)
            if removed:
                logger.info("已清理 %s 个过期任务", removed)
        except Exception as exc:
            logger.error("周期清理失败: %s", type(exc).__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings.ensure_dirs()
    _ = task_service.cleanup_expired()
    if settings.access_password and settings.secret_key == "dev-only-secret-change-me":
        logger.warning("已启用访问密码但未设置 SECRET_KEY，请在生产环境配置随机密钥")
    cleanup_task = asyncio.create_task(_periodic_cleanup())
    logger.info("%s 服务已启动", settings.app_name)
    try:
        yield
    finally:
        _ = cleanup_task.cancel()
        try:
            await cleanup_task
        except asyncio.CancelledError:
            pass


app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)

if settings.cors_allow_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_allow_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )


@app.exception_handler(RequestValidationError)
async def validation_error_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(
        status_code=400,
        content={"detail": "请求参数无效", "errors": exc.errors()},
    )


@app.exception_handler(StarletteHTTPException)
async def http_error_handler(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail},
        headers=getattr(exc, "headers", None),
    )


@app.exception_handler(MembershipError)
async def membership_error_handler(_request: Request, exc: MembershipError) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": exc.detail})


@app.exception_handler(Exception)
async def unhandled_error_handler(_request: Request, exc: Exception) -> JSONResponse:
    logger.error("未处理异常: %s", type(exc).__name__)
    return JSONResponse(status_code=500, content={"detail": "服务内部错误"})


@app.get("/healthz", include_in_schema=False)
def healthz() -> dict[str, str]:
    return {"status": "ok"}


app.include_router(api_router)
install_structured_summary(app)
install_membership(app)

dist_dir = settings.base_dir / "frontend" / "dist"
static_dir = dist_dir if (dist_dir / "index.html").is_file() else settings.base_dir / "static"
static_dir.mkdir(parents=True, exist_ok=True)
app.mount("/", StaticFiles(directory=str(static_dir), html=True), name="static")
