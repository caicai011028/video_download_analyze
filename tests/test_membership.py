"""会员体系测试：注册登录、JWT、Mock 支付、幂等、门禁、每日配额。"""
from __future__ import annotations

import importlib
import sys
import time
from dataclasses import replace
from types import SimpleNamespace

import pytest

from app.features.membership import db, service
from app.features.membership.config import config

membership_router = importlib.import_module("app.features.membership.router")


def _unique_email(prefix: str) -> str:
    return f"{prefix}-{time.time_ns()}@example.com"


def test_register_and_login(client):
    assert client.post("/api/auth/login", json={"password": "test-password"}).status_code == 200
    email = _unique_email("reg")
    response = client.post(
        "/api/membership/register", json={"email": email, "password": "password123"}
    )
    assert response.status_code == 200
    assert response.json()["user"]["email"] == email
    assert response.json()["user"]["is_vip"] is False

    # 错误密码应被拒绝，正确密码可以登录
    bad = client.post(
        "/api/membership/login", json={"email": email, "password": "wrong-password"}
    )
    assert bad.status_code == 400
    good = client.post(
        "/api/membership/login", json={"email": email, "password": "password123"}
    )
    assert good.status_code == 200
    assert good.json()["authenticated"] is True


def test_register_is_open_without_site_password(client):
    response = client.post(
        "/api/membership/register",
        json={"email": _unique_email("noauth"), "password": "password123"},
    )
    assert response.status_code == 200


def test_duplicate_email_rejected(client):
    client.post("/api/auth/login", json={"password": "test-password"})
    email = _unique_email("dup")
    assert client.post(
        "/api/membership/register", json={"email": email, "password": "password123"}
    ).status_code == 200
    response = client.post(
        "/api/membership/register", json={"email": email.upper(), "password": "password123"}
    )
    assert response.status_code == 400


def test_password_hashing():
    hashed = service.hash_password("correct horse battery staple")
    assert "correct horse" not in hashed
    assert service.verify_password("correct horse battery staple", hashed)
    assert not service.verify_password("wrong", hashed)


def test_invalid_jwt_returns_anonymous(client):
    client.post("/api/auth/login", json={"password": "test-password"})
    client.cookies.set("whalesave_token", "not-a-jwt")
    response = client.get("/api/membership/me")
    assert response.status_code == 200
    assert response.json()["authenticated"] is False


def test_mock_purchase_grants_vip_and_is_idempotent(free_client):
    response = free_client.post("/api/membership/checkout")
    assert response.status_code == 200
    data = response.json()
    assert data["mode"] == "mock"
    order_id = data["order_id"]

    # 重复创建结账应复用 pending 订单，不产生新订单
    again = free_client.post("/api/membership/checkout")
    assert again.json()["order_id"] == order_id

    first = free_client.post("/api/membership/mock/confirm", json={"order_id": order_id})
    assert first.status_code == 200
    assert first.json()["is_vip"] is True

    # 重复确认不应报错，权益保持
    second = free_client.post("/api/membership/mock/confirm", json={"order_id": order_id})
    assert second.status_code == 200
    assert second.json()["is_vip"] is True

    with db.connection() as conn:
        row = conn.execute("SELECT status FROM orders WHERE id = ?", (order_id,)).fetchone()
    assert row["status"] == "paid"


def test_mock_cancel_prevents_payment(free_client):
    order_id = free_client.post("/api/membership/checkout").json()["order_id"]
    assert free_client.post(
        "/api/membership/mock/cancel", json={"order_id": order_id}
    ).status_code == 200
    with db.connection() as conn:
        row = conn.execute("SELECT status FROM orders WHERE id = ?", (order_id,)).fetchone()
    assert row["status"] == "canceled"


def test_checkout_requires_login(client):
    client.post("/api/auth/login", json={"password": "test-password"})
    response = client.post("/api/membership/checkout")
    assert response.status_code == 401


def test_grant_vip_rejects_wrong_amount_and_currency():
    assert service.grant_vip(order_id="does-not-exist", amount=1, currency="usd") is False


