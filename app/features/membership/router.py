"""会员与支付 API 路由。"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse

from ... import security as core_security
from . import db, service
from .config import config
from .deps import TOKEN_COOKIE, get_current_user, require_member, user_key
from .models import (
    AuthResponse,
    CheckoutResponse,
    LoginRequest,
    MembershipStatus,
    MockConfirmRequest,
    RegisterRequest,
    UserView,
)

logger = logging.getLogger("whalesave.membership")

router = APIRouter(
    prefix="/api/membership",
    tags=["membership"],
    dependencies=[Depends(core_security.rate_limit)],
)


def _user_view(user: service.User) -> UserView:
    return UserView(
        id=user.id, email=user.email, is_vip=user.is_vip, created_at=user.created_at
    )


def _set_token_cookie(response: Response, user: service.User) -> None:
    response.set_cookie(
        TOKEN_COOKIE,
        service.create_access_token(user.id),
        max_age=config.jwt_ttl_days * 86400,
        httponly=True,
        samesite="lax",
        secure=settings_cookie_secure(),
        path="/",
    )


def settings_cookie_secure() -> bool:
    from ...config import settings

    return settings.cookie_secure


@router.post(
    "/register",
    response_model=AuthResponse,
)
def register(payload: RegisterRequest, response: Response) -> AuthResponse:
    user = service.register(payload.email, payload.password)
    _set_token_cookie(response, user)
    return AuthResponse(authenticated=True, user=_user_view(user))


@router.post(
    "/login",
    response_model=AuthResponse,
)
def login(payload: LoginRequest, response: Response) -> AuthResponse:
    user = service.login(payload.email, payload.password)
    _set_token_cookie(response, user)
    return AuthResponse(authenticated=True, user=_user_view(user))


@router.post(
    "/logout",
    response_model=AuthResponse,
    dependencies=[Depends(require_member)],
)
def logout(response: Response) -> AuthResponse:
    response.delete_cookie(TOKEN_COOKIE, path="/")
    return AuthResponse(authenticated=False)


@router.get(
    "/me",
    response_model=AuthResponse,
)
def me(user: service.User | None = Depends(get_current_user)) -> AuthResponse:
    return AuthResponse(
        authenticated=user is not None, user=_user_view(user) if user else None
    )


@router.get(
    "/status",
    response_model=MembershipStatus,
)
def status(
    request: Request,
    user: service.User | None = Depends(get_current_user),
    key: str = Depends(user_key),
) -> MembershipStatus:
    remaining = (
        config.free_daily_summary_limit
        if user and user.is_vip
        else service.remaining_summary_quota(key, config.free_daily_summary_limit)
    )
    download_remaining = (
        config.free_daily_download_limit
        if user and user.is_vip
        else service.remaining_download_quota(key, config.free_daily_download_limit)
    )
    return MembershipStatus(
        authenticated=user is not None,
        user=_user_view(user) if user else None,
        is_vip=bool(user and user.is_vip),
        payment_mode="mock" if config.is_mock else "stripe",
        price_cents=service.PRODUCT_AMOUNT_CENTS,
        currency=service.PRODUCT_CURRENCY,
        daily_summary_limit=config.free_daily_summary_limit,
        summary_remaining=remaining,
        daily_download_limit=config.free_daily_download_limit,
        download_remaining=download_remaining,
    )


def _base_url(request: Request) -> str:
    if config.public_base_url:
        return config.public_base_url
    return str(request.base_url).rstrip("/")


@router.post(
    "/checkout",
    response_model=CheckoutResponse,
    dependencies=[Depends(require_member)],
)
def checkout(
    request: Request,
    user: service.User | None = Depends(get_current_user),
) -> CheckoutResponse:
    if user is None:
        raise HTTPException(status_code=403, detail="请先登录后再购买会员")
    if user.is_vip:
        raise HTTPException(status_code=400, detail="你已经是 Pro 会员，无需重复购买")

    pending = service.find_pending_order(user.id)
    if pending and pending["checkout_url"]:
        return CheckoutResponse(
            checkout_url=str(pending["checkout_url"]),
            order_id=str(pending["id"]),
            mode="mock" if config.is_mock else "stripe",
        )

    if config.is_mock:
        order_id = service.generate_order_id()
        checkout_url = f"/?mock_checkout=1&order_id={order_id}"
        service.create_order(user.id, checkout_url=checkout_url, order_id=order_id)
        return CheckoutResponse(
            checkout_url=checkout_url,
            order_id=order_id,
            mode="mock",
        )

    if not config.stripe_secret_key or not config.stripe_price_id_cny9:
        raise HTTPException(status_code=503, detail="支付尚未配置完成，请联系管理员")

    import stripe  # 延迟导入：Mock 模式无需安装 Stripe SDK

    stripe.api_key = config.stripe_secret_key
    order_id = service.generate_order_id()
    base_url = _base_url(request)
    success_url = f"{base_url}/?checkout=success&session_id={{CHECKOUT_SESSION_ID}}"
    cancel_url = f"{base_url}/?checkout=cancel"
    try:
        session = stripe.checkout.Session.create(
            line_items=[{"price": config.stripe_price_id_cny9, "quantity": 1}],
            mode="payment",
            client_reference_id=user.id,
            metadata={"user_id": user.id, "order_id": order_id},
            payment_method_types=["card", "wechat_pay"],
            payment_method_options={"wechat_pay": {"client": "web"}},
            success_url=success_url,
            cancel_url=cancel_url,
            idempotency_key=order_id,
        )
    except Exception as exc:
        logger.error("创建 Stripe Checkout Session 失败: %s", type(exc).__name__)
        raise HTTPException(status_code=502, detail="创建支付会话失败，请稍后重试") from exc

    service.create_order(
        user.id,
        session_id=str(session.id),
        checkout_url=str(session.url),
        order_id=order_id,
    )
    return CheckoutResponse(
        checkout_url=str(session.url), order_id=order_id, mode="stripe"
    )


@router.post(
    "/mock/confirm",
    response_model=MembershipStatus,
    dependencies=[Depends(require_member)],
)
def mock_confirm(
    payload: MockConfirmRequest,
    request: Request,
    user: service.User | None = Depends(get_current_user),
    key: str = Depends(user_key),
) -> MembershipStatus:
    """离线测试：模拟支付成功回调，复用与真实 webhook 相同的开通逻辑。"""
    if not config.is_mock:
        raise HTTPException(status_code=404, detail="未启用 Mock 支付模式")
    if user is None:
        raise HTTPException(status_code=403, detail="请先登录后再支付")

    with db.connection() as conn:
        order = conn.execute(
            "SELECT * FROM orders WHERE id = ? AND user_id = ?", (payload.order_id, user.id)
        ).fetchone()
    if order is None:
        raise HTTPException(status_code=404, detail="订单不存在")
    if order["status"] == "paid":
        pass
    elif order["status"] != "pending":
        raise HTTPException(status_code=400, detail="订单已取消或已处理")
    else:
        service.grant_vip(order_id=payload.order_id)

    current = service.get_user(user.id) or user
    return MembershipStatus(
        authenticated=True,
        user=_user_view(current),
        is_vip=current.is_vip,
        payment_mode="mock",
        price_cents=service.PRODUCT_AMOUNT_CENTS,
        currency=service.PRODUCT_CURRENCY,
        daily_summary_limit=config.free_daily_summary_limit,
        summary_remaining=config.free_daily_summary_limit,
        daily_download_limit=config.free_daily_download_limit,
        download_remaining=config.free_daily_download_limit,
    )


@router.post(
    "/mock/cancel",
    response_model=AuthResponse,
    dependencies=[Depends(require_member)],
)
def mock_cancel(
    payload: MockConfirmRequest,
    user: service.User | None = Depends(get_current_user),
) -> AuthResponse:
    if not config.is_mock:
        raise HTTPException(status_code=404, detail="未启用 Mock 支付模式")
    if user is None:
        raise HTTPException(status_code=403, detail="请先登录")
    service.cancel_order(payload.order_id, user.id)
    return AuthResponse(authenticated=True, user=_user_view(user))


@router.post("/webhook")
async def webhook(request: Request) -> JSONResponse:
    """Stripe Webhook：验签 + 幂等 + 金额校验后开通会员。不挂站点鉴权。"""
    if config.is_mock:
        return JSONResponse({"received": True, "mode": "mock"})
    if not config.stripe_webhook_secret:
        raise HTTPException(status_code=503, detail="Webhook 尚未配置")

    import stripe  # 延迟导入

    payload = await request.body()
    sig_header = request.headers.get("stripe-signature")
    try:
        event = stripe.Webhook.construct_event(
            payload, sig_header, config.stripe_webhook_secret
        )
    except Exception as exc:
        logger.warning("Stripe webhook 验签失败: %s", type(exc).__name__)
        raise HTTPException(status_code=400, detail="Webhook 签名校验失败") from exc

    if event["type"] == "checkout.session.completed":
        session = event["data"]["object"]
        if session.get("payment_status") == "paid":
            granted = service.grant_vip(
                session_id=str(session.get("id")),
                event_id=str(event.get("id")),
                amount=session.get("amount_total"),
                currency=session.get("currency"),
            )
            logger.info("Stripe 支付开通结果: granted=%s", granted)
    return JSONResponse({"received": True})
