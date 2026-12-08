"""字幕分片总结、AI JSON 解析与本地结构化降级。"""
from __future__ import annotations

import json
import logging
import math
import re
from collections import Counter
from collections.abc import Callable
from typing import Any

import httpx
from fastapi import HTTPException

from ...config import settings
from .bilibili_subtitles import SubtitleSegment
from .config import config
from .models import SubtitleSource, SummaryChapter, SummaryHighlight, VideoSummaryResult
from .subtitle_source import get_subtitle_segments

logger = logging.getLogger("whalesave.structured_summary.service")

_TIMESTAMP_RE = re.compile(r"(?<!\d)(\d{1,2}:\d{2}(?::\d{2})?)(?!\d)")
_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "you", "are", "was", "were",
    "的", "了", "是", "在", "和", "我", "你", "他", "她", "我们", "一个", "就是", "这个", "那个",
}
_AI_SYSTEM_PROMPT = (
    "你是视频学习助手，只输出 JSON，不要输出解释文字。JSON 必须包含 summary、highlights、chapters 三个字段。"
    "summary 是 200 字以内的总体概述；highlights 是 3-8 条核心要点，每条包含 text 和 timestamp；"
    "chapters 是 3-10 个带 timestamp、seconds、title 的章节。时间戳格式为 HH:MM:SS 或 MM:SS。"
)
_CHUNK_SYSTEM_PROMPT = (
    "你是视频字幕分析助手。请用中文概括本片段的核心内容，列出 2-4 个关键点，"
    "并尽量保留原始时间戳（MM:SS 或 HH:MM:SS）。不要输出 JSON。"
)
_NO_AI_NOTICE = "未配置智能服务，已使用本地结构化降级结果；配置 OPENAI_API_KEY 后可获得更自然的总结。"
_AI_ERROR_NOTICE = "智能服务调用失败，已使用本地结构化降级结果，请检查 API 配置。"


def format_timestamp(seconds: float) -> str:
    total = max(0, int(seconds))
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def parse_timestamp(value: object) -> int | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return max(0, int(value))
    if value is None:
        return None
    text = str(value).strip()
    match = _TIMESTAMP_RE.search(text)
    candidate = match.group(1) if match else text
    parts = candidate.replace(",", ".").split(":")
    try:
        if len(parts) == 3:
            seconds = int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
        elif len(parts) == 2:
            seconds = int(parts[0]) * 60 + float(parts[1])
        else:
            return None
    except (TypeError, ValueError):
        return None
    return int(seconds) if seconds > 0 else (0 if match else None)


def _first_seconds(*values: object) -> int | None:
    for value in values:
        seconds = parse_timestamp(value)
        if seconds is not None:
            return seconds
    return None


def _render_chunk(chunk: list[SubtitleSegment], max_chars: int) -> str:
    lines = [f"[{format_timestamp(segment.start)}] {segment.text}" for segment in chunk]
    if sum(len(line) + 1 for line in lines) <= max_chars:
        return "\n".join(lines)
    marker = "\n…\n"
    budget = max(0, max_chars - len(marker))
    head_budget = int(budget * 0.6)
    tail_budget = budget - head_budget
    head: list[str] = []
    tail: list[str] = []
    used = 0
    for line in lines:
        if used + len(line) + 1 > head_budget:
            break
        head.append(line)
        used += len(line) + 1
    used = 0
    for line in reversed(lines):
        if used + len(line) + 1 > tail_budget:
            break
        tail.insert(0, line)
        used += len(line) + 1
    return "\n".join(head) + marker + "\n".join(tail)


def split_segments(segments: list[SubtitleSegment]) -> list[list[SubtitleSegment]]:
    chunk_chars = max(1000, config.chunk_chars)
    chunks: list[list[SubtitleSegment]] = []
    current: list[SubtitleSegment] = []
    current_chars = 0
    for segment in segments:
        line_chars = len(format_timestamp(segment.start)) + len(segment.text) + 4
        if current and current_chars + line_chars > chunk_chars:
            chunks.append(current)
            current = []
            current_chars = 0
        current.append(segment)
        current_chars += line_chars
    if current:
        chunks.append(current)
    max_chunks = max(1, config.max_chunks)
    if len(chunks) <= max_chunks:
        return chunks
    group_size = math.ceil(len(chunks) / max_chunks)
    return [
        [segment for chunk in chunks[index:index + group_size] for segment in chunk]
        for index in range(0, len(chunks), group_size)
    ]


