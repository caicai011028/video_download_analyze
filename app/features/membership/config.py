"""会员扩展独立配置：支付与 JWT 相关环境变量。"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from ...config import BASE_DIR, settings


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int, minimum: int = 1) -> int:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return max(minimum, value)


@dataclass(frozen=True)
class MembershipConfig:
    # JWT 与站点 SECRET_KEY 域分离，未配置时派生一个稳定值，避免默认密钥可伪造
    jwt_secret_key: str = (
        os.getenv("JWT_SECRET_KEY", "").strip()
        or f"whalesave-jwt::{settings.secret_key}"
    )
    jwt_ttl_days: int = _env_int("JWT_TTL_DAYS", 30, 1)
    database_path: Path = Path(
        os.getenv("DATABASE_PATH", "").strip()
        or str(BASE_DIR / "data" / "whalesave.db")
    )
    payment_mode: str = os.getenv("PAYMENT_MODE", "mock").strip().lower()
    stripe_secret_key: str = os.getenv("STRIPE_SECRET_KEY", "").strip()
    stripe_webhook_secret: str = os.getenv("STRIPE_WEBHOOK_SECRET", "").strip()
    stripe_price_id_cny9: str = os.getenv("STRIPE_PRICE_ID_CNY9", "").strip()
    free_daily_summary_limit: int = _env_int("FREE_DAILY_SUMMARY_LIMIT", 3, 1)
    free_daily_learning_limit: int = _env_int("FREE_DAILY_LEARNING_LIMIT", 3, 1)
    free_daily_download_limit: int = _env_int("FREE_DAILY_DOWNLOAD_LIMIT", 10, 1)
    public_base_url: str = os.getenv("PUBLIC_BASE_URL", "").strip().rstrip("/")

    @property
    def is_mock(self) -> bool:
        return self.payment_mode == "mock"


config = MembershipConfig()
