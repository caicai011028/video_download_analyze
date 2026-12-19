"""B 站匿名直连字幕客户端测试。"""
from __future__ import annotations

import pytest

from app.features.structured_summary import bilibili_subtitles as client_module
from app.features.structured_summary.bilibili_subtitles import (
    LoginRequiredSubtitle,
    NoCreatorSubtitle,
    extract_video_id,
    fetch_ai_subtitles,
    fetch_anonymous_ai_subtitles,
    fetch_creator_subtitles,
)

URL = "https://www.bilibili.com/video/BV19P4i68Eqg"


class FakeResponse:
    def __init__(self, payload: dict, content: bytes = b"{}") -> None:
        self._payload = payload
        self.content = content

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return self._payload


class FakeClient:
    def __init__(self, *args, **kwargs) -> None:
        self.calls: list[tuple[str, dict | None]] = []
        self.headers: dict = kwargs.get("headers") or {}

    def get(self, url: str, params: dict | None = None, **kwargs):
        self.calls.append((url, params))
        if url == client_module._VIEW_API:
            return FakeResponse({"code": 0, "data": {"aid": 117567985356273, "cid": 43371269319}})
        if url == client_module._PLAYER_API:
            return FakeResponse({
                "code": 0,
                "data": {
                    "need_login_subtitle": False,
                    "subtitle": {
                        "subtitles": [
                            {"lan": "ai-zh", "subtitle_url": "https://i0.hdslb.com/ai.json"},
                            {"lan": "zh-CN", "subtitle_url": "https://i0.hdslb.com/creator.json"},
                        ]
                    },
                },
            })
        if str(url).endswith("ai.json"):
            raise AssertionError("AI 字幕不应被下载")
        if str(url).endswith("creator.json"):
            return FakeResponse({
                "body": [
                    {"from": 0, "to": 1, "content": "你好"},
                    {"from": 1, "to": 2, "content": "<c>世界</c>"},
                ]
            })
        raise AssertionError(f"未预期的请求：{url}")

    def close(self) -> None:
        return None


def test_cookie_header_parses_httponly_line():
    text = (
        "# Netscape HTTP Cookie File\n"
        "#HttpOnly_.bilibili.com\tTRUE\t/\tTRUE\t1811666577\tSESSDATA\tabc\n"
        ".bilibili.com\tTRUE\t/\tFALSE\t0\tbuvid3\tdef\n"
    )
    assert client_module._cookie_header(text) == {"Cookie": "SESSDATA=abc; buvid3=def"}


def test_extract_video_id():
    assert extract_video_id(URL) == {"bvid": "BV19P4i68Eqg"}
    assert extract_video_id("https://www.bilibili.com/video/av12345") == {"aid": "12345"}


def test_fetch_creator_subtitles_filters_ai_tracks(monkeypatch):
    monkeypatch.setattr(client_module, "validate_bilibili_url", lambda url: url)
    monkeypatch.setattr(client_module, "validate_subtitle_url", lambda url: url)
    monkeypatch.setattr(client_module.httpx, "Client", FakeClient)

    segments = fetch_creator_subtitles(URL)
    assert [(segment.start, segment.text) for segment in segments] == [(0.0, "你好"), (1.0, "世界")]


def test_fetch_creator_subtitles_uses_bilibili_cookie(monkeypatch):
    monkeypatch.setattr(client_module, "validate_bilibili_url", lambda url: url)
    monkeypatch.setattr(client_module, "validate_subtitle_url", lambda url: url)
    clients: list[FakeClient] = []

    class CookieClient(FakeClient):
        def __init__(self, *args, **kwargs) -> None:
            super().__init__(*args, **kwargs)
            clients.append(self)

    monkeypatch.setattr(client_module.httpx, "Client", CookieClient)

    fetch_creator_subtitles(URL, cookie_content="SESSDATA=abc; bili_jct=def")

    assert clients[0].headers == {"Cookie": "SESSDATA=abc; bili_jct=def"}


def test_fetch_anonymous_ai_subtitles_without_cookie(monkeypatch):
    class AnonymousAIClient(FakeClient):
        def get(self, url: str, params: dict | None = None, **kwargs):
            if url == client_module._DM_VIEW_API:
                assert params == {"aid": 117567985356273, "oid": 43371269319, "type": 1}
                return FakeResponse({
                    "code": 0,
                    "data": {
                        "subtitle": {
                            "subtitles": [
                                {"lan": "ai-en", "subtitle_url": "https://i0.hdslb.com/anon-en.json"},
                                {"lan": "ai-zh", "subtitle_url": "https://i0.hdslb.com/anon-zh.json"},
                            ]
                        }
                    },
                })
            if str(url).endswith("anon-zh.json"):
                return FakeResponse({"body": [{"from": 0, "to": 1, "content": "匿名 AI 字幕"}]})
            if str(url).endswith("anon-en.json"):
                raise AssertionError("应优先选择中文 AI 字幕")
            return super().get(url, params, **kwargs)

    monkeypatch.setattr(client_module, "validate_bilibili_url", lambda url: url)
    monkeypatch.setattr(client_module, "validate_subtitle_url", lambda url: url)
    monkeypatch.setattr(client_module.httpx, "Client", AnonymousAIClient)

    segments = fetch_anonymous_ai_subtitles(URL)

    assert [segment.text for segment in segments] == ["匿名 AI 字幕"]


