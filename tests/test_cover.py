"""封面代理接口测试。"""
from __future__ import annotations

import httpx
from fastapi.testclient import TestClient


def _fake_upstream(monkeypatch, content: bytes, content_type: str, seen: dict) -> None:
    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url: str, headers: dict | None = None):
            seen["url"] = url
            seen["headers"] = headers
            return httpx.Response(
                200,
                content=content,
                headers={"content-type": content_type},
                request=httpx.Request("GET", url),
            )

    monkeypatch.setattr("app.routes.httpx.Client", FakeClient)
    monkeypatch.setattr("app.routes.security.validate_media_url", lambda url: url)


def test_cover_proxies_bilibili_image(authed_client: TestClient, monkeypatch):
    seen: dict = {}
    _fake_upstream(monkeypatch, b"\x89PNG\r\n\x1a\n", "image/png", seen)
    response = authed_client.get(
        "/api/cover",
        params={"url": "https://i0.hdslb.com/bfs/archive/demo.jpg"},
    )
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.content.startswith(b"\x89PNG")
    assert seen["headers"]["Referer"] == "https://www.bilibili.com/"


def test_cover_rejects_non_image(authed_client: TestClient, monkeypatch):
    seen: dict = {}
    _fake_upstream(monkeypatch, b"<html>403</html>", "text/html", seen)
    response = authed_client.get(
        "/api/cover",
        params={"url": "https://example.com/blocked"},
    )
    assert response.status_code == 502


def test_cover_requires_login(client: TestClient):
    response = client.get("/api/cover", params={"url": "https://example.com/a.jpg"})
    assert response.status_code == 401


def test_cover_injects_proxy_for_bilibili(authed_client: TestClient, monkeypatch):
    seen: dict = {}
    _fake_upstream(monkeypatch, b"\x89PNG", "image/png", seen)
    monkeypatch.setattr("app.routes.proxy_pool.is_enabled", lambda: True)
    monkeypatch.setattr("app.routes.proxy_pool.get_proxy", lambda: "http://proxy.local:8080")

    class ProxyClient:
        def __init__(self, *args, **kwargs):
            seen["proxy"] = kwargs.get("proxy")

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url, headers=None):
            return httpx.Response(
                200, content=b"\x89PNG", headers={"content-type": "image/png"},
                request=httpx.Request("GET", url),
            )

    monkeypatch.setattr("app.routes.httpx.Client", ProxyClient)
    response = authed_client.get(
        "/api/cover", params={"url": "https://i0.hdslb.com/bfs/archive/demo.jpg"}
    )
    assert response.status_code == 200
    assert seen["proxy"] == "http://proxy.local:8080"


def test_cover_no_proxy_for_non_bilibili(authed_client: TestClient, monkeypatch):
    seen: dict = {}
    _fake_upstream(monkeypatch, b"\x89PNG", "image/png", seen)
    monkeypatch.setattr("app.routes.proxy_pool.is_enabled", lambda: True)
    monkeypatch.setattr("app.routes.proxy_pool.get_proxy", lambda: "http://proxy.local:8080")

    class ProxyClient:
        def __init__(self, *args, **kwargs):
            seen["proxy"] = kwargs.get("proxy")

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url, headers=None):
            return httpx.Response(
                200, content=b"\x89PNG", headers={"content-type": "image/png"},
                request=httpx.Request("GET", url),
            )

    monkeypatch.setattr("app.routes.httpx.Client", ProxyClient)
    response = authed_client.get(
        "/api/cover", params={"url": "https://example.com/a.jpg"}
    )
    assert response.status_code == 200
    assert seen["proxy"] is None
