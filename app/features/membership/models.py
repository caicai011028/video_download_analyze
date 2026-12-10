"""会员扩展的数据模型。"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class RegisterRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=8, max_length=128)


class LoginRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=1, max_length=128)


class UserView(BaseModel):
    id: str
    email: str
    is_vip: bool
    created_at: float


class AuthResponse(BaseModel):
    authenticated: bool
    user: UserView | None = None


class MembershipStatus(BaseModel):
    authenticated: bool
    user: UserView | None = None
    is_vip: bool = False
    payment_mode: Literal["mock", "stripe"] = "mock"
    price_cents: int = 990
    currency: str = "cny"
    daily_summary_limit: int = 3
    summary_remaining: int = 3
    daily_download_limit: int = 10
    download_remaining: int = 10


class CheckoutResponse(BaseModel):
    checkout_url: str
    order_id: str
    mode: Literal["mock", "stripe"]


class MockConfirmRequest(BaseModel):
    order_id: str = Field(min_length=1, max_length=128)
