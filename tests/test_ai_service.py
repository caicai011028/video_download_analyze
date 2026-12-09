"""字幕、总结与翻译服务测试。"""
from __future__ import annotations

import subprocess
from pathlib import Path

from fastapi import HTTPException

from app.config import Settings
from app.features.structured_summary.bilibili_subtitles import SubtitleSegment
from app.models import SubtitleTrack
from app.services import ai_service as service


class FakeResponse:
    def __init__(self, content: str) -> None:
        self.content = content

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return {"choices": [{"message": {"content": self.content}}]}


def _settings(tmp_path: Path | None = None, **overrides) -> Settings:
    values = {
        "access_password": "test-password",
        "secret_key": "test-secret-key",
        "ai_api_key": "",
        "ai_base_url": "https://api.test/v1",
        "ai_model": "test-model",
        "probe_timeout_seconds": 30,
    }
    if tmp_path is not None:
        values["tmp_dir"] = tmp_path / "tmp"
    values.update(overrides)
    return Settings(**values)


def test_local_summary_without_key(monkeypatch):
    monkeypatch.setattr(service, "settings", _settings())
    text = "鲸存支持批量下载视频。视频可以一键保存到本地。字幕翻译功能非常好用。"
    result = service.summarize(None, None, text, 300)
    assert result.source == "local"
    assert result.summary
    assert "本地抽取式" in (result.notice or "")


def test_ai_summary_with_key(monkeypatch):
    monkeypatch.setattr(service, "settings", _settings(ai_api_key="sk-test"))
    calls: list[dict] = []

    def fake_post(url, **kwargs):
        calls.append({"url": url, **kwargs})
        return FakeResponse("这是 AI 生成的总结")

    monkeypatch.setattr(service.httpx, "post", fake_post)
    result = service.summarize(None, None, "视频字幕内容", 300)
    assert result.source == "ai"
    assert result.summary == "这是 AI 生成的总结"
    assert calls[0]["url"] == "https://api.test/v1/chat/completions"


def test_ai_failure_falls_back_to_local(monkeypatch):
    monkeypatch.setattr(service, "settings", _settings(ai_api_key="sk-test"))

    def fake_post(url, **kwargs):
        raise RuntimeError("service unavailable")

    monkeypatch.setattr(service.httpx, "post", fake_post)
    result = service.summarize(None, None, "一段用于测试的字幕文本内容。", 300)
    assert result.source == "local"
    assert "调用失败" in (result.notice or "")


def test_translate_without_key_returns_original_with_notice(monkeypatch):
    monkeypatch.setattr(service, "settings", _settings())
    result = service.translate("你好世界", "en", "zh")
    assert result.source == "local"
    assert result.translated == "你好世界"
    assert "原文对照" in (result.notice or "")


def test_translate_with_key(monkeypatch):
    monkeypatch.setattr(service, "settings", _settings(ai_api_key="sk-test"))
    monkeypatch.setattr(service.httpx, "post", lambda url, **kwargs: FakeResponse("Hello world"))
    result = service.translate("你好世界", "en", "zh")
    assert result.source == "ai"
    assert result.translated == "Hello world"


def test_parse_subtitle_file_strips_vtt_noise(tmp_path: Path):
    subtitle = tmp_path / "video.zh.vtt"
    subtitle.write_text(
        "WEBVTT\n\n1\n00:00:01.000 --> 00:00:02.000\n<c>你好</c>\n\n2\n00:00:02.000 --> 00:00:03.000\n世界\n",
        encoding="utf-8",
    )
    assert service.parse_subtitle_file(subtitle) == ["你好", "世界"]


