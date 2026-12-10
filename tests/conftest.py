"""pytest 公共夹具。"""
from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

os.environ["ACCESS_PASSWORD"] = "test-password"
os.environ["SECRET_KEY"] = "test-secret-key"
os.environ["ALLOW_LOCAL_URLS"] = "false"
os.environ["RATE_LIMIT_PER_MINUTE"] = "2000"
os.environ["HEAVY_RATE_LIMIT_PER_MINUTE"] = "2000"
os.environ["PAYMENT_MODE"] = "mock"
os.environ["STRIPE_SECRET_KEY"] = ""
os.environ["STRIPE_WEBHOOK_SECRET"] = ""
os.environ["STRIPE_PRICE_ID_CNY9"] = ""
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


@pytest.fixture(autouse=True)
def _reset_daily_quota():
    """每个用例独立配额，避免测试间串扰。"""
    from app.features.membership import db as membership_db

    with membership_db.connection() as conn:
        conn.execute("DELETE FROM usage_daily")
    yield


@pytest.fixture()
def client() -> TestClient:
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def authed_client(client: TestClient) -> TestClient:
    response = client.post("/api/auth/login", json={"password": "test-password"})
    assert response.status_code == 200
    email = f"authed-{os.getpid()}-{time.time_ns()}@example.com"
    response = client.post(
        "/api/membership/register", json={"email": email, "password": "password123"}
    )
    assert response.status_code == 200
    return client


def _member_client(prefix: str, make_vip: bool) -> TestClient:
    client = TestClient(app)
    assert client.post("/api/auth/login", json={"password": "test-password"}).status_code == 200
    email = f"{prefix}-{os.getpid()}-{time.time_ns()}@example.com"
    response = client.post(
        "/api/membership/register", json={"email": email, "password": "password123"}
    )
    assert response.status_code == 200
    if make_vip:
        user_id = response.json()["user"]["id"]
        from app.features.membership import db as membership_db

        with membership_db.connection() as conn:
            conn.execute("UPDATE users SET is_vip = 1 WHERE id = ?", (user_id,))
    return client


@pytest.fixture()
def vip_client() -> TestClient:
    """登录站点密码 + 会员账号，并在数据库中开通 VIP。"""
    return _member_client("vip", make_vip=True)


@pytest.fixture()
def free_client() -> TestClient:
    """登录站点密码 + 免费会员账号。"""
    return _member_client("free", make_vip=False)
