"""本地字幕驱动的学习分析服务。"""
from __future__ import annotations

import json
import re
from collections.abc import Iterator
from typing import Any

from fastapi import HTTPException

from ...config import settings
from . import security as summary_security
from .context_store import learning_context_store
from .learning_config import learning_config
from .learning_models import AskResponse, LearningAnalysisResponse, TranscriptLine
from .local_catalog import find_task_for_url, scan_local_subtitle_tasks
from .service import format_timestamp, summarize_segments
from .subtitle_source import get_subtitle_segments, load_download_task_subtitles

_QA_SYSTEM_PROMPT = (
    "你是视频学习助手。只根据提供的视频摘要和字幕回答用户问题。"
    "如果答案不在材料中，请明确说明材料中没有相关信息。回答简洁、分点。"
)
_AI_ERROR_NOTICE = "智能服务不可用，已返回字幕片段参考。"


def _task_by_id(task_id: str):
    for task in scan_local_subtitle_tasks():
        if task.task_id == task_id:
            return task
    return None


def _resolve_task(url: str | None, download_task_id: str | None):
    if download_task_id:
        task = _task_by_id(download_task_id)
        if task is None:
            raise HTTPException(status_code=404, detail="未找到该任务对应的本地字幕文件")
        return task
    if url:
        normalized = summary_security.validate_bilibili_url(url)
        task = find_task_for_url(normalized)
        if task is None:
            raise HTTPException(
                status_code=404,
                detail="未找到该链接对应的本地字幕任务，请确认下载时已保存字幕",
            )
        return task
    raise HTTPException(status_code=400, detail="需要提供视频链接或本地字幕任务")


def _transcript_lines(segments) -> list[TranscriptLine]:
    return [
        TranscriptLine(
            seconds=int(segment.start),
            timestamp=format_timestamp(segment.start),
            text=segment.text,
            start=segment.start,
            end=segment.end,
        )
        for segment in segments
    ]


def analyze(
    url: str | None,
    download_task_id: str | None,
    max_length: int,
    cookie_content: str | None = None,
) -> LearningAnalysisResponse:
    if download_task_id:
        task = _resolve_task(None, download_task_id)
        segments = load_download_task_subtitles(task.task_id)
        result = summarize_segments(segments, "local_task", None, max_length)
        video_url = task.video_url
        source_task_id = task.task_id
    elif url:
        normalized = summary_security.validate_bilibili_url(url)
        online_notice: str | None = None
        try:
            segments, subtitle_source, subtitle_notice = get_subtitle_segments(
                normalized, None, cookie_content
            )
            video_url = normalized
            source_task_id = None
            notice = subtitle_notice
        except HTTPException as exc:
            online_notice = str(exc.detail)
            task = find_task_for_url(normalized)
            if task is None:
                raise HTTPException(
                    status_code=400,
                    detail=f"{online_notice}；本地也未找到该链接对应的字幕任务",
                ) from exc
            segments = load_download_task_subtitles(task.task_id)
            video_url = task.video_url or normalized
            source_task_id = task.task_id
            subtitle_source = "local_task"
            notice = online_notice
        result = summarize_segments(segments, subtitle_source, notice, max_length)
    else:
        raise HTTPException(status_code=400, detail="需要提供视频链接或本地字幕任务")

    transcript = _transcript_lines(segments)
    context_id = learning_context_store.create(result, transcript, video_url, source_task_id)
    return LearningAnalysisResponse(
        mode="sync",
        status="done",
        progress=100,
        message="分析完成",
        context_id=context_id,
        source_task_id=source_task_id,
        video_url=video_url,
        result=result,
        transcript=transcript,
    )


_MAX_REFERENCES = 3


def _question_keywords(question: str) -> list[str]:
    text = question.lower()
    keywords = re.findall(r"[A-Za-z]{3,}", text)
    for run in re.findall(r"[\u4e00-\u9fff]{2,}", text):
        if len(run) == 2:
            keywords.append(run)
        else:
            keywords.extend(run[i:i + 2] for i in range(len(run) - 1))
    return list(dict.fromkeys(keywords))


def _select_references(context, question: str, limit: int = _MAX_REFERENCES) -> list[TranscriptLine]:
    keywords = _question_keywords(question)
    matched = [
        line for line in context.transcript
        if any(keyword in line.text.lower() for keyword in keywords)
    ]
    return (matched or list(context.transcript[:limit]))[:limit]


