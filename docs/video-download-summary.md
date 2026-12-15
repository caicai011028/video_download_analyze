# 视频下载功能总结

## 功能范围

用户粘贴视频链接后，可解析标题、封面、时长、清晰度与字幕语言，选择格式下载单个视频，或提交多条链接/播放列表批量下载，并通过页面链接取回文件或 ZIP 包。下载引擎封装 `yt-dlp`，不修改开源项目源码；不引入数据库，任务状态保存在进程内存，文件落在本地目录。

- 解析：`POST /api/probe` 返回标题、封面、时长、格式列表与字幕语言；封面由 `/api/cover` 后端代理并注入 `Referer`，规避站点防盗链。
- 单视频下载：选择清晰度、查看实时进度、取消任务；慢速线路可自动切换，落盘后校验文件大小。
- 批量下载：多链接提交、播放列表展开、并发队列、逐条进度、多文件自动打包 ZIP。
- 平台适配：B 站走 yt-dlp 通用解析；抖音支持免 Cookie 直连与用户 Cookie 兜底；腾讯视频支持 m3u8 多线路测速与失败重试。

## 架构与调用链

```text
frontend/src/components/HeroSection.vue
  → frontend/src/composables/useDownload.js
  → app/routes.py  →  app/services/task_service.py
  → app/services/ytdlp_service.py  →  python -m yt_dlp 子进程
产物由 app/services/file_service.py 统一管理
```

| 环节 | 关键位置 | 行为 |
| --- | --- | --- |
| 提交任务 | `app/routes.py` `download()` | 校验链接数量、播放列表上限与 SSRF，调用任务服务创建任务 |
| 展开队列 | `app/services/task_service.py` `create()` | `flatten()` 展开播放列表，后台线程执行任务 |
| 调度执行 | `app/services/task_service.py` `_run()` | 信号量限制全局并发，进度回调节流 0.1 秒，完成后写入学习任务元数据 |
| 链接规范化 | `app/services/ytdlp_service.py` `normalize_media_url()` | 处理抖音分享短链、`modal_id` 与腾讯视频链接格式 |
| 解析 | `app/services/ytdlp_service.py` `probe()` | 抖音免 Cookie 优先；否则按用户 Cookie / 全局 Cookie / 匿名顺序执行 yt-dlp 解析 |
| 下载 | `app/services/ytdlp_service.py` `download_one()` | 转换抖音直链格式、探测 ffmpeg、组装 yt-dlp 命令并执行 |
| 运行控制 | `app/services/ytdlp_service.py` `_run_download()` | 解析进度百分比、慢速线路切换、取消检测、产物选取与大小校验 |
| 取回文件 | `app/routes.py` `get_file()` | 单文件直出；多文件或 `?archive=1` 时由 `file_service.build_archive()` 打包 ZIP |

`app/config.py` 负责加载 `.env` 与配置项，`app/security.py` 负责鉴权、SSRF 校验与限流。前端为独立 Vue3 + Vite 工程（`frontend/`），开发时 `/api` 代理到后端，生产构建产物由 FastAPI 同源托管；原生前端 `static/` 保留作回退。

## 三平台实现要点

### B 站

走 yt-dlp 通用解析链路，不引入平台专用解析器。封面因防盗链无法直接由浏览器加载，统一经 `/api/cover` 后端代理并携带 `Referer` 请求头，响应限制为图片且不超过 5MB。解析与封面代理均有 pytest 用例覆盖。

### 抖音

- `app/services/douyin_service.py` 优先走免 Cookie 公开单视频解析：调用平台公开详情接口，按码率生成格式，播放地址限制在白名单主机内；生成 `douyin-direct:<aweme_id>:<index>` 格式 ID，下载时还原为直链。
- 支持 `v.douyin.com`、`vt.douyin.com`、`www.iesdouyin.com/share/video/<ID>` 等短链与带文案的分享文本，展开后的重定向同样限制在抖音白名单主机内。
- 免 Cookie 解析不可用时回退 yt-dlp；用户可粘贴自己的 Cookie（JSON、`k=v; k2=v2`、Netscape 三种格式），服务端写入临时文件供本次请求使用，结束后立即删除，不记录、不回显、不上传第三方。
- 图集、实况或风控严格的作品不在免 Cookie 范围内，会提示用户改用 Cookie 兜底。

### 腾讯视频

识别 `v.qq.com/x/page/...` 与 `v.qq.com/x/cover/.../<ID>` 链接。探测阶段并发拉取多条 m3u8 线路并按实测下载速度排序；下载阶段首选线路失败后自动切换下一条重试。封面缺失时用 `puui.qpic.cn` 规则兜底。线路不可达时会切换或给出明确失败提示。

## 配置与产物

