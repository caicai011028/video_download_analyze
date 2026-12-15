"""字幕提取、总结与翻译：优先智能服务，失败时本地降级。"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import uuid
from collections import Counter
from pathlib import Path

import httpx
from fastapi import HTTPException

from .. import security
from ..config import settings
from ..features.structured_summary.bilibili_subtitles import (
    BilibiliSubtitleError,
    fetch_anonymous_ai_subtitle_track,
)
from ..models import SubtitleTrack, SummaryResult, TranslateResult
from . import ytdlp_service
from .task_service import task_service

_TAG_RE = re.compile(r"<[^>]+>")
_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "you", "are", "was", "were",
    "的", "了", "是", "在", "和", "我", "你", "他", "她", "我们", "一个", "就是", "这个", "那个",
}
_LOCAL_SUMMARY_NOTICE = "未配置智能服务，已使用本地抽取式摘要；配置 OPENAI_API_KEY 后可获得更自然的总结。"
_LOCAL_TRANSLATE_NOTICE = "未配置翻译服务，当前返回原文对照；配置 OPENAI_API_KEY 后可获得真实翻译。"
_AI_ERROR_NOTICE = "智能服务调用失败，已使用本地降级结果，请检查 API 配置。"


def _clean_lines(text: str) -> list[str]:
    cleaned: list[str] = []
    for raw in text.splitlines():
        line = _TAG_RE.sub("", raw).strip()
        if not line or line.isdigit() or "-->" in line:
            continue
        if line.startswith("WEBVTT") or line.startswith("NOTE") or line.lower().startswith("kind:"):
            continue
        if cleaned and line == cleaned[-1]:
            continue
        cleaned.append(line)
    return cleaned


def parse_subtitle_file(path: Path, max_lines: int = 80) -> list[str]:
    return _clean_lines(path.read_text(encoding="utf-8", errors="replace"))[:max_lines]


def _bilibili_ai_tracks(url: str, max_lines: int) -> list[SubtitleTrack]:
    """yt-dlp 无字幕时对 B 站链接回退到公开 AI 字幕。"""
    try:
        language, segments = fetch_anonymous_ai_subtitle_track(url)
    except (BilibiliSubtitleError, HTTPException, httpx.HTTPError, OSError, ValueError):
        return []
    lines = [segment.text for segment in segments[:max_lines]]
    if not lines:
        return []
    return [SubtitleTrack(language=language, auto_generated=True, lines=lines)]


def fetch_subtitles(url: str, langs: list[str], auto: bool, max_lines: int = 80) -> list[SubtitleTrack]:
    workdir = settings.tmp_dir / f"subs_{uuid.uuid4().hex}"
    workdir.mkdir(parents=True, exist_ok=True)
    command = [
        sys.executable, "-m", "yt_dlp", "--skip-download", "--no-warnings",
        "--write-subs", "--sub-format", "vtt",
        "--sub-langs", ",".join(langs) if langs else "all",
        "-o", str(workdir / "%(id)s.%(ext)s"),
    ]
    if auto:
        command.append("--write-auto-subs")
    command.append(url)

    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=settings.probe_timeout_seconds,
            check=False,
        )
        if completed.returncode != 0:
            return _bilibili_ai_tracks(url, max_lines)

        tracks: dict[str, SubtitleTrack] = {}
        files = sorted([*workdir.glob("*.vtt"), *workdir.glob("*.srt")])
        for file_path in files:
            parts = file_path.stem.split(".")
            language = parts[1] if len(parts) > 1 else parts[0]
            auto_generated = "auto" in file_path.stem.lower()
            if language.endswith("-auto"):
                language = language[:-5]
                auto_generated = True
            lines = parse_subtitle_file(file_path, max_lines)
            if not lines:
                continue
            existing = tracks.get(language)
            if existing is None or (existing.auto_generated and not auto_generated):
                tracks[language] = SubtitleTrack(
                    language=language, auto_generated=auto_generated, lines=lines
                )
        result = sorted(tracks.values(), key=lambda item: item.language)
        return result or _bilibili_ai_tracks(url, max_lines)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def resolve_source(url: str | None, task_id: str | None, text: str | None) -> str:
    if text and text.strip():
        return text.strip()
    if task_id:
        view = task_service.get(task_id)
        if view is None:
            raise HTTPException(status_code=404, detail="任务不存在")
        done_items = [item for item in view.items if item.status == "done"]
        if not done_items:
            raise HTTPException(status_code=400, detail="该任务没有可分析的视频")
        url = done_items[0].url
    if not url:
        raise HTTPException(status_code=400, detail="需要提供链接、任务或文本")
    _ = security.validate_media_url(url)
    tracks = fetch_subtitles(url, ["zh", "zh-Hans", "zh-CN", "en"], True, 200)
    if tracks:
        return "\n".join(tracks[0].lines)
    return ytdlp_service.probe(url).description


def _call_ai(system_prompt: str, user_prompt: str, max_tokens: int) -> str:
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
                {"role": "user", "content": user_prompt[:12000]},
            ],
            "temperature": 0.3,
            "max_tokens": max_tokens,
        },
        timeout=60,
    )
    response.raise_for_status()
    return str(response.json()["choices"][0]["message"]["content"]).strip()


def _local_summary(text: str, max_length: int, notice: str = _LOCAL_SUMMARY_NOTICE) -> SummaryResult:
    lines = _clean_lines(text)
    if not lines:
        return SummaryResult(source="local", summary="内容过少，无法生成摘要。", notice=notice)
    joined = " ".join(lines)
    sentences = [item.strip() for item in re.split(r"[。！？!?\n]", joined) if len(item.strip()) >= 8]
    if not sentences:
        sentences = lines
    words = re.findall(r"[\u4e00-\u9fff]{2,}|[A-Za-z]{3,}", joined.lower())
    frequent = {word for word, _ in Counter(words).most_common(12) if word not in _STOPWORDS}
    ranked = sorted(sentences, key=lambda item: (sum(word in item for word in frequent), len(item)), reverse=True)
    selected: list[str] = []
    total = 0
    for sentence in ranked:
        if total + len(sentence) > max_length:
            continue
        selected.append(sentence)
        total += len(sentence)
        if len(selected) >= 3:
            break
    summary = "。".join(selected) or sentences[0][:max_length]
    return SummaryResult(source="local", summary=summary, highlights=selected[:3], notice=notice)


def summarize(url: str | None, task_id: str | None, text: str | None, max_length: int) -> SummaryResult:
    source_text = resolve_source(url, task_id, text)
    if settings.ai_api_key:
        try:
            result = _call_ai(
                "你是视频内容总结助手，只输出总结正文，不要解释过程。",
                f"请用中文总结以下内容，控制在 {max_length} 字以内：\n{source_text}",
                max_tokens=800,
            )
            if result:
                return SummaryResult(
                    source="ai",
                    summary=result[: max_length * 2],
                    highlights=[line.strip("- ") for line in result.splitlines()[:3] if line.strip()],
                )
        except Exception:
            return _local_summary(source_text, max_length, _AI_ERROR_NOTICE)
    return _local_summary(source_text, max_length)


def translate(text: str, target_lang: str, source_lang: str | None) -> TranslateResult:
    if settings.ai_api_key:
        try:
            source_hint = f"，源语言为 {source_lang}" if source_lang else ""
            result = _call_ai(
                "你是字幕翻译助手，只输出译文，保留原有换行，不要添加解释。",
                f"请把以下字幕翻译成 {target_lang}{source_hint}：\n{text}",
                max_tokens=2000,
            )
            if result:
                return TranslateResult(source="ai", translated=result)
        except Exception:
            return TranslateResult(source="local", translated=text, notice=_AI_ERROR_NOTICE)
    return TranslateResult(source="local", translated=text, notice=_LOCAL_TRANSLATE_NOTICE)
