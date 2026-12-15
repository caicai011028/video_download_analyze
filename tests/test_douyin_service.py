"""抖音免 Cookie 解析测试：全部使用模拟响应，不访问外部网络。"""
from __future__ import annotations

from fastapi import HTTPException

from app.services import douyin_service as service


def _detail_payload(*, image: bool = False) -> dict:
    detail = {
        "aweme_id": "6961737553342991651",
        "desc": "示例视频",
        "duration": 19782,
        "author": {"nickname": "示例作者"},
        "video": {
            "duration": 19782,
            "width": 1920,
            "height": 1080,
            "origin_cover": {"url_list": ["https://p3.douyinpic.com/cover.jpg"]},
            "play_addr": {
                "uri": "v0300fg10000c2egtqtovkemgno0u7o0",
                "url_list": ["https://v11.douyinvod.com/video.mp4"],
                "data_size": 1234,
            },
            "bit_rate": [
                {
                    "gear_name": "normal_1080_0",
                    "bit_rate": 2540397,
                    "play_addr": {
                        "uri": "v0300fg10000c2egtqtovkemgno0u7o0",
                        "url_list": ["https://v11.douyinvod.com/video.mp4"],
                        "data_size": 1234,
                    },
                }
            ],
        },
    }
    if image:
        detail["image_list"] = [{"url_list": ["https://p3.douyinpic.com/image.jpg"]}]
    return {"status_code": 0, "aweme_detail": detail}


class _Response:
    def __init__(self, payload: dict | None = None, status_code: int = 200, headers: dict | None = None):
        self.payload = payload or {}
        self.status_code = status_code
        self.headers = headers or {}

    def json(self) -> dict:
        return self.payload


def test_probe_public_video(monkeypatch):
    monkeypatch.setattr(service.httpx, "get", lambda url, **kwargs: _Response(_detail_payload()))
    result = service.probe("https://www.douyin.com/video/6961737553342991651")
    assert result is not None
    assert result.title == "示例视频"
    assert result.duration == 20
    assert result.uploader == "示例作者"
    assert result.formats[0].format_id.startswith(service.DIRECT_PREFIX)
    assert result.formats[0].height == 1080


def test_probe_rejects_image_album(monkeypatch):
    monkeypatch.setattr(service.httpx, "get", lambda url, **kwargs: _Response(_detail_payload(image=True)))
    assert service.probe("https://www.douyin.com/video/6961737553342991651") is None


def test_probe_rejects_non_video_url():
    assert service.probe("https://example.com/watch?v=1") is None


def test_extract_aweme_id_from_modal_id():
    url = "https://www.douyin.com/jingxuan/game?modal_id=7710911852628151578"
    assert service.extract_aweme_id(url) == "7710911852628151578"


def test_resolve_direct_url_uses_selected_bitrate_url(monkeypatch):
    monkeypatch.setattr(service.httpx, "get", lambda url, **kwargs: _Response(_detail_payload()))

    def fail_client(**_kwargs):
        raise AssertionError("有 url_list 时不应再请求原画地址")

    monkeypatch.setattr(service.httpx, "Client", fail_client)
    monkeypatch.setattr(service, "validate_media_url", lambda url: url)
    url = service.resolve_direct_url("douyin-direct:6961737553342991651:0")
    assert url == "https://v11.douyinvod.com/video.mp4"


def test_resolve_direct_url_falls_back_to_original_when_no_url_list(monkeypatch):
    payload = _detail_payload()
    detail = payload["aweme_detail"]
    for rate in detail["video"]["bit_rate"]:
        rate["play_addr"].pop("url_list", None)
    detail["video"]["play_addr"].pop("url_list", None)
    monkeypatch.setattr(service.httpx, "get", lambda url, **kwargs: _Response(payload))

    class FakeClient:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def get(self, url, **kwargs):
            if url.startswith("https://aweme.snssdk.com/"):
                return _Response(status_code=302, headers={"location": "https://v11.douyinvod.com/final.mp4"})
            return _Response(status_code=200)

    monkeypatch.setattr(service.httpx, "Client", lambda **kwargs: FakeClient())
    monkeypatch.setattr(service, "validate_media_url", lambda url: url)
    url = service.resolve_direct_url("douyin-direct:6961737553342991651:0")
    assert url == "https://v11.douyinvod.com/final.mp4"


def test_resolve_direct_url_blocks_external_redirect(monkeypatch):
    payload = _detail_payload()
    detail = payload["aweme_detail"]
    for rate in detail["video"]["bit_rate"]:
        rate["play_addr"].pop("url_list", None)
    detail["video"]["play_addr"].pop("url_list", None)
    monkeypatch.setattr(service.httpx, "get", lambda url, **kwargs: _Response(payload))

    class FakeClient:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def get(self, url, **kwargs):
            return _Response(status_code=302, headers={"location": "https://evil.example.com/video.mp4"})

    monkeypatch.setattr(service.httpx, "Client", lambda **kwargs: FakeClient())
    monkeypatch.setattr(service, "validate_media_url", lambda url: url)
    assert service.resolve_direct_url("douyin-direct:6961737553342991651:0") is None