def test_fetch_subtitles_returns_tracks_and_cleans_temp(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(service, "settings", _settings(tmp_path))

    def fake_run(command, **kwargs):
        output = command[command.index("-o") + 1]
        folder = Path(output).parent
        (folder / "sample.zh.vtt").write_text(
            "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n你好世界\n", encoding="utf-8"
        )
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    monkeypatch.setattr(service.subprocess, "run", fake_run)
    tracks = service.fetch_subtitles("https://example.com/v", ["zh"], True)
    assert len(tracks) == 1
    assert tracks[0].language == "zh"
    assert tracks[0].lines == ["你好世界"]
    assert list((tmp_path / "tmp").glob("subs_*")) == []


def test_fetch_subtitles_falls_back_to_bilibili_ai(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(service, "settings", _settings(tmp_path))
    monkeypatch.setattr(
        service.subprocess,
        "run",
        lambda command, **kwargs: subprocess.CompletedProcess(command, 1, stdout="", stderr="no subs"),
    )
    url = "https://www.bilibili.com/video/BV1xx411c7mD"
    called: list[str] = []

    def fake_track(target: str):
        called.append(target)
        return "ai-zh", [
            SubtitleSegment(0.0, 1.0, "第一句"),
            SubtitleSegment(1.0, 2.0, "第二句"),
        ]

    monkeypatch.setattr(service, "fetch_anonymous_ai_subtitle_track", fake_track)

    tracks = service.fetch_subtitles(url, ["zh"], True, 10)

    assert called == [url]
    assert len(tracks) == 1
    assert tracks[0].language == "ai-zh"
    assert tracks[0].auto_generated is True
    assert tracks[0].lines == ["第一句", "第二句"]


def test_fetch_subtitles_ignores_bilibili_fallback_for_other_sites(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(service, "settings", _settings(tmp_path))
    monkeypatch.setattr(
        service.subprocess,
        "run",
        lambda command, **kwargs: subprocess.CompletedProcess(command, 1, stdout="", stderr="no subs"),
    )

    def fail(target: str):
        raise HTTPException(status_code=400, detail="首期仅支持 B 站视频链接")

    monkeypatch.setattr(service, "fetch_anonymous_ai_subtitle_track", fail)

    assert service.fetch_subtitles("https://example.com/v", ["zh"], True) == []


def test_resolve_source_prefers_bilibili_ai_over_description(monkeypatch):
    monkeypatch.setattr(service, "settings", _settings())
    monkeypatch.setattr(service.security, "_resolve_ips", lambda host: ["93.184.216.34"])
    monkeypatch.setattr(
        service,
        "fetch_subtitles",
        lambda *args, **kwargs: [
            SubtitleTrack(language="ai-zh", auto_generated=True, lines=["AI 正文一句", "AI 正文二句"])
        ],
    )

    def fail_probe(url: str):
        raise AssertionError("拿到 AI 字幕后不应再读取视频简介")

    monkeypatch.setattr(service.ytdlp_service, "probe", fail_probe)

    result = service.resolve_source("https://www.bilibili.com/video/BV1xx411c7mD", None, None)

    assert result == "AI 正文一句\nAI 正文二句"


def test_summary_endpoint_uses_local_fallback(authed_client):
    response = authed_client.post(
        "/api/summary",
        json={"text": "鲸存支持批量下载视频。视频可以一键保存到本地。字幕翻译功能非常好用。"},
    )
    assert response.status_code == 200
    assert response.json()["source"] == "local"


def test_translate_endpoint_uses_local_fallback(authed_client):
    response = authed_client.post(
        "/api/translate", json={"text": "你好世界", "target_lang": "en"}
    )
    assert response.status_code == 200
    assert response.json()["translated"] == "你好世界"


def test_subtitles_endpoint_returns_notice_when_empty(authed_client, monkeypatch):
    monkeypatch.setattr("app.routes.security._resolve_ips", lambda host: ["93.184.216.34"])
    monkeypatch.setattr("app.routes.ai_service.fetch_subtitles", lambda *args, **kwargs: [])
    response = authed_client.post("/api/subtitles", json={"url": "https://example.com/v"})
    assert response.status_code == 200
    assert response.json()["tracks"] == []
    assert response.json()["notice"]