def test_fetch_subtitle_body_converts_http_status_error(monkeypatch):
    monkeypatch.setattr(client_module, "validate_subtitle_url", lambda url: url)
    http = client_module.httpx
    request = http.Request("GET", "https://i0.hdslb.com/anon-zh.json")

    class ForbiddenResponse:
        content = b""

        def raise_for_status(self):
            response = http.Response(403, request=request)
            raise http.HTTPStatusError("403 Forbidden", request=request, response=response)

    class ForbiddenClient:
        def get(self, url, **kwargs):
            return ForbiddenResponse()

    with pytest.raises(client_module.BilibiliSubtitleError, match="HTTP 403"):
        client_module._fetch_subtitle_body(
            ForbiddenClient(),
            "https://i0.hdslb.com/anon-zh.json",
            URL,
        )


def test_fetch_ai_subtitles_when_no_creator_track(monkeypatch):
    class AIOnlyClient(FakeClient):
        def get(self, url: str, params: dict | None = None, **kwargs):
            if url == client_module._PLAYER_API:
                return FakeResponse({
                    "code": 0,
                    "data": {
                        "need_login_subtitle": False,
                        "subtitle": {
                            "subtitles": [
                                {"lan": "ai-zh", "subtitle_url": "https://i0.hdslb.com/ai.json"}
                            ]
                        },
                    },
                })
            if str(url).endswith("ai.json"):
                return FakeResponse({"body": [{"from": 0, "to": 1, "content": "AI 字幕"}]})
            return super().get(url, params, **kwargs)

    monkeypatch.setattr(client_module, "validate_bilibili_url", lambda url: url)
    monkeypatch.setattr(client_module, "validate_subtitle_url", lambda url: url)
    monkeypatch.setattr(client_module.httpx, "Client", AIOnlyClient)

    segments = fetch_ai_subtitles(URL, cookie_content="SESSDATA=abc")
    assert [segment.text for segment in segments] == ["AI 字幕"]

    with pytest.raises(NoCreatorSubtitle):
        fetch_creator_subtitles(URL, cookie_content="SESSDATA=abc")


def test_fetch_creator_subtitles_detects_login_requirement(monkeypatch):
    class LoginClient(FakeClient):
        def get(self, url: str, params: dict | None = None, **kwargs):
            if url == client_module._PLAYER_API:
                return FakeResponse({
                    "code": 0,
                    "data": {"need_login_subtitle": True, "subtitle": {"subtitles": []}},
                })
            return super().get(url, params, **kwargs)

    monkeypatch.setattr(client_module, "validate_bilibili_url", lambda url: url)
    monkeypatch.setattr(client_module.httpx, "Client", LoginClient)

    with pytest.raises(LoginRequiredSubtitle):
        fetch_creator_subtitles(URL)


def test_chinese_subtitle_tracks_rank_before_english():
    """中文（含繁体/粤语）轨道必须严格排在英文及其它语言之前。"""
    zh = client_module._language_sort_key("zh-Hans")
    zh_hant = client_module._language_sort_key("zh-Hant")
    cantonese = client_module._language_sort_key("yue")
    en = client_module._language_sort_key("en-US")

    assert zh[0] == 0
    assert zh_hant[0] == 0
    assert cantonese[0] == 0
    assert en[0] == 1
    assert zh < en
    assert zh_hant < en
    assert cantonese < en


def test_ai_creator_track_sorting_prefers_chinese():
    """创作者字幕与 AI 字幕的排序都应为中文优先。"""
    creators = [
        {"lan": "en-US"},
        {"lan": "zh-CN"},
        {"lan": "ja"},
    ]
    creators_sorted = sorted(creators, key=client_module._language_rank)
    assert creators_sorted[0]["lan"] == "zh-CN"

    ai_tracks = [
        {"lan": "ai-en"},
        {"lan": "ai-zh-Hans"},
        {"lan": "ai-ja"},
    ]
    ai_sorted = sorted(ai_tracks, key=client_module._ai_language_rank)
    assert ai_sorted[0]["lan"] == "ai-zh-Hans"


def test_subtitles_inject_proxy_when_pool_enabled(monkeypatch):
    """代理池启用时，字幕读取的 Client 必须收到代理。"""
    monkeypatch.setattr(client_module, "validate_bilibili_url", lambda url: url)
    monkeypatch.setattr(client_module, "validate_subtitle_url", lambda url: url)
    monkeypatch.setattr(client_module.proxy_pool, "is_enabled", lambda: True)
    monkeypatch.setattr(client_module.proxy_pool, "get_proxy", lambda: "http://proxy.local:8080")
    seen = {}

    class ProxyClient(FakeClient):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            seen["proxy"] = kwargs.get("proxy")

    monkeypatch.setattr(client_module.httpx, "Client", ProxyClient)
    fetch_creator_subtitles(URL)
    assert seen["proxy"] == "http://proxy.local:8080"


def test_subtitles_retry_with_new_proxy_on_failure(monkeypatch):
    """代理失效后应换新代理重试一次。"""
    monkeypatch.setattr(client_module, "validate_bilibili_url", lambda url: url)
    monkeypatch.setattr(client_module.proxy_pool, "is_enabled", lambda: True)
    proxies = iter(["http://bad.local:8080", "http://good.local:8080"])
    monkeypatch.setattr(client_module.proxy_pool, "get_proxy", lambda: next(proxies))
    marked = []
    monkeypatch.setattr(client_module.proxy_pool, "mark_bad", lambda p: marked.append(p))
    seen = []

    class FlakyClient(FakeClient):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            seen.append(kwargs.get("proxy"))
            self._fail = kwargs.get("proxy") == "http://bad.local:8080"

        def get(self, url, params=None, **kwargs):
            if self._fail:
                raise client_module.httpx.ConnectError("blocked")
            return super().get(url, params, **kwargs)

    monkeypatch.setattr(client_module.httpx, "Client", FlakyClient)
    segments = fetch_creator_subtitles(URL)
    assert [s.text for s in segments] == ["你好", "世界"]
    assert seen == ["http://bad.local:8080", "http://good.local:8080"]
    assert marked == ["http://bad.local:8080"]
