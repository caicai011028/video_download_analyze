# Stripe 会员支付说明

## 功能概览

Pro 会员为人民币 **¥9.9 永久买断**，通过 Stripe Checkout Session 一次性支付。支付成功后服务端（webhook 或 Mock 回调）开通 VIP，前端展示的会员状态来自 `/api/membership/status`，不可通过修改本地存储伪造。

## 当前支付渠道状态

| 支付渠道 | 状态 | 说明 |
| --- | --- | --- |
| 银行卡支付（Stripe Checkout） | 已开发完毕 | Mock 离线链路与 Stripe 真实 Checkout Session、webhook 验签、幂等开通均已实现；配置密钥与价格 ID 后即可联调/上线。 |
| 微信支付（Stripe Checkout） | 已开发完毕 | Stripe 托管 Checkout 页面同时展示银行卡与微信支付；二维码由 Stripe 生成，webhook 验签后复用同一幂等开通逻辑。需在 Stripe Dashboard 启用 WeChat Pay 后使用。 |

权益门禁（服务端权威判断）：

| 功能 | 免费用户 | Pro 会员 |
| --- | --- | --- |
| 单视频基础下载 | 每日 10 次（自然日，按用户/IP） | 无限 |
| 批量下载 / 播放列表 | 需 Pro | 无限 |
| 指定清晰度（高清格式） | 需 Pro | 可用 |
| 字幕提取 | 需 Pro | 可用 |
| 字幕翻译 | 需 Pro | 可用 |
| ZIP 打包下载 | 需 Pro | 可用 |
| AI 总结 | 每日 3 次（自然日，按用户/IP） | 无限 |
| 视频学习分析 | 每日 3 次（与 AI 总结独立计数） | 无限 |

## 两种支付模式

### Mock 模式（默认，完全离线）

设置 `PAYMENT_MODE=mock`（`.env` 默认值），无需外网、无需 Stripe 账号或密钥：

1. 登录站点访问密码（若已设置），再注册/登录会员账号。
2. 点击「升级会员」→「立即购买 Pro」，浏览器跳转到 `/?mock_checkout=1&order_id=...`。
3. 页面显示模拟订单与 ¥9.9 价格，点击「模拟支付成功」。
4. 服务端调用与真实 webhook 相同的 `grant_vip()` 开通权益，返回首页后状态显示 Pro 已解锁。
5. 点击「取消支付」则将订单标记为取消，不发权益。

该模式用于本地开发、无外网验收和自动化测试，不产生真实扣款。

### Stripe 模式（真实支付）

1. 注册 Stripe 账号并切换到 **Test mode**。
2. Dashboard → **Products** → 新建一个一次性产品，价格设为 `CNY 9.90`（One time，不是 recurring），复制 `price_...` 填入 `.env` 的 `STRIPE_PRICE_ID_CNY9`。
3. Developers → **API keys** → 复制测试密钥 `sk_test_...` 填入 `STRIPE_SECRET_KEY`。
4. 本地联调：安装 Stripe CLI，执行：
   ```bash
   stripe login
   stripe listen --forward-to localhost:8000/api/membership/webhook
   ```
   将输出中的 `whsec_...` 填入 `STRIPE_WEBHOOK_SECRET`。
   生产部署：Dashboard → Developers → Webhooks → Add endpoint，URL 填 `https://你的域名/api/membership/webhook`，事件选 `checkout.session.completed`，复制签名密钥填入同一变量。
5. `.env` 设 `PAYMENT_MODE=stripe`、`PUBLIC_BASE_URL=https://你的域名`（用于成功/取消回跳），重启服务。
6. 用测试卡 `4242 4242 4242 4242`、任意未来到期日、任意 CVC 支付 `¥9.9`。Stripe 会向 webhook 发送 `checkout.session.completed`，服务端验签通过且金额/币种正确后开通会员。测试模式不扣真钱。

Stripe Checkout 页面同时提供银行卡与微信支付选项，前端无需选择渠道。使用微信支付前，需在 Dashboard → Payment methods 启用 **WeChat Pay**；用户选择微信支付后由 Stripe 展示二维码，扫码并在托管页授权即可。支付回调仍发送至 `/api/membership/webhook`，事件处理与权益开通逻辑不变。

