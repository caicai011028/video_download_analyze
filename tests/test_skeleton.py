"""骨架接口与数据模型冒烟测试。"""
from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from app.config import Settings
from app.models import DownloadRequest, ProbeResult, SummaryRequest


def test_healthz(client):
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_config_exposes_compliance_notice(client):
    response = client.get("/api/config")
    assert response.status_code == 200
    assert response.json()["compliance_notice"]


def test_deployment_files_are_present():
    root = Path(__file__).resolve().parents[1]
    assert (root / "Dockerfile").exists()
    assert (root / ".dockerignore").exists()
    compose = (root / "docker-compose.yml").read_text(encoding="utf-8")
    assert "ACCESS_PASSWORD" in compose
    assert "healthcheck" in compose


def test_probe_returns_structured_result(authed_client, monkeypatch):
    monkeypatch.setattr("app.routes.security._resolve_ips", lambda host: ["93.184.216.34"])
    monkeypatch.setattr(
        "app.routes.ytdlp_service.probe",
        lambda url, **kwargs: ProbeResult(id="abc", title="示例视频"),
    )
    response = authed_client.post("/api/probe", json={"url": "https://example.com/watch?v=abc"})
    assert response.status_code == 200
    assert response.json()["title"] == "示例视频"


def test_batch_limit_is_enforced(authed_client, monkeypatch):
    monkeypatch.setattr("app.routes.security._resolve_ips", lambda host: ["93.184.216.34"])
    urls = ["https://example.com/v/1", "https://example.com/v/2", "https://example.com/v/3"]
    monkeypatch.setattr(
        "app.routes.settings",
        Settings(
            access_password="test-password",
            secret_key="test-secret-key",
            max_batch_urls=2,
        ),
    )
    response = authed_client.post("/api/download", json={"urls": urls})
    assert response.status_code == 400


def test_invalid_json_returns_unified_error(client):
    response = client.post("/api/auth/login", json={"password": ""})
    assert response.status_code == 400
    assert response.json()["detail"] == "请求参数无效"


def test_summary_request_requires_a_source():
    with pytest.raises(ValidationError):
        SummaryRequest()


def test_download_request_accepts_minimal_payload():
    payload = DownloadRequest(urls=["https://example.com/v/1"])
    assert payload.playlist_limit == 20
    assert payload.with_subtitles is False
