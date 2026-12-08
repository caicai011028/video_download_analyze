"""视频学习工作台独立配置。"""
from __future__ import annotations

import os
from dataclasses import dataclass


def _env_int(name: str, default: int, minimum: int = 1) -> int:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return max(minimum, value)


@dataclass(frozen=True)
class LearningConfig:
    qa_max_history: int = _env_int("LEARNING_QA_MAX_HISTORY", 10)
    qa_max_context_chars: int = _env_int("LEARNING_QA_MAX_CONTEXT_CHARS", 12000, 1000)
    qa_max_answer_tokens: int = _env_int("LEARNING_QA_MAX_ANSWER_TOKENS", 700, 100)
    context_ttl_minutes: int = _env_int("LEARNING_CONTEXT_TTL_MINUTES", 60)
    context_max_entries: int = _env_int("LEARNING_CONTEXT_MAX_ENTRIES", 100)


learning_config = LearningConfig()
