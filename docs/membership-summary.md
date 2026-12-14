# 用户购买会员功能总结

## 功能概述

将原先纯前端演示的 VIP（明文激活码 + `localStorage`）替换为真实可信的付费会员体系：SQLite 持久化用户与订单，邮箱密码 + JWT 登录，Stripe Checkout 一次性支付 ¥9.9 永久买断，服务端权威校验 VIP 权益并对 Pro 功能做门禁。提供 `PAYMENT_MODE=mock` 离线支付模式，可在无外网、无密钥情况下完整跑通购买与权益开通。

相关文档：付费流程与 Stripe 后台操作步骤见 [Stripe 会员支付说明](stripe-payment.md)。

## 架构与调用链

沿用既有 feature 扩展模式（仿 `app/features/structured_summary/registration.py`），新增 `app/features/membership/`，通过 `app/main.py` 的 `install_membership(app)` 一行挂载，不侵入核心路由。

```
注册/登录  POST /api/membership/register|login  → service.register/login → users 表 → 写 JWT HttpOnly Cookie
购买       POST /api/membership/checkout       → 查 pending 订单 → Stripe Session.create(idempotency_key=订单ID)
支付回调   POST /api/membership/webhook        → construct_event 验签 → grant_vip() → orders + users 更新
离线支付   POST /api/membership/mock/confirm   → 复用 grant_vip()，不访问 Stripe
权益门禁   各业务路由 dependencies              → get_current_user / require_vip / check_summary_quota
```

### 模块文件

| 文件 | 职责 |
| --- | --- |
| `config.py` | 读取 `JWT_*`、`STRIPE_*`、`PAYMENT_MODE`、`DATABASE_PATH`、`FREE_DAILY_SUMMARY_LIMIT`、`FREE_DAILY_LEARNING_LIMIT` |
| `db.py` | sqlite3 连接上下文（线程锁 + 事务）、四张表初始化 |
| `service.py` | 密码哈希、JWT 签发解析、订单管理、`grant_vip()` 幂等开通、每日配额原子计数 |
| `deps.py` | `get_current_user` / `require_vip` / `check_summary_quota` / `check_learning_quota` 依赖 |
| `models.py` | 请求响应 Pydantic 模型 |
| `router.py` | 9 个会员端点 |
| `registration.py` | `install(app)`，初始化建表并挂载路由 |

## 数据表设计

SQLite 文件默认 `data/whalesave.db`（`.gitignore` 忽略，Docker 挂载 `./data:/app/data` 持久化）。

| 表 | 字段 | 用途 |
| --- | --- | --- |
| `users` | `id`(PK), `email`(UNIQUE), `password_hash`, `is_vip`, `created_at` | 账号与 VIP 标志 |
| `orders` | `id`(PK), `user_id`(FK), `stripe_session_id`(UNIQUE), `status`, `amount`, `checkout_url`, `created_at`, `paid_at` | 订单与防重复付款 |
| `processed_events` | `event_id`(PK), `created_at` | webhook 事件幂等去重 |
| `usage_daily` | `user_key`, `feature`, `day`, `count`（联合主键） | 免费用户每日总结配额 |

## 支付实现要点

- **Stripe SDK 用法依据 Context7 最新文档**：`stripe.checkout.Session.create()` 建会话、`stripe.Webhook.construct_event(raw, sig, secret)` 验签、`idempotency_key` 作为请求选项传入。
- **Checkout**：`mode='payment'`，`line_items=[{price: STRIPE_PRICE_ID_CNY9, quantity: 1}]`，`client_reference_id=user_id`，`metadata` 带 `user_id` 与 `order_id`；已有 pending 订单直接复用其 `checkout_url`，不重复创建。
- **Webhook**：用原始 body 验签，签名失败返回 400；只处理 `checkout.session.completed` 且 `payment_status=='paid'`，校验 `amount_total==990`、`currency=='cny'`。
- **Mock 模式**：`/checkout` 返回本地 `/?mock_checkout=1&order_id=...`，前端 `MockCheckout.vue` 展示模拟结账页，确认后走同一 `grant_vip()`；全流程零外网、零密钥。

## 安全与幂等设计

| 关注点 | 实现 |
| --- | --- |
| 防重复付款 | `orders.stripe_session_id` 唯一 + pending 订单复用 + Stripe `idempotency_key=订单ID` |
| 防重复开通 | `processed_events.event_id` 唯一 + `UPDATE orders ... WHERE status='pending'` 条件更新（仅 rowcount==1 才置 VIP） |
| Webhook 伪造 | 原始 body + `Stripe-Signature` 验签，失败 400 |
| 金额篡改 | webhook 校验币种 CNY、金额 990 分，不符不开通 |
| 密码存储 | PBKDF2-HMAC-SHA256，20 万轮 + 每用户随机 salt，不明文 |
| JWT 安全 | HS256 + `exp`（30 天），HttpOnly + SameSite=Lax Cookie（HTTPS 时 Secure），密钥与站点 `SECRET_KEY` 域分离 |
| 双重门槛 | 保留 `ACCESS_PASSWORD` + HMAC 站点 Cookie 作为全站入口，JWT 为独立用户身份层 |
| 配额防绕过 | `usage_daily` 原子 upsert（`ON CONFLICT DO UPDATE`），VIP 与次数以服务端 DB 为准，前端状态不可信 |

