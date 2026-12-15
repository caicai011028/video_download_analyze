# 鲸存 WhaleSave

一个轻量的视频下载工作台：Vue3 前端 + FastAPI 后端 + yt-dlp 封装，无数据库，可本地运行或部署到公网服务器。

> 当前阶段：下载核心与智能工具已完成（字幕提取、总结、翻译及本地降级）；已接入 SQLite 用户账号 + Stripe 会员购买，支持完全离线的 Mock 支付测试。剩余端到端验收与真实收款配置。

## 快速启动

```powershell
# Windows
.\scripts\start.ps1
```

```bash
# Linux / macOS
bash scripts/start.sh
```

启动后端后：

- 后端仅提供 API（8000 端口不再托管页面，访问根路径返回 404）
- API 文档：<http://localhost:8000/docs>
- 健康检查：<http://localhost:8000/healthz>
- 页面请通过前端开发服务器访问：<http://localhost:5173>

也可以手动启动后端：

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

## 前端开发（Vue3）

前端为独立 Vite 工程，位于 `frontend/`，通过 `/api` 代理访问后端，保持同源 Cookie 鉴权。

```powershell
cd frontend
npm install
npm run dev
```

开发地址：<http://localhost:5173>，API 自动代理到 <http://127.0.0.1:8000>。

生产构建：

```powershell
cd frontend
npm run build
```

构建产物在 `frontend/dist/`，后端启动时会自动优先托管该目录；若 `dist` 不存在，则回退到原生前端 `static/`，便于快速回滚。Docker 镜像在构建阶段自动执行前端构建，单容器同源部署，无需额外配置 CORS。

## 配置

复制 `.env.example` 为 `.env` 并按需要设置；应用启动时会自动读取项目根目录的 `.env`（该文件已被 `.gitignore` 忽略）。已存在的进程环境变量优先级更高，因此部署平台注入或终端 `$env:` 设置的变量不会被覆盖。修改 `.env` 后需重启服务。

关键变量：

| 变量 | 说明 |
| --- | --- |
| `ACCESS_PASSWORD` | 站点访问密码；当前已留空关闭，功能改用会员账号登录门禁 |
| `SECRET_KEY` | 签名 Cookie 密钥，生产环境必须替换为随机长字符串 |
| `COOKIE_SECURE` | HTTPS 部署时设为 `true` |
| `TRUST_PROXY` | 反向代理后设为 `true`，才会读取 `X-Forwarded-For` |
| `CORS_ALLOW_ORIGINS` | 可选：前后端分两个服务部署时的前端来源白名单，逗号分隔；单容器同源部署留空 |
| `MAX_CONCURRENT_TASKS` | 全局下载并发数，默认 2 |
| `MAX_BATCH_URLS` | 单次批量链接上限，默认 20 |
| `RATE_LIMIT_PER_MINUTE` | 单 IP 每分钟请求上限，默认 60 |
| `HEAVY_RATE_LIMIT_PER_MINUTE` | 解析/下载/字幕/智能接口额外限流，默认 20/分钟 |
| `CLEANUP_INTERVAL_MINUTES` | 过期任务与文件清理周期，默认 60 分钟 |
| `COMPLIANCE_NOTICE` | 下载区与页脚展示的合规提示文案 |
| `ALLOW_LOCAL_URLS` | 仅本地测试可设为 `true`，公网必须保持 `false` |
| `FFMPEG_LOCATION` | 可选：ffmpeg 可执行文件或目录；留空时自动使用系统 PATH 或项目自带的 ffmpeg |
| `YTDLP_COOKIES_FILE` | 可选兜底：全局 yt-dlp Cookie 文件路径；普通用户无需关心，可在网页粘贴自己的 Cookie |
| `PROBE_TIMEOUT_SECONDS` / `DOWNLOAD_TIMEOUT_SECONDS` | 解析与下载超时，默认 30 秒 / 1800 秒 |
| `OPENAI_API_KEY` / `AI_BASE_URL` / `AI_MODEL` | 可选智能服务配置 |
| `PAYMENT_MODE` | `mock`（默认，离线测试）或 `stripe`（真实支付） |
| `JWT_SECRET_KEY` / `JWT_TTL_DAYS` | JWT 签名密钥与有效期（天） |
| `DATABASE_PATH` | SQLite 数据库路径，默认 `data/whalesave.db` |
| `FREE_DAILY_SUMMARY_LIMIT` / `FREE_DAILY_DOWNLOAD_LIMIT` | 免费用户每日 AI 总结（默认 3）/ 下载（默认 10）次数 |
| `STRIPE_SECRET_KEY` / `STRIPE_WEBHOOK_SECRET` / `STRIPE_PRICE_ID_CNY9` | 真实 Stripe 支付必填 |

