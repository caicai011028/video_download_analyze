"""本地直链端到端验证，不依赖外网。"""
from __future__ import annotations

import http.server
import socketserver
import threading
import time
from pathlib import Path

import pytest

from app.config import Settings
from app.models import ProbeResult
from app.services import ytdlp_service


@pytest.fixture()
def local_media(tmp_path: Path):
    sample = tmp_path / "sample.mp4"
    sample.write_bytes(b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42mp41")

    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(tmp_path), **kwargs)

        def log_message(self, *args):
            pass

    server = socketserver.TCPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}/sample.mp4"
    yield url, sample
    server.shutdown()
    server.server_close()


def test_real_probe_and_download(local_media):
    url, sample = local_media
    result = ytdlp_service.probe(url)
    assert result.id == "sample"

    output_dir = sample.parent / "out"
    outcome = ytdlp_service.download_one(url, output_dir)
    assert outcome.file_path is not None
    assert outcome.file_path.read_bytes() == sample.read_bytes()


def test_download_api_round_trip(local_media, monkeypatch, authed_client):
    url, sample = local_media
    monkeypatch.setattr(
        "app.security.settings",
        Settings(
            access_password="test-password",
            secret_key="test-secret-key",
            allow_local_urls=True,
            max_batch_urls=20,
            playlist_limit_max=50,
            max_file_size_mb=2048,
            rate_limit_per_minute=200,
        ),
    )
    monkeypatch.setattr(
        "app.services.file_service.settings",
        Settings(
            download_dir=sample.parent / "downloads",
            tmp_dir=sample.parent / "tmp",
            access_password="test-password",
            secret_key="test-secret-key",
            allow_local_urls=True,
        ),
    )
    created = authed_client.post("/api/download", json={"urls": [url]})
    assert created.status_code == 200
    task_id = created.json()["task_id"]

    deadline = time.time() + 15
    view = None
    while time.time() < deadline:
        view = authed_client.get(f"/api/tasks/{task_id}").json()
        if view["status"] in {"done", "failed", "canceled"}:
            break
        time.sleep(0.1)
    assert view is not None
    assert view["status"] == "done", view
    response = authed_client.get(f"/api/files/{task_id}")
    assert response.status_code == 200
    assert b"ftypmp42" in response.content


def test_probe_api_does_not_echo_cookie(authed_client, monkeypatch):
    monkeypatch.setattr("app.routes.security._resolve_ips", lambda host: ["93.184.216.34"])
    captured = {}

    def fake_probe(url, **kwargs):
        captured.update(kwargs)
        return ProbeResult(id="v1", title="示例视频")

    monkeypatch.setattr("app.routes.ytdlp_service.probe", fake_probe)
    secret = "msToken=super-secret-cookie"
    response = authed_client.post(
        "/api/probe",
        json={"url": "https://example.com/watch?v=v1", "cookie_content": secret},
    )
    assert response.status_code == 200
    assert secret not in response.text
    assert captured["cookie_content"] == secret


def test_download_api_does_not_echo_cookie(authed_client, monkeypatch):
    monkeypatch.setattr("app.routes.security._resolve_ips", lambda host: ["93.184.216.34"])
    captured = {}

    def fake_create(urls, **kwargs):
        captured.update(kwargs)
        return "task-with-cookie"

    monkeypatch.setattr("app.routes.task_service.create", fake_create)
    secret = "msToken=another-secret-cookie"
    response = authed_client.post(
        "/api/download",
        json={"urls": ["https://example.com/v/1"], "cookie_content": secret},
    )
    assert response.status_code == 200
    assert secret not in response.text
    assert captured["cookie_content"] == secret
