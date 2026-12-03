---
name: 用户自带 Cookie 的抖音解析方案
overview: 改为每位用户在网页上传自己浏览器导出的 Cookie 文件，服务端按请求/任务临时使用并清理，最终用户无需接触配置，但能持续使用自己的授权。
design:
  architecture:
    framework: html
  styleKeywords:
    - 现代简洁
    - 可信赖
    - 轻量卡片
    - 清晰引导
  fontSystem:
    fontFamily: Noto Sans
    heading:
      size: 24px
      weight: 600
    subheading:
      size: 16px
      weight: 600
    body:
      size: 14px
      weight: 400
  colorSystem:
    primary:
      - "#2563EB"
      - "#1D4ED8"
    background:
      - "#FFFFFF"
      - "#F8FAFC"
    text:
      - "#0F172A"
      - "#475569"
    functional:
      - "#16A34A"
      - "#DC2626"
      - "#F59E0B"
todos:
  - id: models-routes-cookie
    content: 增加 Cookie 请求字段并接入路由
    status: pending
  - id: ytdlp-temp-cookie
    content: 实现 Cookie 校验临时文件与命令注入
    status: pending
    dependencies:
      - models-routes-cookie
  - id: task-cookie-lifecycle
    content: 让任务保存并清理用户 Cookie
    status: pending
    dependencies:
      - ytdlp-temp-cookie
  - id: upload-ui
    content: 增加 Cookie 上传控件和图文指引
    status: pending
    dependencies:
      - models-routes-cookie
  - id: frontend-request-errors
    content: 前端携带 Cookie 并过滤技术错误
    status: pending
    dependencies:
      - upload-ui
      - task-cookie-lifecycle
  - id: docs-tests-verify
    content: 补充文档测试并验证用户流程
    status: pending
    dependencies:
      - frontend-request-errors
      - ytdlp-temp-cookie
      - task-cookie-lifecycle
---

## 用户需求

其他人是非程序员，不希望接触命令行、`.env`、文件路径或技术配置。他们只想在网页上按简单指引使用自己的 Cookie，然后粘贴抖音链接即可解析、选择清晰度并下载。管理员不再统一维护长期 Cookie，因为管理员 Cookie 不会长期有效。

## 产品概述

改为每位最终用户使用自己的 Cookie。用户在网页上选择从浏览器导出的 `cookies.txt`，页面读取后随解析和下载请求发送；服务端仅临时使用，不长期保存、不记录日志、不回显。用户侧流程和普通视频下载保持一致。

## 核心功能

- 在网页上传自己的 Netscape 格式 Cookie 文件。
- 提供非程序员可读的图文步骤，说明如何导出 Cookie。
- 抖音标准链接和分享短链解析时优先使用用户 Cookie。
- 下载任务临时持有用户 Cookie，任务结束后清理。
- 对技术错误进行通俗化展示，不暴露配置项或文件路径。

## 技术栈选择

- 后端：沿用现有 Python、FastAPI、Pydantic、yt-dlp、httpx。
- 前端：沿用现有原生 HTML、CSS、JavaScript，不引入新框架或组件库。
- 测试：沿用 pytest、monkeypatch 和现有 FastAPI 测试方式。
- 临时文件：使用现有已忽略的 `tmp/` 目录，不新增依赖。

## 实现方案

采用“用户网页上传 Cookie、前端内存暂存、服务端临时文件使用即删除”的方式。

用户在页面选择 `cookies.txt` 后，前端用 `File.text()` 读取内容并保存在页面内存中；解析和下载请求通过 JSON 字段携带 Cookie 内容。服务端验证格式和大小，写入唯一临时文件，传给 yt-dlp 的 `--cookies` 参数；每次请求或任务结束后立即删除。用户 Cookie 优先级高于可选的全局兜底配置。

关键决策：

- 用户 Cookie 不写入 localStorage，不做长期持久化，刷新页面后需重新选择，降低泄露风险。
- 服务端不记录 Cookie 内容，不把 Cookie 写入响应、任务视图或日志。
- 现有全局 `YTDLP_COOKIES_FILE` 仅作为可选兜底保留，普通用户不需要知道。
- 非抖音链接流程保持不变；用户 Cookie 仅在请求中提供时传递给 yt-dlp。
- 不实现签名算法、验证码绕过、第三方解析服务或任何版权保护绕过。

性能与可靠性：

- Cookie 校验和临时文件创建为常量开销；主要耗时仍是 yt-dlp 解析和下载。
- 单个请求或单个视频下载最多创建一个临时 Cookie 文件，使用 `finally` 确保清理。
- Cookie 内容限制在合理大小内，避免异常大请求占用内存和磁盘。
- 所有重定向和 URL 校验继续复用现有 `security.validate_media_url()` 与抖音短链白名单逻辑。

## 实现注意事项

