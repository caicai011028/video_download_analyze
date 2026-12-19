"""匿名调用 B 站接口，直接读取创作者上传字幕。"""
from __future__ import annotations

import html
import logging
import re
from dataclasses import dataclass
from typing import Any

import httpx

from ...services import proxy_pool
from ...services.ytdlp_service import validate_cookie_content
from .config import config
from .security import validate_bilibili_url, validate_subtitle_url

logger = logging.getLogger("whalesave.structured_summary.bilibili")

_VIEW_API = "https://api.bilibili.com/x/web-interface/view"
_PLAYER_API = "https://api.bilibili.com/x/player/v2"
_DM_VIEW_API = "https://api.bilibili.com/x/v2/dm/view"
_BV_RE = re.compile(r"BV[0-9A-Za-z]{10}")
_AV_RE = re.compile(r"(?:^|/|\?|=)av(\d+)", re.IGNORECASE)
_TAG_RE = re.compile(r"<[^>]+>")
# 字幕语言偏好：中文（简体/繁体）严格优先，英文及其它语言排在后面。
# 用户要求“字幕 / 转录文本”默认中文，因此非中文仅在无中文轨道时作为兜底。
_PREFERRED_LANKS = (
    "zh-hans", "zh-hant", "zh-cn", "zh-tw", "zh-hk", "zh", "yue",
    "en-us", "en",
)


class BilibiliSubtitleError(Exception):
    """B 站字幕接口基础异常。"""


class LoginRequiredSubtitle(BilibiliSubtitleError):
    """字幕需要登录才能读取。"""


class NoCreatorSubtitle(BilibiliSubtitleError):
    """没有创作者上传字幕，只有 AI 字幕或没有字幕。"""


@dataclass(frozen=True)
class SubtitleSegment:
    start: float
    end: float
    text: str


def _headers(referer: str = "https://www.bilibili.com/") -> dict[str, str]:
    return {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
        ),
        "Referer": referer,
        "Accept": "application/json, text/plain, */*",
    }


def _cookie_header(content: str | None) -> dict[str, str]:
    normalized = validate_cookie_content(content, ".bilibili.com")
    if not normalized:
        return {}
    pairs: list[str] = []
    for line in normalized.splitlines():
        if line.startswith("#HttpOnly_"):
            line = line[len("#HttpOnly_"):]
        if not line or line.startswith("#") or "\t" not in line:
            continue
        fields = line.split("\t")
        if len(fields) >= 7 and fields[5]:
            pairs.append(f"{fields[5]}={fields[6]}")
    return {"Cookie": "; ".join(pairs)} if pairs else {}


def _new_client(headers: dict[str, str], proxy: str) -> httpx.Client:
    """构造 httpx 客户端；仅在代理池启用时注入代理。"""
    kwargs: dict[str, Any] = {
        "headers": headers,
        "follow_redirects": True,
        "timeout": config.api_timeout_seconds,
    }
    if proxy:
        kwargs["proxy"] = proxy
    return httpx.Client(**kwargs)


def _run_subtitle_request(operation, *, headers: dict[str, str], client: httpx.Client | None = None):
    """执行字幕读取；走代理池时若失败则换新代理重试一次。

    operation(client) 成功返回结果，失败抛 BilibiliSubtitleError/httpx.HTTPError。
    - 调用方自带 client：单次执行，不接管其生命周期，行为与改造前一致。
    - 代理池未启用：单次直连执行，行为与改造前一致。
    - 代理池启用：失败后标记代理失效并换新 IP 重试一次。
    """
    if client is not None:
        return operation(client)

    if not proxy_pool.is_enabled():
        active = _new_client(headers, "")
        try:
            return operation(active)
        finally:
            active.close()

    proxy = proxy_pool.get_proxy()
    try:
        active = _new_client(headers, proxy)
        try:
            return operation(active)
        finally:
            active.close()
    except (BilibiliSubtitleError, httpx.HTTPError):
        proxy_pool.mark_bad(proxy)
        new_proxy = proxy_pool.get_proxy()
        active = _new_client(headers, new_proxy)
        try:
            return operation(active)
        finally:
            active.close()


def _canonical_url(url: str, client: httpx.Client) -> str:
    parsed = httpx.URL(url)
    if (parsed.host or "").lower().endswith("b23.tv"):
        response = client.get(url, follow_redirects=True, timeout=config.api_timeout_seconds)
        response.raise_for_status()
        return str(response.url)
    return url


def extract_video_id(url: str) -> dict[str, str]:
    bv_match = _BV_RE.search(url)
    if bv_match:
        return {"bvid": bv_match.group(0)}
    av_match = _AV_RE.search(url)
    if av_match:
        return {"aid": av_match.group(1)}
    raise BilibiliSubtitleError("无法从链接中解析 BV 号或 av 号")


