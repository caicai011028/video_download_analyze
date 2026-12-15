---
name: 支持抖音非标准链接解析
overview: 让项目支持 `douyin.com/jingxuan/music?modal_id=<id>` 这类非标准抖音链接：在调用 yt-dlp 前归一化到标准视频链接，并通过部署者提供的游客 Cookie 文件满足抖音 Fresh cookies 要求，同时给出友好错误提示。
todos:
  - id: add-cookie-config
    content: 新增 YTDLP_COOKIE_FILE 配置与文档说明
    status: completed
  - id: normalize-douyin-url
    content: 实现抖音链接归一化与 Cookie 注入
    status: completed
    dependencies:
      - add-cookie-config
  - id: add-error-and-tests
    content: 补充错误提示并完善回归测试
    status: completed
    dependencies:
      - normalize-douyin-url
  - id: verify-douyin-support
    content: 执行测试、接口验证并整理验收说明
    status: completed
    dependencies:
      - add-error-and-tests
---

## 产品概述
为抖音实现独立解析下载模块：用户在前端无需提供 Cookie 或做任何额外操作，后端通过服务端无头浏览器正常访问公开视频页，提取视频信息与播放直链，再流式下载到本地。抖音链路不再调用 yt-dlp；其他平台继续沿用现有 yt-dlp 逻辑，前端界面与 API 响应契约保持不变。

## 核心功能
- 识别抖音长链、分享页链接及带 `modal_id` 的精选/音乐/影视链接，归一化为标准视频链接。
- 使用 Playwright 以普通浏览器行为访问公开视频页，监听页面自身发出的视频详情接口响应或读取页面内嵌数据，获取标题、封面、时长、作者、可用播放地址。
- 对提取到的播放直链执行流式下载，保留进度回调、取消、文件大小限制、安全文件名与现有任务打包链路。
- 对解析结果做短时内存缓存，避免“解析后再下载”重复启动浏览器。
- 遇到登录墙、风控挑战、无公开视频数据等情况时，返回明确中文错误或空字幕提示；不求解、绕过 WAF，不做账号登录，不破解 DRM、付费墙或版权保护机制。
- 仅用于公开且用户有权保存的内容；不实现 `playwm` 字符串替换去水印，直接使用页面返回的播放地址。


## 技术栈选择
- 沿用现有后端：FastAPI、Pydantic 风格配置、`httpx`、`pytest`、`yt-dlp==2026.11.23`。
- 新增 Python `playwright==1.65.3` 与 Chromium 运行时；Docker 构建阶段安装浏览器系统依赖。
- 前端不改：`Workbench.vue`、`useTasks.ts` 与 `frontend/dist/` 均保持不变。
- 不新增数据库，不新增平台 Cookie 文件要求。

## 实现策略
采用“平台分发 + 抖音专用浏览器解析 + 直链流式下载”。核心链路为：接口收到链接并做 SSRF 校验后，由分发层判断是否为抖音；抖音走专用模块，其他平台继续走 yt-dlp。抖音模块用 Playwright 打开公开视频页，监听页面自身请求返回的 `aweme_detail` 数据或读取页面内嵌 JSON，提取播放地址并转换成现有 `ProbeResult`/`FormatOption` 契约；下载阶段用 `httpx` 流式保存文件。

关键决策：
- **分发层集中化**：新增 `media_service.py` 统一承接 `probe/flatten/download_one`，避免路由、任务队列各自判断平台。
- **不使用 yt-dlp 解析抖音**：抖音模块独立实现，避免 yt-dlp 的 Cookie 与签名限制；其他平台零改动。
- **浏览器只做正常访问**：访问首页与公开视频页，依赖页面自身 JavaScript 生成请求；若出现 WAF 挑战或登录要求，直接友好失败，不实现任何求解或绕过逻辑。
- **性能取舍**：每次解析启动浏览器约 1 至 3 秒，是该方案主要瓶颈；通过有界 TTL 缓存解析结果、复用已有重接口限流与下载并发限制降低重复开销。缓存只保存元数据与直链，不保存 Cookie 内容。
- **下载稳定性**：用 `.part` 临时文件、原子替换、Content-Length 预检、分块下载、取消检查与文件大小限制，复用现有任务体验。

