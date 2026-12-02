# 鲸存 WhaleSave

一个轻量的视频下载工作台：原生前端 + FastAPI + yt-dlp 封装，无数据库，可本地运行或部署到公网服务器。

> 当前阶段：下载核心与智能工具已完成（字幕提取、总结、翻译及本地降级，会员演示交互）。剩余 Docker 部署与安全加固、端到端验收。

## 快速启动

```powershell
# Windows
.\scripts\start.ps1
```

```bash
# Linux / macOS
bash scripts/start.sh
```

启动后访问：

- 首页：<http://localhost:8000>
- API 文档：<http://localhost:8000/docs>
- 健康检查：<http://localhost:8000/healthz>

也可以手动启动：

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

## 配置

复制 `.env.example` 为 `.env` 并按需要设置；应用启动时会自动读取项目根目录的 `.env`（该文件已被 `.gitignore` 忽略）。已存在的进程环境变量优先级更高，因此部署平台注入或终端 `$env:` 设置的变量不会被覆盖。修改 `.env` 后需重启服务。

关键变量：

| 变量 | 说明 |
| --- | --- |
| `ACCESS_PASSWORD` | 公网访问密码；为空时关闭鉴权，仅建议本地开发使用 |
| `SECRET_KEY` | 签名 Cookie 密钥，生产环境必须替换为随机长字符串 |
| `COOKIE_SECURE` | HTTPS 部署时设为 `true` |
| `TRUST_PROXY` | 反向代理后设为 `true`，才会读取 `X-Forwarded-For` |
| `MAX_CONCURRENT_TASKS` | 全局下载并发数，默认 2 |
| `MAX_BATCH_URLS` | 单次批量链接上限，默认 20 |
| `RATE_LIMIT_PER_MINUTE` | 单 IP 每分钟请求上限，默认 60 |
| `HEAVY_RATE_LIMIT_PER_MINUTE` | 解析/下载/字幕/智能接口额外限流，默认 20/分钟 |
| `CLEANUP_INTERVAL_MINUTES` | 过期任务与文件清理周期，默认 60 分钟 |
| `COMPLIANCE_NOTICE` | 下载区与页脚展示的合规提示文案 |
| `ALLOW_LOCAL_URLS` | 仅本地测试可设为 `true`，公网必须保持 `false` |
| `FFMPEG_LOCATION` | ffmpeg 可执行文件目录；合并分离音视频时需要 |
| `PROBE_TIMEOUT_SECONDS` / `DOWNLOAD_TIMEOUT_SECONDS` | 解析与下载超时，默认 30 秒 / 1800 秒 |
| `OPENAI_API_KEY` / `AI_BASE_URL` / `AI_MODEL` | 可选智能服务配置 |

## Docker 部署

镜像内置 ffmpeg 与项目依赖，下载文件通过卷持久化：

```bash
cp .env.example .env
# 必须修改 ACCESS_PASSWORD 与 SECRET_KEY
docker compose up -d --build
```

`docker-compose.yml` 强制要求 `ACCESS_PASSWORD` 和 `SECRET_KEY`，并将 `ALLOW_LOCAL_URLS` 固定为 `false`。服务默认监听 8000 端口，提供 `/healthz` 健康检查。若通过 HTTPS 反向代理访问，请将 `COOKIE_SECURE=true`、`TRUST_PROXY=true`。

本地非 Docker 运行仍可使用 `scripts/start.ps1` 或 `scripts/start.sh`；此时 ffmpeg 需要在本机可用，或通过 `FFMPEG_LOCATION` 指定目录。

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

智能接口优先调用 OpenAI 兼容的 `/chat/completions`；未配置 `OPENAI_API_KEY` 或调用失败时自动降级，并在响应 `notice` 中明确说明。会员权益为前端演示状态（localStorage + 演示激活码），不接入真实支付。

## 安全边界

- 仅接受 http/https 链接，拦截内网、环回、链路本地与云元数据地址，防范 SSRF。
- 访问密码使用 HMAC 签名 Cookie，HttpOnly + SameSite=Lax。
- 双层进程内滑动窗口限流：全接口默认 60 次/分钟，解析/下载/字幕/智能接口额外 20 次/分钟。
- 下载任务限制并发数、单文件大小、播放列表条数与任务有效期；过期任务与文件在启动时和运行期间定期清理。
- 文件名安全化处理，文件访问只通过任务 ID 与后端生成的下载链接完成。
- 合规提示由 `COMPLIANCE_NOTICE` 配置并下发到前端下载区与页脚；不内置任何平台 Cookie，不破解 DRM、付费墙或版权保护机制。请仅下载有权保存的内容。

## 测试

```powershell
.\.venv\Scripts\python -m pytest -q
```
