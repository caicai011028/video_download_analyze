"""pytest 公共夹具。"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

os.environ["ACCESS_PASSWORD"] = "test-password"
os.environ["SECRET_KEY"] = "test-secret-key"
os.environ["ALLOW_LOCAL_URLS"] = "false"
os.environ["RATE_LIMIT_PER_MINUTE"] = "200"
# 隔离本地 .env：测试不得读到真实密钥，也不得调用外部 AI 接口
os.environ["OPENAI_API_KEY"] = ""
os.environ["AI_BASE_URL"] = "https://api.test.invalid/v1"
os.environ["AI_MODEL"] = "test-model"
# 下载测试不需要真实 ffmpeg，但要让 ffmpeg 前置检查通过
_FFMPEG_STUB = Path(tempfile.gettempdir()) / "whalesave-test-ffmpeg"
_FFMPEG_STUB.write_bytes(b"")
os.environ["FFMPEG_LOCATION"] = str(_FFMPEG_STUB)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture()
def client() -> TestClient:
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def authed_client(client: TestClient) -> TestClient:
    response = client.post("/api/auth/login", json={"password": "test-password"})
    assert response.status_code == 200
    return client
