"""结构化总结扩展模型测试。"""
from __future__ import annotations

from app.features.structured_summary.models import (
    StructuredSummaryConfigView,
    StructuredSummaryRequest,
    StructuredSummaryResponse,
    SummaryChapter,
    SummaryHighlight,
    VideoSummaryResult,
)


def test_request_defaults_and_bounds():
    request = StructuredSummaryRequest(url="https://www.bilibili.com/video/BV1")
    assert request.mode == "auto"
    assert request.max_length == 800
    assert request.duration is None

    try:
        StructuredSummaryRequest(url="https://www.bilibili.com/video/BV1", max_length=99)
    except Exception as exc:
        assert "max_length" in str(exc)
    else:
        raise AssertionError("max_length 下界未生效")


def test_result_models_round_trip():
    result = VideoSummaryResult(
        source="ai",
        summary="概述",
        highlights=[SummaryHighlight(text="要点", timestamp="00:05", seconds=5)],
        chapters=[SummaryChapter(timestamp="00:00", seconds=0, title="开场")],
        subtitle_source="bilibili_direct",
    )
    dumped = result.model_dump()
    assert dumped["chapters"][0]["seconds"] == 0
    assert dumped["subtitle_source"] == "bilibili_direct"

    response = StructuredSummaryResponse(mode="sync", status="done", result=result)
    assert response.mode == "sync"
    assert response.result is not None

    config = StructuredSummaryConfigView(
        sync_max_minutes=20, chunk_chars=6000, max_chunks=12, subtitle_timeout_seconds=120
    )
    assert config.max_chunks == 12
