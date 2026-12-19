"""代理池客户端：从代理池 API 动态获取出口 IP，供 B 站链路复用。

仅负责「取代理 / 缓存 / 失败换新」，不修改 yt-dlp 等开源项目源码。
未启用、取代理失败或格式不符时返回空串，由调用方降级为直连。
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Any

import httpx

from ..config import settings

logger = logging.getLogger("whalesave.proxy_pool")

_lock = threading.Lock()
_cached_proxy = ""
_cached_at = 0.0


def is_enabled() -> bool:
    return settings.proxy_pool_enabled and bool(settings.proxy_pool_api_url.strip())


def _normalize(raw: str) -> str:
    value = str(raw or "").strip()
    if not value:
        return ""
    if value.startswith(("http://", "https://")):
        return value
    return f"http://{value}"


def _parse_response(response: httpx.Response) -> str:
    """兼容常见代理池返回格式：JSON proxy / JSON ip+port / 纯文本。"""
    data: Any = None
    try:
        data = response.json()
    except ValueError:
        data = None

    if isinstance(data, dict):
        proxy = _normalize(str(data.get("proxy") or ""))
        if proxy:
            return proxy
        ip = str(data.get("ip") or "").strip()
        port = data.get("port")
        if ip and port:
            return _normalize(f"{ip}:{port}")
        # 部分代理池把结果嵌在 data / result 字段里
        for key in ("data", "result"):
            nested = data.get(key)
            if isinstance(nested, dict):
                proxy = _normalize(str(nested.get("proxy") or ""))
                if proxy:
                    return proxy
                nested_ip = str(nested.get("ip") or "").strip()
                nested_port = nested.get("port")
                if nested_ip and nested_port:
                    return _normalize(f"{nested_ip}:{nested_port}")
    if data is None:
        return _normalize(response.text)
    return ""


def _fetch_proxy() -> str:
    headers: dict[str, str] = {}
    if settings.proxy_pool_api_key:
        headers["X-API-Key"] = settings.proxy_pool_api_key
    try:
        with httpx.Client(
            timeout=settings.proxy_pool_timeout_seconds,
            follow_redirects=True,
            trust_env=False,
        ) as client:
            response = client.get(settings.proxy_pool_api_url, headers=headers)
            response.raise_for_status()
        proxy = _parse_response(response)
        if not proxy:
            logger.warning("代理池返回内容无法解析出代理地址")
        return proxy
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("代理池请求失败，降级为直连：%s", type(exc).__name__)
        return ""


def get_proxy() -> str:
    """返回一个可用的代理地址（http://ip:port）；不可用时返回空串。"""
    global _cached_proxy, _cached_at
    if not is_enabled():
        return ""
    now = time.monotonic()
    with _lock:
        if _cached_proxy and (now - _cached_at) < settings.proxy_pool_ttl_seconds:
            return _cached_proxy
        proxy = _fetch_proxy()
        if proxy:
            _cached_proxy = proxy
            _cached_at = time.monotonic()
            logger.info("已从代理池获取出口代理")
        return proxy


def _bare_proxy(proxy: str) -> str:
    """把 http://ip:port 转成 ip:port，供代理池剔除接口使用。"""
    value = proxy.strip()
    for prefix in ("http://", "https://"):
        if value.startswith(prefix):
            return value[len(prefix):]
    return value


def _release_bad_proxy(proxy: str) -> None:
    """通知代理池删除坏代理；失败静默忽略，不阻塞主流程。"""
    delete_url = settings.proxy_pool_delete_url.strip()
    if not delete_url:
        return
    try:
        with httpx.Client(
            timeout=settings.proxy_pool_timeout_seconds,
            follow_redirects=True,
            trust_env=False,
        ) as client:
            client.get(delete_url, params={"proxy": _bare_proxy(proxy)})
        logger.info("已从代理池剔除失效代理")
    except httpx.HTTPError as exc:
        logger.warning("代理池剔除请求失败，忽略：%s", type(exc).__name__)


def mark_bad(proxy: str) -> None:
    """标记某个代理失效；清空缓存并在配置时通知代理池剔除。"""
    global _cached_proxy, _cached_at
    if not proxy:
        return
    with _lock:
        is_current = _cached_proxy == proxy
        if is_current:
            _cached_proxy = ""
            _cached_at = 0.0
    # 剔除请求放在锁外，避免阻塞其他任务的 get_proxy。
    if is_current:
        logger.info("代理失效，已清除缓存，下次将重新获取")
        _release_bad_proxy(proxy)
