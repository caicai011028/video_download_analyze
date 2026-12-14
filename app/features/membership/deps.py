"""会员权益依赖：可选登录用户、VIP 门禁、每日总结配额。"""
from __future__ import annotations

from fastapi import Depends, HTTPException, Request

from ... import security as core_security
from .config import config
from .service import (
    User,
    consume_download_quota,
    consume_learning_quota,
    consume_summary_quota,
    decode_access_token,
)

TOKEN_COOKIE = "whalesave_token"


def get_current_user(request: Request) -> User | None:
    """从 HttpOnly Cookie 读取 JWT；无效或过期返回 None，不阻断站点访问。"""
    token = request.cookies.get(TOKEN_COOKIE)
    if not token:
        return None
    return decode_access_token(token)


def require_member(user: User | None = Depends(get_current_user)) -> User:
    """会员账号门禁：未登录返回 401。"""
    if user is None:
        raise HTTPException(status_code=401, detail="请先登录会员账号")
    return user


def require_vip(user: User | None = Depends(get_current_user)) -> User:
    """Pro 权益门禁：未登录或未开通会员返回 403。"""
    if user is None:
        raise HTTPException(status_code=403, detail="请先登录并升级为 Pro 会员")
    if not user.is_vip:
        raise HTTPException(status_code=403, detail="该权益需 Pro 会员，请先升级")
    return user


def user_key(request: Request, user: User | None = Depends(get_current_user)) -> str:
    """配额计数键：登录用户按 ID，未登录按 IP。"""
    if user is not None:
        return f"user:{user.id}"
    return f"ip:{core_security.client_ip(request)}"


def check_summary_quota(
    request: Request,
    key: str = Depends(user_key),
    user: User | None = Depends(get_current_user),
) -> User | None:
    """总结生成门禁：VIP 无限；免费用户按自然日限额，超额返回 429。"""
    if user is not None and user.is_vip:
        return user
    allowed, remaining = consume_summary_quota(key, config.free_daily_summary_limit)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail=f"免费用户每日最多 {config.free_daily_summary_limit} 次 AI 总结，升级 Pro 可无限使用",
        )
    return user


def check_learning_quota(
    key: str = Depends(user_key),
    user: User | None = Depends(get_current_user),
) -> User | None:
    """视频学习分析门禁：VIP 无限；免费用户按自然日限额，超额返回 429。"""
    if user is not None and user.is_vip:
        return user
    allowed, _remaining = consume_learning_quota(key, config.free_daily_learning_limit)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail=f"免费用户每日最多 {config.free_daily_learning_limit} 次视频学习分析，升级 Pro 可无限使用",
        )
    return user


def check_download_quota(
    key: str = Depends(user_key),
    user: User | None = Depends(get_current_user),
) -> User | None:
    """基础下载门禁：VIP 无限；免费用户按自然日限额，超额返回 429。"""
    if user is not None and user.is_vip:
        return user
    allowed, _remaining = consume_download_quota(key, config.free_daily_download_limit)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail=f"免费用户每日最多 {config.free_daily_download_limit} 次下载，升级 Pro 可无限使用",
        )
    return user