## 实现注意事项
- 实施第一步删除临时验证脚本 `d:/video_project/.share_probe.py`。
- 新增配置沿用 `app/config.py` 现有风格：`DOUYIN_BROWSER_ENABLED`、`DOUYIN_BROWSER_TIMEOUT_SECONDS`、`DOUYIN_METADATA_CACHE_TTL_SECONDS`、`DOUYIN_METADATA_CACHE_MAX_ITEMS`。
- 抖音原始 URL、归一化 URL 和提取出的直链都需要经过 `security.validate_media_url()` 或等价的公网地址校验，保持 SSRF 防护边界。
- 日志和错误文案不得输出 Cookie、签名参数、完整直链或大段响应体；错误文案应可操作但不泄露敏感数据。
- `YTDLP_COOKIE_FILE` 保留给非抖音平台的可选场景，但 README 需明确抖音不再需要用户配置 Cookie。
- `ai_service.fetch_subtitles()` 对抖音 URL 不再调用 yt-dlp，可返回空轨道，让 `/api/subtitles` 继续返回现有 notice。
- Docker 镜像需安装 Chromium 与系统依赖；本地 README 需补充 `playwright install chromium` 说明。

## 架构设计
```mermaid
flowchart LR
  U[用户粘贴链接] --> R[routes.py]
  R --> M[media_service.py 平台分发]
  M -->|抖音| D[douyin_service.py]
  D --> N[归一化并校验 URL]
  N --> B[Playwright 访问公开视频页]
  B --> J[提取 aweme_detail 与播放直链]
  J --> C[有界 TTL 元数据缓存]
  J --> S[httpx 流式下载]
  M -->|其他平台| Y[ytdlp_service.py]
  S --> F[downloads 与任务打包]
```

## 目录结构
```text
project-root/
├── app/
│   ├── config.py                         # [MODIFY] 新增抖音浏览器开关、超时、缓存 TTL 与缓存上限配置，沿用现有 Settings 风格。
│   ├── routes.py                         # [MODIFY] /api/probe 改用 media_service.probe；保留鉴权、限流与原始 URL 安全校验。
│   ├── models.py                         # [NO CHANGE] 复用 ProbeResult、FormatOption、TaskView 等现有契约。
│   ├── security.py                       # [NO CHANGE] 复用 validate_media_url 做原始链接、归一化链接和直链校验。
│   └── services/
│       ├── media_service.py              # [NEW] 平台分发层。抖音调用 douyin_service，其他平台调用 ytdlp_service；提供 probe、flatten、download_one。
│       ├── douyin_service.py             # [NEW] 抖音专用模块。负责链接归一化、Playwright 页面访问、视频详情提取、元数据转换、缓存、直链下载、错误映射。
│       ├── ytdlp_service.py              # [MODIFY] 保留给非抖音平台；必要时移除或弱化抖音专用错误文案，避免重复语义。
│       ├── ai_service.py                 # [MODIFY] fetch_subtitles 对抖音 URL 跳过 yt-dlp，返回空轨道；总结/翻译链路保持现有降级逻辑。
│       └── task_service.py               # [MODIFY] create 与下载执行改为调用 media_service.flatten/download_one，保持任务状态与打包流程不变。
├── requirements.txt                      # [MODIFY] 新增 playwright==1.65.3，保留 yt-dlp 与其他固定依赖。
├── Dockerfile                            # [MODIFY] pip 安装后执行 playwright install --with-deps chromium，设置浏览器所需环境变量。
├── docker-compose.yml                    # [MODIFY] backend 环境透传新增抖音模块配置项，保持 tmp 卷挂载。
├── .env.example                          # [MODIFY] 新增 DOUYIN_BROWSER_ENABLED、超时与缓存配置说明。
├── README.md                             # [MODIFY] 更新配置表、本地安装说明、Docker 说明、安全边界与抖音支持范围；明确无需用户提供 Cookie、不绕过 WAF、不使用 playwm 替换。
├── tests/
│   ├── test_config.py                    # [MODIFY] 覆盖新增抖音浏览器配置默认值与环境变量覆盖。
│   ├── test_douyin_service.py            # [NEW] mock Playwright 页面数据与直链，测试归一化、元数据转换、缓存、流式下载、取消、超限与风控失败。
│   ├── test_media_service.py             # [NEW] 测试抖音分发到 douyin_service，其他平台分发到 ytdlp_service。
│   ├── test_task_service.py              # [MODIFY] 更新 patch 目标为 media_service，验证任务链路仍支持进度、取消、打包。
│   └── test_ai_service.py                # [MODIFY] 覆盖抖音字幕返回空轨道、非抖音继续走 yt-dlp 的行为。
└── .share_probe.py                       # [DELETE] 删除前期只读验证临时脚本。
```

## 关键契约
- `media_service.probe(url: str) -> ProbeResult`
- `media_service.flatten(url: str, limit: int) -> list[dict[str, str]]`
- `media_service.download_one(url: str, target_dir: Path, *, format_id: str | None, on_progress, should_cancel) -> DownloadOutcome`