def _local_answer(question: str, context, references: list[TranscriptLine]) -> AskResponse:
    excerpt = "\n".join(
        f"[{line.timestamp}] {line.text[:120]}" for line in references
    ) or "当前字幕内容为空。"
    return AskResponse(
        context_id=context.context_id,
        answer=f"根据字幕，相关内容如下：\n{excerpt}",
        source="local",
        notice=_AI_ERROR_NOTICE,
        references=references,
    )


def _prepare_ask(
    context_id: str, question: str, history: list
) -> tuple[Any, list[TranscriptLine], list[dict[str, str]]]:
    context = learning_context_store.get(context_id)
    if context is None:
        raise HTTPException(status_code=404, detail="分析上下文已过期，请重新生成总结")
    references = _select_references(context, question)
    transcript = "\n".join(
        f"[{line.timestamp}] {line.text}" for line in context.transcript
    )[: learning_config.qa_max_context_chars]
    system_prompt = (
        f"{_QA_SYSTEM_PROMPT}\n\n视频摘要：\n{context.result.summary}\n\n"
        f"字幕片段：\n{transcript}"
    )
    messages: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
    messages.extend(
        {"role": item.role, "content": item.content}
        for item in history[-learning_config.qa_max_history:]
    )
    messages.append({"role": "user", "content": question})
    return context, references, messages


def _sse_event(payload: dict[str, Any]) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


def ask(context_id: str, question: str, history: list) -> AskResponse:
    context, references, messages = _prepare_ask(context_id, question, history)
    if not settings.ai_api_key:
        return _local_answer(question, context, references)

    try:
        import httpx

        response = httpx.post(
            f"{settings.ai_base_url}/chat/completions",
            headers={
                "Authorization": f"Bearer {settings.ai_api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": settings.ai_model,
                "messages": messages,
                "temperature": 0.3,
                "max_tokens": learning_config.qa_max_answer_tokens,
            },
            timeout=60,
        )
        response.raise_for_status()
        answer = str(response.json()["choices"][0]["message"]["content"]).strip()
        if not answer:
            raise ValueError("empty answer")
        return AskResponse(context_id=context_id, answer=answer, source="ai", references=references)
    except Exception:
        return _local_answer(question, context, references)


def ask_stream(context_id: str, question: str, history: list) -> Iterator[str]:
    # 在返回流式响应前完成校验，避免流开始后才抛 HTTPException。
    context, references, messages = _prepare_ask(context_id, question, history)

    def events() -> Iterator[str]:
        yield _sse_event({
            "type": "meta",
            "context_id": context_id,
            "references": [item.model_dump() for item in references],
        })

        if not settings.ai_api_key:
            local = _local_answer(question, context, references)
            yield _sse_event({"type": "delta", "content": local.answer})
            yield _sse_event({
                "type": "done",
                "answer": local.answer,
                "source": "local",
                "notice": local.notice,
                "replace": True,
            })
            return

        parts: list[str] = []
        try:
            import httpx

            with httpx.Client(timeout=60) as client:
                with client.stream(
                    "POST",
                    f"{settings.ai_base_url}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {settings.ai_api_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": settings.ai_model,
                        "messages": messages,
                        "temperature": 0.3,
                        "max_tokens": learning_config.qa_max_answer_tokens,
                        "stream": True,
                    },
                ) as response:
                    response.raise_for_status()
                    for line in response.iter_lines():
                        raw = line.strip()
                        if not raw.startswith("data:"):
                            continue
                        data = raw[5:].strip()
                        if data == "[DONE]":
                            break
                        try:
                            chunk = json.loads(data)
                        except json.JSONDecodeError:
                            continue
                        choices = chunk.get("choices") or []
                        if not choices:
                            continue
                        delta = (choices[0].get("delta") or {}).get("content") or ""
                        if delta:
                            parts.append(delta)
                            yield _sse_event({"type": "delta", "content": delta})
            answer = "".join(parts).strip()
            if not answer:
                raise ValueError("empty answer")
            yield _sse_event({
                "type": "done",
                "answer": answer,
                "source": "ai",
                "notice": None,
                "replace": False,
            })
        except Exception:
            local = _local_answer(question, context, references)
            if not parts:
                yield _sse_event({"type": "delta", "content": local.answer})
            yield _sse_event({
                "type": "done",
                "answer": local.answer,
                "source": "local",
                "notice": _AI_ERROR_NOTICE,
                "replace": True,
            })

    return events()
