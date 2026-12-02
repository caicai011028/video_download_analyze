"""鉴权、SSRF 防护与限流测试。"""
from __future__ import annotations

import pytest
from fastapi import HTTPException

from app import security
from app.config import Settings


def test_public_config_is_readable_without_login(client):
    response = client.get("/api/config")
    assert response.status_code == 200
    assert response.json()["password_required"] is True


def test_business_endpoint_requires_login(client, monkeypatch):
    monkeypatch.setattr(security, "_resolve_ips", lambda host: ["93.184.216.34"])
    response = client.post("/api/probe", json={"url": "https://example.com/watch?v=abc"})
    assert response.status_code == 401


def test_login_rejects_wrong_password(client):
    response = client.post("/api/auth/login", json={"password": "wrong"})
    assert response.status_code == 401


def test_login_sets_authenticated_cookie(authed_client):
    response = authed_client.get("/api/auth/status")
    assert response.status_code == 200
    assert response.json()["authenticated"] is True


def test_logout_clears_session(authed_client):
    response = authed_client.post("/api/auth/logout")
    assert response.status_code == 200
    assert authed_client.get("/api/auth/status").json()["authenticated"] is False


def test_session_token_rejects_tampering():
    token = security.create_session_token()
    issued, signature = token.split(".", 1)
    bad_token = f"{issued}.{'0' * len(signature)}"
    assert security.verify_session_token(token) is True
    assert security.verify_session_token(bad_token) is False


@pytest.mark.parametrize(
    "url",
    [
        "ftp://example.com/a.mp4",
        "https://",
        "http://127.0.0.1/a.mp4",
        "http://192.168.1.10/a.mp4",
        "http://169.254.169.254/latest/meta-data",
        "https://example.com:8080/a.mp4",
    ],
)
def test_validate_media_url_blocks_unsafe_urls(monkeypatch, url):
    monkeypatch.setattr(
        security,
        "settings",
        Settings(allow_local_urls=False, access_password="test-password", secret_key="test-secret-key"),
    )
    monkeypatch.setattr(security, "_resolve_ips", lambda host: ["93.184.216.34"])
    with pytest.raises(HTTPException) as exc_info:
        security.validate_media_url(url)
    assert exc_info.value.status_code == 400


def test_validate_media_url_allows_public_https(monkeypatch):
    monkeypatch.setattr(
        security,
        "settings",
        Settings(allow_local_urls=False, access_password="test-password", secret_key="test-secret-key"),
    )
    monkeypatch.setattr(security, "_resolve_ips", lambda host: ["93.184.216.34"])
    assert security.validate_media_url("https://example.com/video/123") == "https://example.com/video/123"


def test_sliding_window_limiter_blocks_excess_requests():
    limiter = security.SlidingWindowLimiter(limit=2)
    limiter.check("127.0.0.1")
    limiter.check("127.0.0.1")
    with pytest.raises(HTTPException) as exc_info:
        limiter.check("127.0.0.1")
    assert exc_info.value.status_code == 429


def test_heavy_limiter_is_configurable():
    limiter = security.SlidingWindowLimiter(limit=1)
    limiter.check("10.0.0.1")
    with pytest.raises(HTTPException) as exc_info:
        limiter.check("10.0.0.1")
    assert exc_info.value.status_code == 429