真实支付前请确认你的 Stripe 账户支持 CNY 收款；若不支持，需要改用其他币种或支付渠道（属于新需求）。

## 支付系统流程图

以下流程图覆盖 Mock 离线支付与 Stripe 真实支付两条链路，标注了实际接口路径、关键函数与订单状态变化。

```mermaid
flowchart TD
    A["用户点击「升级会员」<br/>frontend/src/components/ModalStack.vue:35"] --> B["startCheckout()<br/>frontend/src/actions.js:103"]
    B --> C["POST /api/membership/checkout<br/>站点鉴权 + 会员 JWT<br/>router.py:140"]
    C --> D{"已登录?"}
    D -- 否 --> D1["403 请先登录后再购买会员"]
    D -- 是 --> E{"已是 VIP?"}
    E -- 是 --> E1["400 你已经是 Pro 会员，无需重复购买"]
    E -- 否 --> F{"存在 pending 订单且有 checkout_url?<br/>service.find_pending_order()"}
    F -- 是 --> G["复用原 checkout_url 直接返回<br/>router.py:154-160"]
    F -- 否 --> H{"PAYMENT_MODE?"}

    H -- mock --> M1["生成 order_id<br/>checkout_url=/?mock_checkout=1&order_id=...<br/>create_order(status=pending)"]
    M1 --> M2["返回 CheckoutResponse<br/>浏览器跳转本地模拟结账页"]
    M2 --> M3["App.vue 识别 mock_checkout<br/>MockCheckout.vue 展示页面"]
    M3 --> M4{"用户操作"}
    M4 -- 模拟支付成功 --> M5["POST /api/membership/mock/confirm<br/>router.py:207"]
    M5 --> M6{"订单存在且属于当前用户?"}
    M6 -- 否 --> M61["404 订单不存在"]
    M6 -- 是 --> M7{"订单状态"}
    M7 -- paid --> M8["幂等：直接返回当前会员状态"]
    M7 -- canceled / 其他 --> M9["400 订单已取消或已处理"]
    M7 -- pending --> V["grant_vip(order_id=...)<br/>service.py:170"]
    M4 -- 取消 --> MC["POST /api/membership/mock/cancel<br/>cancel_order(): status=canceled<br/>router.py:252"]

    H -- stripe --> S1{"密钥与价格 ID 已配置?"}
    S1 -- 否 --> S11["503 支付尚未配置完成"]
    S1 -- 是 --> S2["生成 order_id<br/>拼接 success_url / cancel_url"]
    S2 --> S3["stripe.checkout.Session.create()<br/>mode=payment, line_items=[price x1]<br/>metadata={user_id, order_id}<br/>idempotency_key=order_id"]
    S3 -- 创建失败 --> S31["502 创建支付会话失败"]
    S3 -- 成功 --> S4["create_order(session_id, checkout_url, order_id)<br/>status=pending"]
    S4 --> S5["返回 Stripe 托管结账页 URL → 浏览器跳转"]
    S5 --> S6["用户在 Stripe 完成支付"]
    S6 --> S7["POST /api/membership/webhook<br/>不挂站点鉴权<br/>router.py:269"]
    S7 --> S8["读取原始 body + Stripe-Signature<br/>Webhook.construct_event() 验签"]
    S8 -- 验签失败 --> S81["400 签名校验失败"]
    S8 -- 成功 --> S9{"event.type==checkout.session.completed<br/>且 payment_status==paid?"}
    S9 -- 否 --> S10["仅返回 received=true，不开通"]
    S9 -- 是 --> SV["grant_vip(session_id, event_id,<br/>amount_total, currency)"]
    S6 -. 浏览器回跳 .-> SR["/?checkout=success|cancel<br/>页面重载后 loadMembership() 刷新会员态"]

    V --> GV1{"金额 == 990 分<br/>币种 == cny?"}
    SV --> GV1
    GV1 -- 否 --> GVX["不开通，返回 False"]
    GV1 -- 是 --> GV2{"event_id 去重<br/>INSERT processed_events"}
    GV2 -- 重复 --> GVX
    GV2 -- 新增成功 --> GV3["UPDATE orders SET status='paid'<br/>WHERE id 或 stripe_session_id 匹配<br/>AND status='pending'"]
    GV3 -- rowcount != 1 --> GVX
    GV3 -- rowcount == 1 --> GV4["UPDATE users SET is_vip = 1"]
    GV4 --> END["返回会员状态 / Pro 功能解锁<br/>require_vip / check_summary_quota 放行"]
```

