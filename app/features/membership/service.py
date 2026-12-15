"""会员体系业务服务：密码、JWT、订单、权益开通、每日配额。"""
from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
import sqlite3
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import jwt

from . import db
from .config import config

_EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
_PBKDF2_ROUNDS = 200_000
# 中国全境自 1991 年起全年使用 UTC+8，无固定时区数据库依赖
_SHANGHAI = timezone(timedelta(hours=8))
PRODUCT_AMOUNT_CENTS = 990
PRODUCT_CURRENCY = "cny"


@dataclass(frozen=True)
class User:
    id: str
    email: str
    is_vip: bool
    created_at: float


class MembershipError(Exception):
    """会员业务错误，detail 直接返回给前端。"""

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _PBKDF2_ROUNDS)
    return f"pbkdf2_sha256${_PBKDF2_ROUNDS}${base64.b64encode(salt).decode()}${base64.b64encode(digest).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, rounds, salt_b64, digest_b64 = stored.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(digest_b64)
        actual = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt, int(rounds)
        )
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def _row_to_user(row: sqlite3.Row) -> User:  # type: ignore[name-defined]
    return User(
        id=str(row["id"]),
        email=str(row["email"]),
        is_vip=bool(row["is_vip"]),
        created_at=float(row["created_at"]),
    )


def register(email: str, password: str) -> User:
    normalized = (email or "").strip().lower()
    if not _EMAIL_RE.match(normalized) or len(normalized) > 254:
        raise MembershipError("请输入有效的邮箱地址")
    if len(password or "") < 8:
        raise MembershipError("密码至少需要 8 位字符")

    user_id = uuid.uuid4().hex
    try:
        with db.connection() as conn:
            conn.execute(
                "INSERT INTO users(id, email, password_hash, is_vip, created_at) VALUES (?, ?, ?, 0, ?)",
                (user_id, normalized, hash_password(password), time.time()),
            )
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    except sqlite3.IntegrityError as exc:  # type: ignore[name-defined]
        raise MembershipError("该邮箱已注册，请直接登录") from exc
    return _row_to_user(row)


def login(email: str, password: str) -> User:
    normalized = (email or "").strip().lower()
    with db.connection() as conn:
        row = conn.execute("SELECT * FROM users WHERE email = ?", (normalized,)).fetchone()
    # 未注册时也做一次哈希校验，减少用户名枚举的时间差
    stored = row["password_hash"] if row else hash_password(secrets.token_hex(16))
    if not verify_password(password or "", stored) or row is None:
        raise MembershipError("邮箱或密码错误")
    return _row_to_user(row)


def get_user(user_id: str) -> User | None:
    with db.connection() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return _row_to_user(row) if row else None


def create_access_token(user_id: str) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "iat": now,
        "exp": now + timedelta(days=config.jwt_ttl_days),
    }
    return jwt.encode(payload, config.jwt_secret_key, algorithm="HS256")


def decode_access_token(token: str) -> User | None:
    try:
        payload = jwt.decode(token, config.jwt_secret_key, algorithms=["HS256"])
        user_id = payload.get("sub")
        if not isinstance(user_id, str):
            return None
    except jwt.PyJWTError:
        return None
    return get_user(user_id)


def generate_order_id() -> str:
    """预先生成订单 ID，用于 Stripe idempotency_key。"""
    return uuid.uuid4().hex


def find_pending_order(user_id: str) -> sqlite3.Row | None:  # type: ignore[name-defined]
    with db.connection() as conn:
        return conn.execute(
            "SELECT * FROM orders WHERE user_id = ? AND status = 'pending' ORDER BY created_at DESC LIMIT 1",
            (user_id,),
        ).fetchone()


def create_order(
    user_id: str,
    session_id: str | None = None,
    checkout_url: str | None = None,
    order_id: str | None = None,
) -> str:
    """创建待支付订单；session_id 为空表示 Mock 模式。"""
    order_id = order_id or uuid.uuid4().hex
    with db.connection() as conn:
        conn.execute(
            "INSERT INTO orders(id, user_id, stripe_session_id, status, amount, checkout_url, created_at) "
            "VALUES (?, ?, ?, 'pending', ?, ?, ?)",
            (order_id, user_id, session_id, PRODUCT_AMOUNT_CENTS, checkout_url, time.time()),
        )
    return order_id


