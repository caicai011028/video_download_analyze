"""鉴权、SSRF 防护与简单限流。"""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import socket
import time
from collections import defaultdict, deque
from threading import Lock
from urllib.parse import urlparse

from fastapi import HTTPException, Request

from .config import settings

COOKIE_NAME = "whalesave_session"
SESSION_TTL_SECONDS = settings.session_ttl_days * 86400
BLOCKED_HOSTS = {
    "169.254.169.254",
    "100.100.100.200",
    "metadata.google.internal",
    "metadata.goog",
}


def _sign(payload: str) -> str:
    return hmac.new(settings.secret_key.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()


def create_session_token() -> str:
    issued = str(int(time.time()))
    return f"{issued}.{_sign(f'{settings.access_password}:{issued}')}"


def verify_session_token(token: str | None) -> bool:
    if not token:
        return False
    try:
        issued, signature = token.split(".", 1)
        timestamp = int(issued)
    except (ValueError, AttributeError):
        return False
    if abs(time.time() - timestamp) > SESSION_TTL_SECONDS:
        return False
    expected = _sign(f"{settings.access_password}:{issued}")
    return hmac.compare_digest(signature, expected)


def is_authenticated(request: Request) -> bool:
    if not settings.access_password:
        return True
    return verify_session_token(request.cookies.get(COOKIE_NAME))


def require_auth(request: Request) -> None:
    if not is_authenticated(request):
        raise HTTPException(
            status_code=401,
            detail="访问密码校验未通过",
            headers={"WWW-Authenticate": "Cookie"},
        )


def verify_password(password: str) -> bool:
    return bool(settings.access_password) and hmac.compare_digest(password, settings.access_password)


def client_ip(request: Request) -> str:
    if settings.trust_proxy:
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            return forwarded.split(",")[0].strip() or "unknown"
    return request.client.host if request.client else "unknown"


class SlidingWindowLimiter:
    """进程内滑动窗口限流，重启后计数清零。"""

    limit: int
    window: int
    _events: dict[str, deque[float]]
    _lock: Lock

    def __init__(self, limit: int, window: int = 60) -> None:
        self.limit = limit
        self.window = window
        self._events = defaultdict(deque)
        self._lock = Lock()

    def check(self, key: str) -> None:
        now = time.monotonic()
        with self._lock:
            events = self._events[key]
            while events and now - events[0] >= self.window:
                _ = events.popleft()
            if len(events) >= self.limit:
                raise HTTPException(status_code=429, detail="请求过于频繁，请稍后再试")
            events.append(now)


limiter = SlidingWindowLimiter(settings.rate_limit_per_minute)
heavy_limiter = SlidingWindowLimiter(settings.heavy_rate_limit_per_minute)


def rate_limit(request: Request) -> None:
    limiter.check(client_ip(request))


def rate_limit_heavy(request: Request) -> None:
    heavy_limiter.check(client_ip(request))


def _resolve_ips(host: str) -> list[str]:
    try:
        infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise HTTPException(status_code=400, detail="无法解析链接对应的主机") from exc
    return sorted({str(info[4][0]) for info in infos})


def validate_media_url(url: str) -> str:
    """只允许公网 http/https 链接，阻断内网与云元数据地址。"""
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise HTTPException(status_code=400, detail="仅支持 http/https 链接")
    host = parsed.hostname.lower().rstrip(".")
    if host in BLOCKED_HOSTS:
        raise HTTPException(status_code=400, detail="该主机地址不被允许")
    try:
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="链接端口无效") from exc
    if not settings.allow_local_urls and port not in {80, 443}:
        raise HTTPException(status_code=400, detail="仅支持标准 80/443 端口")
    if settings.allow_local_urls:
        return url

    def _is_forbidden(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
        return (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
        )

    try:
        if _is_forbidden(ipaddress.ip_address(host)):
            raise HTTPException(status_code=400, detail="不允许访问内网或本地地址")
    except ValueError:
        pass

    for raw_ip in _resolve_ips(host):
        try:
            ip = ipaddress.ip_address(raw_ip)
        except ValueError:
            continue
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
        ):
            raise HTTPException(status_code=400, detail="不允许访问内网或本地地址")
    return url