订单状态流转：

```mermaid
stateDiagram-v2
    [*] --> pending: POST /checkout 创建订单
    pending --> paid: mock/confirm 或 webhook 调用 grant_vip
    pending --> canceled: mock/cancel（仅 Mock 模式）
    paid --> [*]: 已开通 VIP，不发重复权益
    canceled --> [*]: 不发放权益
```

关键实现位置：`app/features/membership/router.py:140`（checkout）、`app/features/membership/router.py:207`（mock/confirm）、`app/features/membership/router.py:252`（mock/cancel）、`app/features/membership/router.py:269`（webhook）、`app/features/membership/service.py:170`（grant_vip）。本地 `.env` 已配置 Stripe 沙盒支付（当前为 `PAYMENT_MODE=stripe`），如需回退可在 `.env` 改回 `PAYMENT_MODE=mock` 并重启；Stripe 取消回跳仅由前端页面处理，不调用服务端取消接口，订单仍保持 `pending` 供下次复用。

## API 列表

| 方法 | 路径 | 鉴权 | 说明 |
| --- | --- | --- | --- |
| POST | `/api/membership/register` | 站点密码 | 邮箱密码注册，设置 JWT Cookie |
| POST | `/api/membership/login` | 站点密码 | 邮箱密码登录 |
| POST | `/api/membership/logout` | 站点密码 | 清除 JWT Cookie |
| GET | `/api/membership/me` | 站点密码 | 当前登录用户 |
| GET | `/api/membership/status` | 站点密码 | VIP 状态、支付模式、今日剩余总结次数 |
| POST | `/api/membership/checkout` | 站点密码 + 登录 | 创建结账会话；已有 pending 订单则复用 |
| POST | `/api/membership/webhook` | Stripe 签名 | 支付回调，验签后幂等开通 |
| POST | `/api/membership/mock/confirm` | 站点密码 + 登录 | 模拟支付成功（仅 Mock） |
| POST | `/api/membership/mock/cancel` | 站点密码 + 登录 | 取消模拟订单（仅 Mock） |

## 安全与幂等设计

- 会员账号登录是全站功能门槛（未登录返回 401）；站点访问密码已留空关闭，JWT 与站点密钥域分离。
- 密码以 PBKDF2-HMAC-SHA256（20 万轮）+ 每用户随机 salt 存储，不明文保存。
- JWT（HS256，30 天有效）存放于 `HttpOnly` + `SameSite=Lax` Cookie，HTTPS 部署请同时设置 `COOKIE_SECURE=true`。
- Checkout Session 带上 `idempotency_key=订单ID`；pending 订单直接复用，避免重复付款。
- Webhook 用原始 body 验签 `Stripe-Signature`，校验 `amount_total == 990`、`currency == 'cny'`；事件 ID 写入 `processed_events` 去重；`grant_vip()` 仅在订单 `status='pending'` 时更新，重复回调不会二次开通。
- 免费额度用 SQLite `usage_daily` 原子 upsert，按 Asia/Shanghai 自然日重置；VIP 判断只查服务端数据库。

## 数据库

默认 SQLite 文件 `data/whalesave.db`（`.gitignore` 已忽略），Docker Compose 挂载 `./data:/app/data` 持久化。表结构见 `app/features/membership/db.py`：

- `users`：账号、密码哈希、VIP 标志
- `orders`：订单、Stripe Session ID、状态、金额
- `processed_events`：已处理 webhook 事件（幂等）
- `usage_daily`：每日总结用量

单容器单 worker 部署下可可靠工作；若未来横向扩展为多 worker，SQLite 的事务/原子 upsert 仍可保证幂等，但建议评估专用数据库。

## 验收要点

```powershell
.\.venv\Scripts\python -m pytest -q
cd frontend; npm run build
```

浏览器（`PAYMENT_MODE=mock`）：站点登录 → 注册账号 → 免费用户连续 10 次总结后第 11 次被拦截 → 购买 Pro → 模拟支付成功 → 批量下载/字幕/翻译/无限总结全部可用 → 刷新后权益保持。