### 抖音链接支持

**普通用户使用步骤**

1. 直接粘贴抖音公开视频链接，或带文案的分享文本；系统会自动识别标准链接与 `v.douyin.com`、`vt.douyin.com`、`www.iesdouyin.com/share/video/<数字ID>` 等分享短链。
2. 点击「解析视频」；公开单视频优先走免 Cookie 自动解析，无需任何配置。
3. 如果出现“该视频暂不可用，请粘贴你的 Cookie 后重试”，在下载区的「抖音解析」框中粘贴自己的 Cookie，再重新解析或下载。

**如何获取自己的 Cookie**

1. 在浏览器扩展商店安装一个 Cookie 插件，例如 Cookie-Editor 或 cookies.txt。
2. 打开抖音网页，进入你想保存的视频页面。
3. 点击插件，选择“复制 Cookie”或“导出为 Netscape 格式”。
4. 回到本站，把复制的内容粘贴到「抖音解析」输入框。插件复制的 JSON、`k=v; k2=v2` 或 Netscape 文本都可以。

Cookie 只保存在当前页面内存中，不写入 localStorage；服务端只把它写入临时文件供本次解析或下载使用，结束后立即删除。项目不会显示、记录、回显或上传 Cookie 给第三方。刷新页面后需要重新粘贴。

**管理员可选兜底**

如需为所有用户提供一个备用 Cookie，可在 `.env` 配置 `YTDLP_COOKIES_FILE`，指向 Netscape 格式的 `cookies.txt`。该配置仅作为用户未提供 Cookie 时的兜底，普通用户无需关心；修改配置后需重启服务。项目不内置或提交 Cookie 文件（`.gitignore` 已忽略 `cookies.txt` 与 `*.cookies.txt`）。

仅下载你有权保存的内容。本项目只处理公开单视频，不访问登录/私密/付费/主页场景，不实现签名绕过、验证码绕过、指纹伪造，不破解 DRM、付费墙或版权保护机制，也不调用第三方解析服务。B 站字幕读取仅调用官方公开字幕轨道接口、只取字幕正文，不读取弹幕内容。

## Docker 部署

镜像内置 ffmpeg 与项目依赖，下载文件通过卷持久化：

```bash
cp .env.example .env
# 必须修改 ACCESS_PASSWORD 与 SECRET_KEY
docker compose up -d --build
```

镜像内由 nginx（对外 `80`，compose 默认映射为主机 `${WEB_PORT:-8080}`）托管前端构建产物，并将 `/api`、`/healthz` 反向代理到容器内 `127.0.0.1:8000` 的后端；后端不再直接对外提供页面。部署后访问 <http://localhost:8080>（或自定义 `WEB_PORT`）。

`docker-compose.yml` 强制要求 `ACCESS_PASSWORD` 和 `SECRET_KEY`，并将 `ALLOW_LOCAL_URLS` 固定为 `false`。后端提供 `/healthz` 健康检查。生产部署务必把 `PUBLIC_BASE_URL` 设为对外访问地址（如 `http://域名:8080`，勿用内部 8000），用于支付回跳。若通过 HTTPS 反向代理访问，请将 `COOKIE_SECURE=true`、`TRUST_PROXY=true`。

本地非 Docker 运行仍可使用 `scripts/start.ps1` 或 `scripts/start.sh`；项目已自带 ffmpeg，无需额外安装。如需改用自定义 ffmpeg，可通过 `FFMPEG_LOCATION` 指定可执行文件或目录。

