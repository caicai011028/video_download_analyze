"""会员扩展注册入口。"""
from __future__ import annotations

from fastapi import FastAPI

from . import db
from .router import router

_REGISTERED: set[int] = set()


def install(app: FastAPI) -> None:
    """注册会员路由并初始化 SQLite 表，不修改既有业务路由。"""
    app_id = id(app)
    if app_id in _REGISTERED:
        return
    db.init_db()
    app.include_router(router)
    _REGISTERED.add(app_id)