关键配置在 `app/config.py` 定义，示例见 `.env.example`；`.env` 已被 `.gitignore` 忽略，进程环境变量优先级更高。

| 配置 | 默认值 | 说明 |
| --- | --- | --- |
| `DOWNLOAD_DIR` / `TMP_DIR` | `downloads/` / `tmp/` | 下载产物与临时文件目录 |
| `MAX_CONCURRENT_TASKS` / `MAX_BATCH_URLS` | 2 / 20 | 全局下载并发数与单批链接上限 |
| `MAX_FILE_SIZE_MB` / `PLAYLIST_LIMIT_MAX` | 2048 / 50 | 单文件大小与播放列表条数上限 |
| `PROBE_TIMEOUT_SECONDS` / `DOWNLOAD_TIMEOUT_SECONDS` | 30 / 1800 | 解析与下载超时（秒） |
| `TASK_TTL_HOURS` / `CLEANUP_INTERVAL_MINUTES` | 24 / 60 | 任务有效期与清理周期 |
| `FFMPEG_LOCATION` | 自动检测 | 显式路径 → 系统 PATH → `imageio-ffmpeg` 自带可执行文件 |
| `YTDLP_COOKIES_FILE` | 空 | 管理员可选的全局 Cookie 兜底文件，普通用户无需配置 |

产物路径：

- `downloads/<task_id>/`：任务文件，命名模板 `%(autonumber)s_%(title)s.%(ext)s`。
- `downloads/<task_id>/metadata.json`：下载成功后写入的学习任务元数据，不计入可下载文件与 ZIP。
- `tmp/<task_id>.zip`：多文件打包结果；`tmp/cookie-<uuid>.txt`：一次性的 Cookie 临时文件，用后删除。
- `/api/files/{task_id}`：取回单文件或 ZIP；任务过期后由清理任务删除产物。

## 相关接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `POST` | `/api/probe` | 解析标题、封面、时长、格式与字幕语言 |
| `GET` | `/api/cover?url=...` | 代理视频封面图片，仅图片且限 5MB |
| `POST` | `/api/download` | 创建下载任务，支持多链接与播放列表 |
| `GET` | `/api/tasks/{task_id}` | 查询任务与逐条进度 |
| `POST` | `/api/tasks/{task_id}/cancel` | 取消任务 |
| `GET` | `/api/files/{task_id}` | 获取单文件；多文件时打包 ZIP，可用 `?archive=1` 强制打包 |

完整的接口清单与鉴权说明见项目根目录 `README.md`。

## 安全边界

- 仅接受 http/https 链接，默认 80/443 端口；拦截内网、环回、链路本地与云元数据地址，防范 SSRF。
- 访问密码通过 HMAC 签名 Cookie 维持会话，HttpOnly + SameSite=Lax；全接口与解析/下载类接口分别限流。
- 下载任务限制并发数、单文件大小、播放列表条数与有效期；过期任务和文件定期清理。
- 文件名安全化处理，文件访问只通过任务 ID 与后端生成的下载链接完成。
- Cookie 仅用于当前请求，临时文件用后即删；不内置任何平台 Cookie，不破解 DRM、付费墙或版权保护机制。
- 仅下载有权保存的内容；合规提示由 `COMPLIANCE_NOTICE` 配置并展示在下载区与页脚。

## 测试覆盖

运行命令：

```powershell
.\.venv\Scripts\python -m pytest -q
```

下载相关用例分布：

- `tests/test_download_integration.py`：本地 HTTP 直链的 probe → download → 取文件闭环，Cookie 不回显。
- `tests/test_ytdlp_service.py`：解析结果清洗、进度跟踪与文件返回、抖音短链展开、腾讯线路测速排序与失败重试、临时 Cookie 清理。
- `tests/test_douyin_service.py`：免 Cookie 解析、图集拒绝、直链还原与重定向白名单。
- `tests/test_task_service.py`：并发队列、取消任务、ZIP 打包与安全文件名。
- `tests/test_security.py`、`tests/test_config.py`、`tests/test_cover.py`：SSRF 与限流、ffmpeg 探测、封面代理。

本次文档沉淀时实测：`154 passed, 1 warning`，警告来自 Starlette TestClient 对 `httpx` 的弃用提示，不影响功能。

## 已知边界

- 站点支持范围以 yt-dlp 能力为准；需要登录、Cookie 或存在反爬限制的站点可能失败，页面会给出明确提示。
- 抖音免 Cookie 解析只覆盖公开单视频，图集、实况或风控严格的作品需回退 yt-dlp 或由用户提供 Cookie。
- 腾讯视频线路探测依赖公开线路可用性，线路不可达时自动切换或明确失败。
- 服务重启后内存中的任务状态清空，但已落盘文件保留；生产部署需按需清理过期产物。
