"""结构化总结扩展注册入口。"""
from __future__ import annotations

from fastapi import FastAPI

from .learning_router import router as learning_router
from .router import router

_REGISTERED: set[int] = set()


def install(app: FastAPI) -> None:
    """只注册新路由，不修改既有业务路由。"""
    app_id = id(app)
    if app_id in _REGISTERED:
        return
    app.include_router(router)
    app.include_router(learning_router)
    _REGISTERED.add(app_id)