- `static/app.js` 当前 `api()` 直接抛出后端 `data.detail`，会把技术文案展示给普通用户；需新增统一错误映射函数。
- `renderTasks()` 当前只展示状态，不展示失败原因；需补充经过过滤的任务错误信息。
- `app/services/ytdlp_service.py` 当前 `cookie_args()` 只读取全局配置；需支持显式临时 Cookie 路径。
- `app/services/task_service.py` 的 `_Task` 是内部数据结构，可保存 Cookie 内容用于后台下载，但不得进入 `TaskView`。
- `app/routes.py` 的 `/api/probe` 和 `/api/download` 需接收 `cookie_content` 并传给服务层。
- 日志只记录“用户 Cookie 已使用”或“Cookie 格式无效”等非敏感信息，绝不输出 Cookie 内容。
- Cookie 文件格式校验建议检查 Netscape 头标识，例如 `# Netscape HTTP Cookie File` 或 `# HTTP Cookie File`。
- 配置说明需明确：Cookie 是用户自己的浏览器凭据，仅发送给当前部署的服务端，项目不上传给第三方。

## 架构设计

解析链路：
用户选择 Cookie 文件和链接，前端读取 Cookie 到内存，请求 `/api/probe`，路由做鉴权、限流和 URL 安全校验，服务层验证 Cookie 并创建临时文件，yt-dlp 使用用户 Cookie 解析，返回前清理临时文件。

下载链路：
用户提交下载时，前端把 Cookie 内容随请求发送，路由创建任务，任务服务把 Cookie 保存在内部任务对象，展开播放列表和下载时传给 yt-dlp；任务结束、取消或异常时清理 Cookie 内存引用和临时文件。

## 目录结构

```text
d:/video_project/
├── app/
│   ├── models.py
│   │   # [MODIFY] 为 ProbeRequest 和 DownloadRequest 增加可选 cookie_content 字段；TaskView 保持不变。
│   ├── routes.py
│   │   # [MODIFY] /api/probe 和 /api/download 接收 cookie_content 并传给服务层，不回显 Cookie。
│   └── services/
│       ├── ytdlp_service.py
│       │   # [MODIFY] 增加 Cookie 内容校验、临时文件上下文、用户 Cookie 优先逻辑；重构 _base_command、_run_json、probe、flatten、download_one。
│       └── task_service.py
│           # [MODIFY] _Task 内部保存 cookie_content，create 接收，flatten 和 download_one 使用，任务结束后清理。
├── static/
│   ├── app.js
│   │   # [MODIFY] 增加 Cookie 文件选择、读取、状态提示、请求携带、错误通俗化和任务失败原因展示。
│   ├── index.html
│   │   # [MODIFY] 增加 Cookie 上传控件、说明文案和图文指引入口。
│   └── styles.css
│       # [MODIFY] 为上传控件、状态提示和教程弹窗补充少量样式，复用现有视觉风格。
├── README.md
│   # [MODIFY] 拆分普通用户使用步骤和 Cookie 导出步骤，说明隐私边界与刷新后需重新选择。
├── .env.example
│   # [MODIFY] 将 YTDLP_COOKIES_FILE 标注为可选兜底配置，普通用户无需关心。
└── tests/
    ├── test_ytdlp_service.py
    │   # [MODIFY] 覆盖 Cookie 校验、临时文件创建与清理、用户 Cookie 优先、错误脱敏。
    ├── test_task_service.py
    │   # [MODIFY] 覆盖任务保存和清理 Cookie，且 TaskView 不暴露 Cookie。
    └── test_download_integration.py
        # [MODIFY] 覆盖请求携带 cookie_content 时接口可正常工作，不回显 Cookie。
```

## 关键代码结构

```python
def validate_cookie_content(content: str | None) -> str | None

@contextmanager
def temporary_cookie_file(content: str | None) -> Iterator[Path | None]

def probe(url: str, cookie_content: str | None = None) -> ProbeResult

def download_one(
    url: str,
    target_dir: Path,
    *,
    cookie_content: str | None = None,
) -> DownloadOutcome
```

## 设计方式

沿用现有官网风格，在首页下载区和解析工作台增加轻量 Cookie 上传入口，不重构页面。面向非程序员使用简单直白的话术，例如“上传我的抖音 Cookie”“按步骤导出 Cookie”，避免展示技术字段名。

## 页面区块

- 首页下载输入区：保留链接输入框和解析按钮，在输入框下增加一行抖音提示和可展开的 Cookie 使用说明。
- Cookie 上传卡片：包含选择文件按钮、已选择文件名、清除按钮和简短状态提示，不显示文件内容。
- 图文指引弹窗：用四步说明如何导出 Cookie，语言通俗，步骤短，支持关闭后继续操作。
- 工作台解析区：保留清晰度选择流程；抖音解析失败时显示通俗提示，引导重新上传或按指引重新导出。
- 任务列表区：失败任务显示经过过滤的原因，例如“抖音解析暂不可用，请重新上传 Cookie 后重试”。