def _request_json(client: httpx.Client, url: str, params: dict[str, Any]) -> dict[str, Any]:
    try:
        response = client.get(
            url,
            params=params,
            headers=_headers(),
            timeout=config.api_timeout_seconds,
        )
        response.raise_for_status()
        data = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise BilibiliSubtitleError(f"B 站接口请求失败：{type(exc).__name__}") from exc
    if not isinstance(data, dict):
        raise BilibiliSubtitleError("B 站接口返回格式不正确")
    if data.get("code") not in (0, None):
        raise BilibiliSubtitleError(f"B 站接口返回错误：{data.get('code')}")
    return data


def _fetch_video_meta(client: httpx.Client, video_id: dict[str, str]) -> dict[str, Any]:
    data = _request_json(client, _VIEW_API, video_id)
    payload = data.get("data")
    return payload if isinstance(payload, dict) else {}


def _fetch_cid(client: httpx.Client, video_id: dict[str, str]) -> int:
    cid = _fetch_video_meta(client, video_id).get("cid")
    if not isinstance(cid, int) or cid <= 0:
        raise BilibiliSubtitleError("未获取到视频 cid")
    return cid


def _is_creator_subtitle(item: dict[str, Any]) -> bool:
    lan = str(item.get("lan") or "").lower()
    return bool(lan) and not lan.startswith("ai-")


def _language_sort_key(lan: str) -> tuple[int, int]:
    """返回 (语言组, 组内偏好)：中文组(0) 严格优先于英文组(1)与其它组(2)。"""
    lowered = lan.lower()
    # 中文（简体/繁体/粤语）统一归入 0 组，组内再按偏好细分。
    if "zh" in lowered or "yue" in lowered:
        for index, preferred in enumerate(_PREFERRED_LANKS):
            if lowered == preferred:
                return 0, index
        return 0, len(_PREFERRED_LANKS)
    if lowered.startswith("en"):
        return 1, 0
    return 2, 0


def _language_rank(item: dict[str, Any]) -> tuple[int, int]:
    return _language_sort_key(str(item.get("lan") or ""))


def _fetch_all_subtitle_items(
    client: httpx.Client, video_id: dict[str, str], cid: int
) -> list[dict[str, Any]]:
    params = {**video_id, "cid": cid}
    data = _request_json(client, _PLAYER_API, params)
    payload = data.get("data") or {}
    subtitle = payload.get("subtitle") or {}
    if payload.get("need_login_subtitle") or subtitle.get("need_login_subtitle"):
        raise LoginRequiredSubtitle("字幕需要登录才能读取")
    return [item for item in (subtitle.get("subtitles") or []) if isinstance(item, dict)]


def _fetch_subtitle_list(
    client: httpx.Client, video_id: dict[str, str], cid: int
) -> list[dict[str, Any]]:
    items = _fetch_all_subtitle_items(client, video_id, cid)
    creators = [item for item in items if _is_creator_subtitle(item)]
    if not creators:
        raise NoCreatorSubtitle("没有创作者上传字幕")
    return sorted(creators, key=_language_rank)


def _ai_language_rank(item: dict[str, Any]) -> tuple[int, int]:
    lan = str(item.get("lan") or "").lower()
    if lan.startswith("ai-"):
        lan = lan[3:]
    return _language_sort_key(lan)


def _fetch_subtitle_body(client: httpx.Client, subtitle_url: str, referer: str) -> list[SubtitleSegment]:
    normalized = validate_subtitle_url(subtitle_url)
    response = client.get(
        normalized,
        headers=_headers(referer),
        timeout=config.api_timeout_seconds,
    )
    try:
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        raise BilibiliSubtitleError(
            f"字幕文件请求失败：HTTP {exc.response.status_code}"
        ) from exc
    if len(response.content) > config.max_subtitle_bytes:
        raise BilibiliSubtitleError("字幕文件过大")
    payload = response.json()
    body = payload.get("body") if isinstance(payload, dict) else None
    if not isinstance(body, list):
        raise BilibiliSubtitleError("字幕内容格式不正确")

    segments: list[SubtitleSegment] = []
    previous = ""
    for row in body:
        if not isinstance(row, dict):
            continue
        text = html.unescape(_TAG_RE.sub("", str(row.get("content") or ""))).strip()
        if not text or text == previous:
            continue
        try:
            start = float(row.get("from") or 0)
            end = float(row.get("to") or start)
        except (TypeError, ValueError):
            continue
        segments.append(SubtitleSegment(start=start, end=end, text=text))
        previous = text
    if not segments:
        raise BilibiliSubtitleError("字幕内容为空")
    return segments


