"""抖音公开视频免 Cookie 解析：只调用平台公开接口，不发送 Cookie，不绕过验证。"""
from __future__ import annotations

import logging
import math
import re
from typing import Any
from urllib.parse import parse_qs, urljoin, urlparse

import httpx

from ..models import FormatOption, ProbeResult
from ..security import validate_media_url

logger = logging.getLogger("whalesave.douyin")

DIRECT_PREFIX = "douyin-direct:"
DETAIL_ENDPOINT = "https://api.amemv.com/aweme/v1/aweme/detail/"
ORIGINAL_PLAY_ENDPOINT = "https://aweme.snssdk.com/aweme/v1/play/"
MOBILE_UA = (
    "Mozilla/5.0 (Linux; Android 13; 2210132C Build/TKQ1.220829.002) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Mobile Safari/537.36"
)
DESKTOP_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36"
)
DETAIL_PARAMS = {
    "aid": "6383",
    "device_platform": "web",
    "version_code": "190500",
    "version_name": "19.5.0",
}
DETAIL_TIMEOUT_SECONDS = 20
REDIRECT_TIMEOUT_SECONDS = 10
MAX_REDIRECTS = 3
_MAX_FORMAT_OPTIONS = 12
_VIDEO_RE = re.compile(r"^https?://(?:www\.)?douyin\.com/video/(\d+)(?:[/?#]|$)")
_GEAR_HEIGHT_RE = re.compile(r"_(\d{3,4})(?:_|$)")
_ALLOWED_REDIRECT_HOSTS = ("douyinvod.com", "douyin.com", "snssdk.com", "amemv.com", "byteimg.com", "ixigua.com")


class DouyinUnavailable(Exception):
    """免 Cookie 路径不可用，可安全回退到用户 Cookie。"""