def _call_ai(system_prompt: str, user_prompt: str, max_tokens: int, max_prompt_chars: int) -> str:
    response = httpx.post(
        f"{settings.ai_base_url}/chat/completions",
        headers={
            "Authorization": f"Bearer {settings.ai_api_key}",
            "Content-Type": "application/json",
        },
        json={
            "model": settings.ai_model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt[:max_prompt_chars]},
            ],
            "temperature": 0.3,
            "max_tokens": max_tokens,
        },
        timeout=60,
    )
    response.raise_for_status()
    return str(response.json()["choices"][0]["message"]["content"]).strip()


def parse_structured_response(content: str, subtitle_source: SubtitleSource) -> VideoSummaryResult:
    raw = str(content or "").strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.IGNORECASE)
        raw = re.sub(r"\s*```$", "", raw)
    start = raw.find("{")
    end = raw.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("AI 未返回 JSON 结果")
    data = json.loads(raw[start:end + 1])
    if not isinstance(data, dict):
        raise ValueError("AI 返回的 JSON 格式不正确")
    summary = str(data.get("summary") or "").strip()
    if not summary:
        raise ValueError("AI 返回结果缺少 summary")

    highlights: list[SummaryHighlight] = []
    for item in list(data.get("highlights") or [])[:10]:
        if isinstance(item, str):
            text = item.strip()
            seconds = _first_seconds(text)
        elif isinstance(item, dict):
            text = str(item.get("text") or "").strip()
            seconds = _first_seconds(item.get("seconds"), item.get("timestamp"), text)
        else:
            continue
        if not text:
            continue
        highlights.append(
            SummaryHighlight(
                text=text[:200],
                timestamp=format_timestamp(seconds) if seconds is not None else None,
                seconds=seconds,
            )
        )

    chapters: list[SummaryChapter] = []
    for item in list(data.get("chapters") or [])[:12]:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        seconds = _first_seconds(item.get("seconds"), item.get("timestamp"), title)
        if not title or seconds is None:
            continue
        chapters.append(
            SummaryChapter(timestamp=format_timestamp(seconds), seconds=seconds, title=title[:80])
        )
    if not chapters:
        raise ValueError("AI 返回结果缺少 chapters")
    return VideoSummaryResult(
        source="ai",
        summary=summary,
        highlights=highlights,
        chapters=chapters,
        subtitle_source=subtitle_source,
    )


def local_structured_summary(
    segments: list[SubtitleSegment], max_length: int, subtitle_source: SubtitleSource, notice: str
) -> VideoSummaryResult:
    if not segments:
        return VideoSummaryResult(source="local", summary="内容过少，无法生成总结。", notice=notice)
    joined = " ".join(segment.text for segment in segments)
    words = re.findall(r"[\u4e00-\u9fff]{2,}|[A-Za-z]{3,}", joined.lower())
    frequent = [word for word, _ in Counter(words).most_common(14) if word not in _STOPWORDS]
    ranked = sorted(
        enumerate(segments),
        key=lambda pair: (sum(word in pair[1].text for word in frequent), len(pair[1].text)),
        reverse=True,
    )
    summary_segments = [segment for _, segment in sorted(ranked[:3], key=lambda pair: pair[1].start)]
    summary = "。".join(segment.text.strip() for segment in summary_segments) or segments[0].text
    highlights = [
        SummaryHighlight(
            text=segment.text[:200],
            timestamp=format_timestamp(segment.start),
            seconds=int(segment.start),
        )
        for _, segment in sorted(ranked[:6], key=lambda pair: pair[1].start)
    ]

    chapter_count = min(8, max(3, math.ceil(len(segments) / 20)))
    first = segments[0].start
    last = segments[-1].start
    if last <= first:
        last = first + chapter_count
    chapters: list[SummaryChapter] = []
    for index in range(chapter_count):
        window_start = first + (last - first) * index / chapter_count
        window_end = first + (last - first) * (index + 1) / chapter_count
        group = [segment for segment in segments if window_start <= segment.start < window_end]
        if not group:
            group = [min(segments, key=lambda segment: abs(segment.start - window_start))]
        group_words = re.findall(
            r"[\u4e00-\u9fff]{2,}|[A-Za-z]{3,}",
            " ".join(segment.text for segment in group).lower(),
        )
        top_words = [word for word, _ in Counter(group_words).most_common(3) if word not in _STOPWORDS]
        title = "/".join(top_words) or group[0].text[:18] or f"第 {index + 1} 段"
        chapters.append(
            SummaryChapter(
                timestamp=format_timestamp(group[0].start),
                seconds=int(group[0].start),
                title=title[:40],
            )
        )
    return VideoSummaryResult(
        source="local",
        summary=summary[:max_length],
        highlights=highlights,
        chapters=chapters,
        notice=notice,
        subtitle_source=subtitle_source,
    )