## 权益门禁矩阵

新增依赖只挂在具体端点（不挂 router 级），顺序在 `rate_limit_heavy` 之后。

| 功能 | 端点 | 门禁 |
| --- | --- | --- |
| 下载（多链接/播放列表/字幕/指定清晰度） | `POST /api/download` | `require_vip`（单链接基础下载免费） |
| 字幕提取 | `POST /api/subtitles` | `require_vip` |
| 翻译 | `POST /api/translate` | `require_vip` |
| ZIP 打包 | `GET /api/files?archive=1` | `require_vip` |
| 下载（基础单链接） | `POST /api/download` | 免费 10 次/日（VIP 无限；Pro 特性另需 VIP） |
| 视频总结 | `POST /api/summary` | `check_summary_quota`（免费 3 次/日） |
| 结构化总结 | `POST /api/summary/structured` | `check_summary_quota`（与视频总结共用额度） |
| 学习分析 | `POST /api/learning/analyze` | `check_learning_quota`（免费 3 次/日，与总结额度独立） |

免费额度按登录 `user_id` / 未登录 `client_ip`，Asia/Shanghai 自然日 0 点重置；VIP 无限。总结、学习、下载三项额度独立计数，互不挤占。

## 前端改造

- `store.js`：移除 `vip` 布尔与 `localStorage['whalesave_vip']`，改为 `membership` 对象（登录态、用户信息、VIP、支付模式、剩余次数）
- `actions.js`：注册/登录/登出/购买/确认支付；`requireVip()` 改为依据服务端状态
- `ModalStack.vue`：VIP 弹窗改为登录/注册/购买/退出账号；`PricingSection.vue` 价格卡改为「¥9.9 / 永久」胶囊标签
- `MockCheckout.vue`：新增离线模拟结账页
- `static/` 旧前端：停用演示激活码，价格文案同步，`frontend/dist` 存在时优先托管新版
- 改完必须 `npm run build` 更新 `frontend/dist`（后端优先托管该目录）

## 配置与部署

| 变量 | 说明 |
| --- | --- |
| `PAYMENT_MODE` | `mock`（默认，离线）或 `stripe`（真实支付） |
| `JWT_SECRET_KEY` / `JWT_TTL_DAYS` | JWT 签名密钥与有效期（天） |
| `DATABASE_PATH` | SQLite 路径，默认 `data/whalesave.db` |
| `FREE_DAILY_SUMMARY_LIMIT` / `FREE_DAILY_LEARNING_LIMIT` / `FREE_DAILY_DOWNLOAD_LIMIT` | 免费每日总结（默认 3）/ 视频学习分析（默认 3）/ 下载（默认 10）次数，三项独立计数 |
| `PUBLIC_BASE_URL` | Stripe 回跳域名 |
| `STRIPE_SECRET_KEY` / `STRIPE_WEBHOOK_SECRET` / `STRIPE_PRICE_ID_CNY9` | 真实支付必填 |

`requirements.txt` 新增 `PyJWT==2.10.1`、`stripe==12.0.0`（精确锁定风格）。`docker-compose.yml` 透传支付变量并挂载 `./data` 卷。密钥只放 `.env`，不入库、不进镜像。

## 测试与验收

新增 `tests/test_membership.py`（13 个用例），覆盖注册登录、JWT 失效、Mock 购买与幂等、重复付款防护、每日配额、门禁矩阵、webhook 验签与金额校验。`tests/conftest.py` 增加 `free_client` / `vip_client` 夹具并隔离配额。

```powershell
.\.venv\Scripts\python -m pytest -q          # 170 passed（含新增 13 个会员用例）
cd frontend; npm run build                    # 构建通过
```

浏览器端（Edge）端到端验收：站点登录 → 注册 → 免费用户批量下载被拦 → 购买 → 模拟支付成功 → VIP 解锁 → 退出账号 → 刷新保持；控制台 0 errors。Stripe webhook 路径通过打桩验证：重放事件不重复开通、错误金额不开通、坏签名 400。

## 已知边界

- `start.ps1` 启动 uvicorn 未带 `--reload`，后端改动后必须重启进程才生效（曾因此出现注册接口 405）。
- Stripe 中国大陆主体 CNY 收款有资质门槛，测试模式不受影响；生产收款前需确认账户支持 CNY。
- 单容器单 worker 部署可靠；若未来多 worker，SQLite 事务与原子 upsert 仍可保证幂等，但建议评估专用数据库。
- `static/` 是 fallback 前端，功能以 `frontend/dist` 为准；生产必须保留构建产物。