def fetch_creator_subtitles(
    url: str,
    client: httpx.Client | None = None,
    cookie_content: str | None = None,
) -> list[SubtitleSegment]:
    """读取创作者上传字幕；可携带用户 Cookie，调用方负责在失败时回退。"""
    normalized = validate_bilibili_url(url)

    def operation(active: httpx.Client) -> list[SubtitleSegment]:
        canonical = _canonical_url(normalized, active)
        video_id = extract_video_id(canonical)
        cid = _fetch_cid(active, video_id)
        subtitles = _fetch_subtitle_list(active, video_id, cid)
        selected = subtitles[0]
        raw_url = str(selected.get("subtitle_url") or "")
        if not raw_url:
            raise BilibiliSubtitleError("字幕地址为空")
        segments = _fetch_subtitle_body(active, raw_url, canonical)
        logger.info(
            "bilibili direct subtitles loaded: language=%s segments=%s",
            selected.get("lan"),
            len(segments),
        )
        return segments

    return _run_subtitle_request(
        operation,
        headers=_cookie_header(cookie_content),
        client=client,
    )


def fetch_anonymous_ai_subtitle_track(
    url: str,
    client: httpx.Client | None = None,
) -> tuple[str, list[SubtitleSegment]]:
    """匿名读取 B 站公开 AI 字幕，返回（语言标签，字幕片段）。"""
    normalized = validate_bilibili_url(url)

    def operation(active: httpx.Client) -> tuple[str, list[SubtitleSegment]]:
        canonical = _canonical_url(normalized, active)
        video_id = extract_video_id(canonical)
        meta = _fetch_video_meta(active, video_id)
        aid = meta.get("aid")
        cid = meta.get("cid")
        if not isinstance(aid, int) or aid <= 0:
            raise BilibiliSubtitleError("未获取到视频 aid")
        if not isinstance(cid, int) or cid <= 0:
            raise BilibiliSubtitleError("未获取到视频 cid")
        data = _request_json(
            active,
            _DM_VIEW_API,
            {"aid": aid, "oid": cid, "type": 1},
        )
        payload = data.get("data") or {}
        subtitle = payload.get("subtitle") or {}
        items = [
            item for item in (subtitle.get("subtitles") or [])
            if isinstance(item, dict)
            and str(item.get("lan") or "").lower().startswith("ai-")
        ]
        if not items:
            raise NoCreatorSubtitle("没有可读取的 AI 字幕轨道")
        selected = sorted(items, key=_ai_language_rank)[0]
        raw_url = str(selected.get("subtitle_url") or "")
        if not raw_url:
            raise BilibiliSubtitleError("AI 字幕地址为空")
        segments = _fetch_subtitle_body(active, raw_url, canonical)
        language = str(selected.get("lan") or "ai-zh")
        logger.info(
            "bilibili anonymous ai subtitles loaded: language=%s segments=%s",
            language,
            len(segments),
        )
        return language, segments

    return _run_subtitle_request(operation, headers=_headers(), client=client)


def fetch_anonymous_ai_subtitles(
    url: str,
    client: httpx.Client | None = None,
) -> list[SubtitleSegment]:
    """匿名读取 B 站公开字幕轨道中的 AI 字幕，不读取弹幕内容。"""
    return fetch_anonymous_ai_subtitle_track(url, client)[1]


def fetch_ai_subtitles(
    url: str,
    client: httpx.Client | None = None,
    cookie_content: str | None = None,
) -> list[SubtitleSegment]:
    """读取 B站 AI 字幕；仅应在用户明确提供 Cookie 时作为兜底调用。"""
    normalized = validate_bilibili_url(url)

    def operation(active: httpx.Client) -> list[SubtitleSegment]:
        canonical = _canonical_url(normalized, active)
        video_id = extract_video_id(canonical)
        cid = _fetch_cid(active, video_id)
        items = _fetch_all_subtitle_items(active, video_id, cid)
        ai_items = [
            item for item in items
            if str(item.get("lan") or "").lower().startswith("ai-")
        ]
        if not ai_items:
            raise NoCreatorSubtitle("没有 AI 字幕")
        selected = sorted(ai_items, key=_ai_language_rank)[0]
        raw_url = str(selected.get("subtitle_url") or "")
        if not raw_url:
            raise BilibiliSubtitleError("AI 字幕地址为空")
        segments = _fetch_subtitle_body(active, raw_url, canonical)
        logger.info(
            "bilibili ai subtitles loaded: language=%s segments=%s",
            selected.get("lan"),
            len(segments),
        )
        return segments

    return _run_subtitle_request(
        operation,
        headers=_cookie_header(cookie_content),
        client=client,
    )
