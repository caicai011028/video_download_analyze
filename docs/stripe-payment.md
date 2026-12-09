# Stripe 会员支付说明

## 功能概览

Pro 会员为人民币 **¥9.9 永久买断**，通过 Stripe Checkout Session 一次性支付。支付成功后服务端（webhook 或 Mock 回调）开通 VIP，前端展示的会员状态来自 `/api/membership/status`，不可通过修改本地存储伪造。

权益门禁（服务端权威判断）：

| 功能 | 免费用户 | Pro 会员 |
| --- | --- | --- |
| 单视频基础下载 | 可用 | 可用 |
| 批量下载 / 播放列表 | 需 Pro | 无限 |
| 指定清晰度（高清格式） | 需 Pro | 可用 |
| 字幕提取 | 需 Pro | 可用 |
| 字幕翻译 | 需 Pro | 可用 |
| ZIP 打包下载 | 需 Pro | 可用 |
| AI 总结 | 每日 10 次（自然日，按用户/IP） | 无限 |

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

真实支付前请确认你的 Stripe 账户支持 CNY 收款；若不支持，需要改用其他币种或支付渠道（属于新需求）。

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

- 站点访问密码仍作为全站入口门槛；JWT 是独立的用户身份层，二者密钥域分离。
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