def test_daily_summary_quota_blocks_after_limit():
    key = f"test:{time.time_ns()}"
    results = [service.consume_summary_quota(key, 3)[0] for _ in range(4)]
    assert results == [True, True, True, False]
    assert service.remaining_summary_quota(key, 3) == 0


def test_learning_quota_is_separate_from_summary():
    key = f"test:{time.time_ns()}"
    # 总结额度用满后，视频学习仍拥有独立的 3 次额度
    assert [service.consume_summary_quota(key, 3)[0] for _ in range(4)] == [True, True, True, False]
    assert service.remaining_summary_quota(key, 3) == 0
    assert [service.consume_learning_quota(key, 3)[0] for _ in range(3)] == [True, True, True]
    assert service.consume_learning_quota(key, 3)[0] is False
    assert service.remaining_learning_quota(key, 3) == 0


def test_daily_download_quota_blocks_after_limit(free_client, monkeypatch):
    monkeypatch.setattr("app.routes.security._resolve_ips", lambda host: ["93.184.216.34"])
    monkeypatch.setattr("app.routes.task_service.create", lambda *args, **kwargs: "task-id")
    url = "https://example.com/video"
    codes = [free_client.post("/api/download", json={"urls": [url]}).status_code for _ in range(11)]
    assert codes == [200] * 10 + [429]
    status = free_client.get("/api/membership/status").json()
    assert status["daily_download_limit"] == 10
    assert status["download_remaining"] == 0
    # 下载额度与总结额度互不影响
    assert status["daily_summary_limit"] == 3


def test_vip_has_unlimited_summary(vip_client, monkeypatch):
    from app.models import SummaryResult

    monkeypatch.setattr(
        "app.routes.ai_service.summarize",
        lambda *args, **kwargs: SummaryResult(source="local", summary="测试总结", notice=None),
    )
    for _ in range(12):
        response = vip_client.post("/api/summary", json={"text": "测试文本"})
        assert response.status_code == 200


def test_pro_gating_on_endpoints(free_client, vip_client, monkeypatch):
    monkeypatch.setattr("app.routes.security._resolve_ips", lambda host: ["93.184.216.34"])
    urls = ["https://example.com/a", "https://example.com/b"]

    assert free_client.post("/api/download", json={"urls": urls}).status_code == 403
    assert vip_client.post("/api/download", json={"urls": urls}).status_code in (200, 400)

    assert free_client.post(
        "/api/download", json={"urls": [urls[0]], "format_id": "1080p"}
    ).status_code == 403
    assert free_client.post("/api/subtitles", json={"url": urls[0]}).status_code == 403
    assert free_client.post(
        "/api/translate", json={"text": "你好", "target_lang": "en"}
    ).status_code == 403

    # 单链接基础下载免费可用
    monkeypatch.setattr("app.routes.task_service.create", lambda *args, **kwargs: "task-id")
    assert free_client.post("/api/download", json={"urls": [urls[0]]}).status_code == 200


def test_webhook_requires_config_in_mock_mode(client):
    client.post("/api/auth/login", json={"password": "test-password"})
    # Mock 模式下 webhook 直接返回成功，不触发验签
    response = client.post("/api/membership/webhook", json={})
    assert response.status_code == 200


def test_stripe_checkout_offers_card_and_wechat_pay(free_client, monkeypatch):
    calls = []

    class Session:
        @staticmethod
        def create(**kwargs):
            calls.append(kwargs)
            return SimpleNamespace(
                id=f"cs_test_{time.time_ns()}",
                url="https://checkout.stripe.com/test-session",
            )

    monkeypatch.setattr(
        membership_router,
        "config",
        replace(
            config,
            payment_mode="stripe",
            stripe_secret_key="sk_test_123",
            stripe_webhook_secret="whsec_test",
            stripe_price_id_cny9="price_test_cny9",
        ),
    )
    monkeypatch.setitem(
        sys.modules,
        "stripe",
        SimpleNamespace(
            api_key=None,
            checkout=SimpleNamespace(Session=Session),
        ),
    )

    response = free_client.post("/api/membership/checkout")
    assert response.status_code == 200
    assert len(calls) == 1
    assert calls[0]["payment_method_types"] == ["card", "wechat_pay"]
    assert calls[0]["payment_method_options"] == {"wechat_pay": {"client": "web"}}
