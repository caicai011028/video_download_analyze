"""代理池客户端测试：解析、缓存、失效换新、降级直连。"""
from __future__ import annotations

from dataclasses import replace

import httpx
import pytest

from app.config import settings
from app.services import proxy_pool


@pytest.fixture(autouse=True)
def _reset_cache(monkeypatch):
    # 每个用例独立：启用代理池 + 固定参数 + 清空模块级缓存
    monkeypatch.setattr(
        proxy_pool,
        "settings",
        replace(
            settings,
            proxy_pool_enabled=True,
            proxy_pool_api_url="http://pool.local/get/",
            proxy_pool_api_key="",
            proxy_pool_ttl_seconds=60,
            proxy_pool_timeout_seconds=5,
        ),
    )
    monkeypatch.setattr(proxy_pool, "_cached_proxy", "")
    monkeypatch.setattr(proxy_pool, "_cached_at", 0.0)
    yield


def _fake_api(monkeypatch, responses):
    """按调用顺序返回 (json_data, text) 元组序列。"""
    calls = {"count": 0}

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url, headers=None):
            index = min(calls["count"], len(responses) - 1)
            calls["count"] += 1
            json_data, text = responses[index]
            request = httpx.Request("GET", url)
            if json_data is not None:
                return httpx.Response(200, json=json_data, request=request)
            return httpx.Response(200, text=text, request=request)

    monkeypatch.setattr(proxy_pool.httpx, "Client", FakeClient)
    return calls


def test_parse_json_proxy_field(monkeypatch):
    _fake_api(monkeypatch, [({"proxy": "http://1.2.3.4:8080"}, "")])
    assert proxy_pool.get_proxy() == "http://1.2.3.4:8080"


def test_parse_json_ip_port(monkeypatch):
    _fake_api(monkeypatch, [({"ip": "5.6.7.8", "port": 3128}, "")])
    assert proxy_pool.get_proxy() == "http://5.6.7.8:3128"


def test_parse_plain_text(monkeypatch):
    _fake_api(monkeypatch, [(None, "9.9.9.9:8888")])
    assert proxy_pool.get_proxy() == "http://9.9.9.9:8888"


def test_cache_avoids_repeat_api_calls(monkeypatch):
    calls = _fake_api(monkeypatch, [({"proxy": "http://1.1.1.1:80"}, "")])
    assert proxy_pool.get_proxy() == "http://1.1.1.1:80"
    assert proxy_pool.get_proxy() == "http://1.1.1.1:80"
    assert calls["count"] == 1


def test_mark_bad_fetches_new_proxy(monkeypatch):
    calls = _fake_api(monkeypatch, [
        ({"proxy": "http://1.1.1.1:80"}, ""),
        ({"proxy": "http://2.2.2.2:80"}, ""),
    ])
    first = proxy_pool.get_proxy()
    proxy_pool.mark_bad(first)
    assert proxy_pool.get_proxy() == "http://2.2.2.2:80"
    assert calls["count"] == 2


def test_mark_bad_ignores_other_proxy(monkeypatch):
    calls = _fake_api(monkeypatch, [({"proxy": "http://1.1.1.1:80"}, "")])
    first = proxy_pool.get_proxy()
    proxy_pool.mark_bad("http://9.9.9.9:80")
    assert proxy_pool.get_proxy() == first
    assert calls["count"] == 1


def test_api_error_degrades_to_empty(monkeypatch):
    class FailingClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url, headers=None):
            raise httpx.ConnectError("boom")

    monkeypatch.setattr(proxy_pool.httpx, "Client", FailingClient)
    assert proxy_pool.get_proxy() == ""


def test_disabled_returns_empty(monkeypatch):
    monkeypatch.setattr(proxy_pool, "settings", replace(settings, proxy_pool_enabled=False))
    assert proxy_pool.is_enabled() is False
    assert proxy_pool.get_proxy() == ""


def test_no_api_url_returns_empty(monkeypatch):
    monkeypatch.setattr(
        proxy_pool,
        "settings",
        replace(settings, proxy_pool_enabled=True, proxy_pool_api_url=""),
    )
    assert proxy_pool.is_enabled() is False
    assert proxy_pool.get_proxy() == ""


def _fake_delete_client(monkeypatch, calls, *, fail=False):
    class DeleteClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url, params=None):
            calls.append((url, params))
            if fail:
                raise httpx.ConnectError("boom")

    monkeypatch.setattr(proxy_pool.httpx, "Client", DeleteClient)


def test_mark_bad_releases_proxy_with_bare_host(monkeypatch):
    monkeypatch.setattr(
        proxy_pool,
        "settings",
        replace(settings, proxy_pool_delete_url="http://pool.local/delete"),
    )
    proxy_pool._cached_proxy = "http://1.2.3.4:8080"
    calls = []
    _fake_delete_client(monkeypatch, calls)

    proxy_pool.mark_bad("http://1.2.3.4:8080")

    assert calls == [("http://pool.local/delete", {"proxy": "1.2.3.4:8080"})]
    assert proxy_pool._cached_proxy == ""


def test_mark_bad_without_delete_url_skips_release(monkeypatch):
    monkeypatch.setattr(proxy_pool, "settings", replace(settings, proxy_pool_delete_url=""))
    proxy_pool._cached_proxy = "http://1.2.3.4:8080"
    calls = []
    _fake_delete_client(monkeypatch, calls)

    proxy_pool.mark_bad("http://1.2.3.4:8080")

    assert calls == []
    assert proxy_pool._cached_proxy == ""


def test_mark_bad_ignores_delete_failure(monkeypatch):
    monkeypatch.setattr(
        proxy_pool,
        "settings",
        replace(settings, proxy_pool_delete_url="http://pool.local/delete"),
    )
    proxy_pool._cached_proxy = "http://1.2.3.4:8080"
    calls = []
    _fake_delete_client(monkeypatch, calls, fail=True)

    # 删除接口报错不应向上传播，缓存仍应被清除
    proxy_pool.mark_bad("http://1.2.3.4:8080")

    assert calls == [("http://pool.local/delete", {"proxy": "1.2.3.4:8080"})]
    assert proxy_pool._cached_proxy == ""


def test_mark_bad_other_proxy_does_not_release(monkeypatch):
    monkeypatch.setattr(
        proxy_pool,
        "settings",
        replace(settings, proxy_pool_delete_url="http://pool.local/delete"),
    )
    proxy_pool._cached_proxy = "http://1.2.3.4:8080"
    calls = []
    _fake_delete_client(monkeypatch, calls)

    proxy_pool.mark_bad("http://9.9.9.9:80")

    assert calls == []
    assert proxy_pool._cached_proxy == "http://1.2.3.4:8080"