## 接口结构

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/config` | 前端展示所需配置 |
| GET | `/api/auth/status` | 当前鉴权状态 |
| POST | `/api/auth/login` | 校验访问密码并设置签名 Cookie |
| POST | `/api/auth/logout` | 清除会话 |
| POST | `/api/probe` | 解析视频标题、封面、时长、格式与字幕语言 |
| GET | `/api/cover?url=...` | 代理视频封面图片，规避站点防盗链（仅图片、限 5MB） |
| POST | `/api/download` | 创建下载任务，支持多链接与播放列表 |
| GET | `/api/tasks/{task_id}` | 查询任务与逐条进度 |
| POST | `/api/tasks/{task_id}/cancel` | 取消任务 |
| GET | `/api/files/{task_id}` | 获取单个文件；多文件自动打包 ZIP，也可用 `?archive=1` 强制打包 |
| POST | `/api/subtitles` | 从视频提取字幕轨道与文本片段 |
| POST | `/api/summary` | 视频总结；未配置智能服务时使用本地抽取式摘要 |
| POST | `/api/translate` | 字幕翻译；未配置智能服务时返回原文对照并给出提示 |
| POST | `/api/membership/register` | 邮箱密码注册账号并设置 JWT Cookie |
| POST | `/api/membership/login` | 邮箱密码登录 |
| POST | `/api/membership/logout` | 退出会员账号 |
| GET | `/api/membership/me` | 当前登录用户 |
| GET | `/api/membership/status` | VIP 状态、支付模式、今日剩余总结次数 |
| POST | `/api/membership/checkout` | 创建 Stripe / Mock 结账会话 |
| POST | `/api/membership/webhook` | Stripe 支付回调（验签 + 幂等） |
| POST | `/api/membership/mock/confirm` | 离线模拟支付成功（仅 Mock 模式） |

智能接口优先调用 OpenAI 兼容的 `/chat/completions`；未配置 `OPENAI_API_KEY` 或调用失败时自动降级，并在响应 `notice` 中明确说明。

会员体系使用 SQLite 持久化用户与订单，JWT（HttpOnly Cookie）标识登录态。Pro 会员为 ¥9.9 人民币永久买断，通过 Stripe Checkout Session 一次性支付，webhook 验签 + 幂等开通。批量下载、播放列表、指定清晰度、字幕提取、翻译为 Pro 专属；免费用户每日 10 次下载 + 3 次 AI 总结，两项独立计数。`PAYMENT_MODE=mock`（默认）可在无外网、无密钥的情况下完整测试支付与权益开通流程。详见 [Stripe 会员支付说明](docs/stripe-payment.md)。

## 安全边界

- 仅接受 http/https 链接，拦截内网、环回、链路本地与云元数据地址，防范 SSRF。
- 访问密码使用 HMAC 签名 Cookie，HttpOnly + SameSite=Lax。
- 双层进程内滑动窗口限流：全接口默认 60 次/分钟，解析/下载/字幕/智能接口额外 20 次/分钟。
- 下载任务限制并发数、单文件大小、播放列表条数与任务有效期；过期任务与文件在启动时和运行期间定期清理。
- 文件名安全化处理，文件访问只通过任务 ID 与后端生成的下载链接完成。
- 会员密码使用 PBKDF2-HMAC-SHA256 + 随机 salt，JWT 有效期 30 天并存放 HttpOnly + SameSite=Lax Cookie，与站点访问密码密钥域分离。
- Stripe webhook 强制验签、校验币种与金额（CNY 990 分），通过 `processed_events` 与订单状态条件更新保证幂等，不重复付款也不重复开通。
- 合规提示由 `COMPLIANCE_NOTICE` 配置并下发到前端下载区与页脚；不内置任何平台 Cookie，不破解 DRM、付费墙或版权保护机制。请仅下载有权保存的内容。

## 测试

```powershell
.\.venv\Scripts\python -m pytest -q
```

## 专题文档

- [视频下载功能总结](docs/video-download-summary.md)：架构调用链、三平台适配、配置产物、安全边界与测试覆盖
- [B 站视频结构化总结扩展](docs/structured-summary.md)：字幕来源顺序、总结接口与异步任务配置
- [视频学习工具](docs/video-learning-workbench.md)：四个学习卡片、字幕来源与本地任务元数据
- [Stripe 会员支付说明](docs/stripe-payment.md)：账号配置、Mock 离线测试、真实支付流程与安全设计
- [用户购买会员功能总结](docs/membership-summary.md)：架构调用链、数据表、幂等安全、门禁矩阵与测试覆盖
- [技术经验总结](docs/技术经验总结.md)：跨模块工程实践——yt-dlp 封装、412 错误脱敏、Cookie 安全、SSRF、额度桶、支付幂等、降级与部署