def cancel_order(order_id: str, user_id: str) -> None:
    with db.connection() as conn:
        conn.execute(
            "UPDATE orders SET status = 'canceled' WHERE id = ? AND user_id = ? AND status = 'pending'",
            (order_id, user_id),
        )


def grant_vip(
    *,
    order_id: str | None = None,
    session_id: str | None = None,
    event_id: str | None = None,
    amount: int | None = None,
    currency: str | None = None,
) -> bool:
    """幂等开通 VIP：仅当订单处于 pending 且金额/币种正确时生效。

    返回 True 表示本次真正开通，False 表示重复事件/订单已处理/校验失败。
    """
    if amount is not None and amount != PRODUCT_AMOUNT_CENTS:
        return False
    if currency is not None and currency.lower() != PRODUCT_CURRENCY:
        return False

    with db.connection() as conn:
        if event_id:
            try:
                conn.execute(
                    "INSERT INTO processed_events(event_id, created_at) VALUES (?, ?)",
                    (event_id, time.time()),
                )
            except sqlite3.IntegrityError:  # type: ignore[name-defined]
                return False

        if order_id:
            cursor = conn.execute(
                "UPDATE orders SET status = 'paid', paid_at = ? "
                "WHERE id = ? AND status = 'pending'",
                (time.time(), order_id),
            )
        elif session_id:
            cursor = conn.execute(
                "UPDATE orders SET status = 'paid', paid_at = ? "
                "WHERE stripe_session_id = ? AND status = 'pending'",
                (time.time(), session_id),
            )
        else:
            return False

        if cursor.rowcount != 1:
            return False
        user_id = conn.execute(
            "SELECT user_id FROM orders WHERE id = ?", (order_id,)
        ).fetchone()["user_id"] if order_id else conn.execute(
            "SELECT user_id FROM orders WHERE stripe_session_id = ?", (session_id,)
        ).fetchone()["user_id"]
        conn.execute("UPDATE users SET is_vip = 1 WHERE id = ?", (user_id,))
        return True


def today_key() -> str:
    return datetime.now(_SHANGHAI).strftime("%Y-%m-%d")


def _consume_feature_quota(user_key: str, feature: str, limit: int) -> tuple[bool, int]:
    """原子扣减指定功能的当日次数。返回 (是否允许, 剩余次数)。"""
    day = today_key()
    with db.connection() as conn:
        conn.execute(
            "INSERT INTO usage_daily(user_key, feature, day, count) VALUES (?, ?, ?, 1) "
            "ON CONFLICT(user_key, feature, day) DO UPDATE SET count = count + 1",
            (user_key, feature, day),
        )
        count = conn.execute(
            "SELECT count FROM usage_daily WHERE user_key = ? AND feature = ? AND day = ?",
            (user_key, feature, day),
        ).fetchone()["count"]
    return count <= limit, max(0, limit - int(count))


def _remaining_feature_quota(user_key: str, feature: str, limit: int) -> int:
    with db.connection() as conn:
        row = conn.execute(
            "SELECT count FROM usage_daily WHERE user_key = ? AND feature = ? AND day = ?",
            (user_key, feature, today_key()),
        ).fetchone()
    return max(0, limit - int(row["count"])) if row else limit


def consume_summary_quota(user_key: str, limit: int) -> tuple[bool, int]:
    """原子扣减当日总结次数。VIP 不调用本函数。"""
    return _consume_feature_quota(user_key, "summary", limit)


def remaining_summary_quota(user_key: str, limit: int) -> int:
    return _remaining_feature_quota(user_key, "summary", limit)


def consume_learning_quota(user_key: str, limit: int) -> tuple[bool, int]:
    """原子扣减当日视频学习次数。VIP 不调用本函数。"""
    return _consume_feature_quota(user_key, "learning", limit)


def remaining_learning_quota(user_key: str, limit: int) -> int:
    return _remaining_feature_quota(user_key, "learning", limit)


def consume_download_quota(user_key: str, limit: int) -> tuple[bool, int]:
    """原子扣减当日基础下载次数。VIP 不调用本函数。"""
    return _consume_feature_quota(user_key, "download", limit)


def remaining_download_quota(user_key: str, limit: int) -> int:
    return _remaining_feature_quota(user_key, "download", limit)