def _as_int(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and math.isfinite(value):
        return int(round(value))
    return None


def _allowed_host(host: str) -> bool:
    return any(host == suffix or host.endswith("." + suffix) for suffix in _ALLOWED_REDIRECT_HOSTS)


def extract_aweme_id(url: str) -> str | None:
    match = _VIDEO_RE.match(url.strip())
    if match:
        return match.group(1)
    parsed = urlparse(url.strip())
    host = (parsed.hostname or "").lower().rstrip(".")
    if host in {"douyin.com", "www.douyin.com"}:
        modal_id = parse_qs(parsed.query).get("modal_id", [None])[0]
        if modal_id and modal_id.isdigit():
            return modal_id
    return None


def _first_url(value: object) -> str | None:
    if isinstance(value, str) and value.startswith(("http://", "https://")):
        return value
    if not isinstance(value, dict):
        return None
    urls = value.get("url_list") or value.get("urlList") or []
    if isinstance(urls, list):
        for item in urls:
            if isinstance(item, str) and item.startswith(("http://", "https://")):
                return item
    return None


def _height_from_gear(gear: str) -> int | None:
    match = _GEAR_HEIGHT_RE.search(gear)
    return int(match.group(1)) if match else None


def _fetch_detail(aweme_id: str) -> dict[str, Any]:
    try:
        response = httpx.get(
            DETAIL_ENDPOINT,
            params={"aweme_id": aweme_id, **DETAIL_PARAMS},
            headers={"User-Agent": MOBILE_UA, "Accept": "application/json, text/plain, */*"},
            timeout=DETAIL_TIMEOUT_SECONDS,
        )
    except httpx.HTTPError as exc:
        raise DouyinUnavailable("详情请求失败") from exc
    if response.status_code != 200:
        raise DouyinUnavailable(f"详情请求返回 {response.status_code}")
    try:
        payload = response.json()
    except ValueError as exc:
        raise DouyinUnavailable("详情返回不是有效 JSON") from exc
    if not isinstance(payload, dict) or payload.get("status_code") != 0:
        raise DouyinUnavailable("详情接口未成功返回")
    detail = payload.get("aweme_detail")
    if not isinstance(detail, dict) or not detail:
        raise DouyinUnavailable("详情接口未返回作品信息")
    if str(detail.get("aweme_id") or "") != aweme_id:
        raise DouyinUnavailable("详情接口返回的作品 ID 不匹配")
    return detail


def _video_payload(detail: dict[str, Any]) -> dict[str, Any]:
    if detail.get("image_list") or detail.get("images") or detail.get("live_photo"):
        raise DouyinUnavailable("图集或实况暂不支持免 Cookie 解析")
    video = detail.get("video")
    if not isinstance(video, dict):
        raise DouyinUnavailable("作品不是可下载的视频")
    return video


def _bit_rate_list(video: dict[str, Any]) -> list[dict[str, Any]]:
    raw = video.get("bit_rate") or video.get("bitRateList") or []
    if not isinstance(raw, list):
        return []
    return [item for item in raw if isinstance(item, dict)]


def _pick_play_addr(video: dict[str, Any], index: int) -> dict[str, Any]:
    rates = _bit_rate_list(video)
    if 0 <= index < len(rates):
        play_addr = rates[index].get("play_addr")
        if isinstance(play_addr, dict):
            return play_addr
    main = video.get("play_addr")
    return main if isinstance(main, dict) else {}


def _format_options(aweme_id: str, video: dict[str, Any]) -> list[FormatOption]:
    options: list[FormatOption] = []
    for index, rate in enumerate(_bit_rate_list(video)[:_MAX_FORMAT_OPTIONS]):
        play_addr = rate.get("play_addr")
        if not _first_url(play_addr):
            continue
        gear = str(rate.get("gear_name") or "")
        height = _height_from_gear(gear) or _as_int((play_addr or {}).get("height")) or _as_int(video.get("height"))
        width = _as_int((play_addr or {}).get("width")) or _as_int(video.get("width"))
        options.append(
            FormatOption(
                format_id=f"{DIRECT_PREFIX}{aweme_id}:{index}",
                ext="mp4",
                resolution=f"{width}x{height}" if width and height else None,
                height=height,
                vcodec="h264",
                acodec="mp4a",
                filesize=_as_int((play_addr or {}).get("data_size")),
                note=gear or None,
            )
        )
    if not options:
        main = video.get("play_addr")
        if _first_url(main):
            height = _as_int((main or {}).get("height")) or _as_int(video.get("height"))
            width = _as_int((main or {}).get("width")) or _as_int(video.get("width"))
            options.append(
                FormatOption(
                    format_id=f"{DIRECT_PREFIX}{aweme_id}:0",
                    ext="mp4",
                    resolution=f"{width}x{height}" if width and height else None,
                    height=height,
                    vcodec="h264",
                    acodec="mp4a",
                )
            )
    return options


def _resolve_play_url(play_addr: dict[str, Any]) -> str:
    # 详情接口已为每个码率返回带签名的 url_list，优先使用，避免 ratio=default 强制跳到原画
    direct = _first_url(play_addr)
    if direct:
        _ = validate_media_url(direct)
        return direct
    uri = play_addr.get("uri")
    if not uri or not isinstance(uri, str):
        raise DouyinUnavailable("作品没有可用播放地址")
    current = ORIGINAL_PLAY_ENDPOINT
    params = {"video_id": uri, "ratio": "default", "line": "0"}
    try:
        with httpx.Client(
            follow_redirects=False,
            timeout=REDIRECT_TIMEOUT_SECONDS,
            headers={"User-Agent": DESKTOP_UA},
        ) as client:
            for _ in range(MAX_REDIRECTS + 1):
                host = (urlparse(current).hostname or "").lower().rstrip(".")
                if not _allowed_host(host):
                    raise DouyinUnavailable("播放地址跳转到非抖音地址")
                response = client.get(current, params=params)
                params = None
                location: str | None = response.headers.get("location")
                if not location:
                    if response.status_code >= 400:
                        raise DouyinUnavailable("播放地址不可用")
                    _ = validate_media_url(current)
                    return current
                current = urljoin(current, location)
    except httpx.HTTPError as exc:
        raise DouyinUnavailable("播放地址解析失败") from exc
    raise DouyinUnavailable("播放地址重定向次数过多")


def probe(url: str) -> ProbeResult | None:
    """尝试免 Cookie 解析公开单视频；不支持或失败时返回 None。"""
    aweme_id = extract_aweme_id(url)
    if not aweme_id:
        return None
    try:
        detail = _fetch_detail(aweme_id)
        video = _video_payload(detail)
        formats = _format_options(aweme_id, video)
        if not formats:
            raise DouyinUnavailable("未找到可播放格式")
    except DouyinUnavailable as exc:
        logger.info("抖音免 Cookie 解析不可用：%s", exc)
        return None
    duration = _as_int(detail.get("duration") or video.get("duration"))
    if duration and duration >= 1000:
        duration = int(round(duration / 1000))
    cover = (
        _first_url(video.get("origin_cover"))
        or _first_url(video.get("cover"))
        or _first_url(detail.get("cover"))
    )
    author = detail.get("author") if isinstance(detail.get("author"), dict) else {}
    return ProbeResult(
        id=str(detail.get("aweme_id") or aweme_id),
        title=str(detail.get("desc") or detail.get("item_title") or "未命名视频")[:200],
        thumbnail=cover,
        duration=duration,
        uploader=str(author.get("nickname") or "")[:200] or None,
        description=str(detail.get("desc") or "")[:1000],
        formats=formats,
    )


def resolve_direct_url(format_id: str) -> str | None:
    """把 douyin-direct 格式 ID 还原为经过校验的最终播放地址。"""
    if not format_id.startswith(DIRECT_PREFIX):
        return None
    parts = format_id[len(DIRECT_PREFIX):].split(":")
    aweme_id = parts[0] if parts else ""
    if not aweme_id.isdigit():
        return None
    index = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 0
    try:
        detail = _fetch_detail(aweme_id)
        video = _video_payload(detail)
        return _resolve_play_url(_pick_play_addr(video, index))
    except DouyinUnavailable as exc:
        logger.info("抖音直链还原失败：%s", exc)
        return None