def summarize_segments(
    segments: list[SubtitleSegment],
    subtitle_source: SubtitleSource,
    subtitle_notice: str | None,
    max_length: int,
    on_progress: Callable[[float, str], None] | None = None,
) -> VideoSummaryResult:
    if on_progress:
        on_progress(15, "字幕内容已获取")
    chunks = split_segments(segments)
    if on_progress:
        on_progress(30, f"字幕已整理为 {len(chunks)} 个片段")
    if not settings.ai_api_key:
        notice = "；".join(filter(None, [subtitle_notice, _NO_AI_NOTICE])) or None
        return local_structured_summary(segments, max_length, subtitle_source, notice or "")

    prompt_limit = max(12000, config.chunk_chars * 4)
    try:
        if len(chunks) == 1:
            payload = _render_chunk(chunks[0], prompt_limit)
            content = _call_ai(
                _AI_SYSTEM_PROMPT,
                f"请根据以下带时间戳字幕生成中文结构化总结，控制在 {max_length} 字以内：\n{payload}",
                max_tokens=1800,
                max_prompt_chars=prompt_limit,
            )
            result = parse_structured_response(content, subtitle_source)
        else:
            partials: list[str] = []
            for index, chunk in enumerate(chunks, start=1):
                payload = _render_chunk(chunk, prompt_limit)
                partial = _call_ai(
                    _CHUNK_SYSTEM_PROMPT,
                    f"以下是视频字幕片段，请概括：\n{payload}",
                    max_tokens=700,
                    max_prompt_chars=prompt_limit,
                )
                partials.append(f"片段 {index} 始于 {format_timestamp(chunk[0].start)}：\n{partial}")
                if on_progress:
                    on_progress(30 + int(45 * index / len(chunks)), f"正在提炼第 {index}/{len(chunks)} 段")
            content = _call_ai(
                _AI_SYSTEM_PROMPT,
                f"请根据以下分段概括生成中文结构化视频总结，控制在 {max_length} 字以内：\n"
                + "\n\n".join(partials),
                max_tokens=1800,
                max_prompt_chars=prompt_limit,
            )
            result = parse_structured_response(content, subtitle_source)
        result.summary = result.summary[: max_length * 2]
        result.highlights = result.highlights[:8]
        result.chapters = result.chapters[:10]
        if subtitle_notice:
            result.notice = "；".join(filter(None, [subtitle_notice, result.notice]))
        if on_progress:
            on_progress(85, "结构化总结已生成")
        return result
    except Exception:
        logger.exception("structured summary AI failed")
        notice = "；".join(filter(None, [subtitle_notice, _AI_ERROR_NOTICE])) or None
        return local_structured_summary(segments, max_length, subtitle_source, notice or "")


def summarize_structured(
    url: str | None,
    download_task_id: str | None,
    max_length: int,
    on_progress: Callable[[float, str], None] | None = None,
) -> tuple[VideoSummaryResult, str | None]:
    segments, subtitle_source, subtitle_notice = get_subtitle_segments(url, download_task_id)
    result = summarize_segments(segments, subtitle_source, subtitle_notice, max_length, on_progress)
    return result, url
