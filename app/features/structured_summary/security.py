"""结构化总结扩展的域名校验。"""
from __future__ import annotations

from urllib.parse import urlparse

from fastapi import HTTPException

from ... import security as core_security

_BILIBILI_HOSTS = {"bilibili.com", "b23.tv"}
_SUBTITLE_HOST_SUFFIXES = ("hdslb.com", "bilibili.com", "biliapi.net", "bilibiliapi.com")


def _is_subdomain(host: str, names: set[str]) -> bool:
    return any(host == name or host.endswith(f".{name}") for name in names)


def validate_bilibili_url(url: str) -> str:
    normalized = core_security.validate_media_url(url)
    host = (urlparse(normalized).hostname or "").lower().rstrip(".")
    if not _is_subdomain(host, _BILIBILI_HOSTS):
        raise HTTPException(status_code=400, detail="首期仅支持 B 站视频链接")
    return normalized


def validate_subtitle_url(url: str) -> str:
    raw = str(url or "").strip()
    if raw.startswith("//"):
        raw = f"https:{raw}"
    elif raw.startswith("/"):
        raw = f"https://api.bilibili.com{raw}"
    normalized = core_security.validate_media_url(raw)
    host = (urlparse(normalized).hostname or "").lower().rstrip(".")
    if not any(host == suffix or host.endswith(f".{suffix}") for suffix in _SUBTITLE_HOST_SUFFIXES):
        raise HTTPException(status_code=400, detail="字幕下载地址不在 B 站官方域名内")
    return normalized
