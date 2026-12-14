"""字幕来源链路测试：匿名公开 AI 字幕优先于 Cookie AI 兜底。"""
from __future__ import annotations

import pytest
from fastapi import HTTPException

from app.features.structured_summary import subtitle_source as module
from app.features.structured_summary.bilibili_subtitles import (
    BilibiliSubtitleError,
    LoginRequiredSubtitle,
    NoCreatorSubtitle,
    SubtitleSegment,
)

URL = "https://www.bilibili.com/video/BV19P4i68Eqg"
SEGMENTS = [SubtitleSegment(start=0.0, end=1.0, text="创作者字幕")]
AI_SEGMENTS = [SubtitleSegment(start=0.0, end=1.0, text="AI 字幕")]


def test_get_subtitle_segments_prefers_creator_when_available(monkeypatch):
    def creator(url, cookie_content=None):
        return SEGMENTS

    def fail_ai(url):
        raise AssertionError("有创作者字幕时不应调用 AI 字幕")

    monkeypatch.setattr(module, "fetch_creator_subtitles", creator)
    monkeypatch.setattr(module, "fetch_anonymous_ai_subtitles", fail_ai)
    monkeypatch.setattr(module, "fetch_ytdlp_manual_subtitles", fail_ai)

    segments, source, notice = module.get_subtitle_segments(URL, None, None)

    assert segments == SEGMENTS
    assert source == "bilibili_direct"
    assert notice is None


def test_get_subtitle_segments_uses_anonymous_ai_without_cookie(monkeypatch):
    def no_creator(url, cookie_content=None):
        raise NoCreatorSubtitle("没有创作者上传字幕")

    def fail_cookie_ai(url, cookie_content=None):
        raise AssertionError("匿名 AI 成功时不应调用 Cookie AI")

    monkeypatch.setattr(module, "fetch_creator_subtitles", no_creator)
    monkeypatch.setattr(module, "fetch_anonymous_ai_subtitles", lambda url: AI_SEGMENTS)
    monkeypatch.setattr(module, "fetch_ai_subtitles", fail_cookie_ai)
    monkeypatch.setattr(module, "fetch_ytdlp_manual_subtitles", fail_cookie_ai)

    segments, source, notice = module.get_subtitle_segments(URL, None, None)

    assert segments == AI_SEGMENTS
    assert source == "bilibili_ai"
    assert "AI 字幕" in notice


def test_get_subtitle_segments_falls_back_to_anonymous_ai_when_login_required(monkeypatch):
    def login_required(url, cookie_content=None):
        raise LoginRequiredSubtitle("字幕需要登录")

    monkeypatch.setattr(module, "fetch_creator_subtitles", login_required)
    monkeypatch.setattr(module, "fetch_anonymous_ai_subtitles", lambda url: AI_SEGMENTS)
    monkeypatch.setattr(module, "fetch_ytdlp_manual_subtitles", lambda url, cookie_content=None: [])

    segments, source, _ = module.get_subtitle_segments(URL, None, "SESSDATA=expired")

    assert segments == AI_SEGMENTS
    assert source == "bilibili_ai"


def test_get_subtitle_segments_uses_cookie_ai_after_anonymous_failure(monkeypatch):
    def no_creator(url, cookie_content=None):
        raise NoCreatorSubtitle("没有创作者上传字幕")

    def anonymous_failed(url):
        raise BilibiliSubtitleError("公开 AI 字幕读取失败")

    monkeypatch.setattr(module, "fetch_creator_subtitles", no_creator)
    monkeypatch.setattr(module, "fetch_anonymous_ai_subtitles", anonymous_failed)
    monkeypatch.setattr(module, "fetch_ai_subtitles", lambda url, cookie_content=None: AI_SEGMENTS)
    monkeypatch.setattr(module, "fetch_ytdlp_manual_subtitles", lambda url, cookie_content=None: [])

    segments, source, notice = module.get_subtitle_segments(URL, None, "SESSDATA=abc")

    assert segments == AI_SEGMENTS
    assert source == "bilibili_ai"
    assert "AI 字幕" in notice


def test_get_subtitle_segments_reports_separate_failures(monkeypatch):
    def no_creator(url, cookie_content=None):
        raise NoCreatorSubtitle("没有创作者上传字幕")

    def anonymous_failed(url):
        raise BilibiliSubtitleError("公开 AI 字幕读取失败")

    monkeypatch.setattr(module, "fetch_creator_subtitles", no_creator)
    monkeypatch.setattr(module, "fetch_anonymous_ai_subtitles", anonymous_failed)
    monkeypatch.setattr(module, "fetch_ytdlp_manual_subtitles", lambda url, cookie_content=None: [])

    with pytest.raises(HTTPException) as exc:
        module.get_subtitle_segments(URL, None, None)
    assert "未找到创作者上传字幕" in str(exc.value.detail)
    assert "公开 AI 字幕读取失败" in str(exc.value.detail)


def test_non_chinese_subtitle_is_annotated(monkeypatch):
    english = [SubtitleSegment(start=0.0, end=1.0, text="Hello world, this is a test.")]

    monkeypatch.setattr(module, "fetch_creator_subtitles", lambda url, cookie_content=None: english)

    segments, source, notice = module.get_subtitle_segments(URL, None, None)

    assert segments == english
    assert source == "bilibili_direct"
    assert notice is not None and "非中文" in notice


def test_chinese_subtitle_has_no_language_annotation(monkeypatch):
    chinese = [SubtitleSegment(start=0.0, end=1.0, text="你好，这是中文测试。")]

    monkeypatch.setattr(module, "fetch_creator_subtitles", lambda url, cookie_content=None: chinese)

    segments, source, notice = module.get_subtitle_segments(URL, None, None)

    assert segments == chinese
    assert notice is None
    assert module._content_is_chinese(chinese) is True


def test_content_language_detection():
    assert module._content_is_chinese([
        SubtitleSegment(0, 1, "你好世界"),
        SubtitleSegment(1, 2, "这是一个中文句子"),
    ]) is True
    assert module._content_is_chinese([
        SubtitleSegment(0, 1, "Hello world"),
        SubtitleSegment(1, 2, "This is English"),
    ]) is False
    assert module._content_is_chinese([]) is False
