"""结构化总结扩展的独立配置，不修改全局 Settings。"""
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
class StructuredSummaryConfig:
    sync_max_minutes: int = _env_int("SUMMARY_SYNC_MAX_MINUTES", 20)
    chunk_chars: int = _env_int("SUMMARY_CHUNK_CHARS", 6000, 1000)
    max_chunks: int = _env_int("SUMMARY_MAX_CHUNKS", 12)
    subtitle_timeout_seconds: int = _env_int("SUBTITLE_TIMEOUT_SECONDS", 120, 15)
    api_timeout_seconds: int = _env_int("BILIBILI_API_TIMEOUT_SECONDS", 15, 5)
    max_subtitle_bytes: int = _env_int("BILIBILI_SUBTITLE_MAX_BYTES", 5_000_000, 100_000)


config = StructuredSummaryConfig()
