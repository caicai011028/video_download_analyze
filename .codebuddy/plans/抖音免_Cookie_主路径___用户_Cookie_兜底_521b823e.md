---
name: 抖音免 Cookie 主路径 + 用户 Cookie 兜底
overview: 抖音公开单视频优先走移动端免签名详情接口实现零 Cookie 解析下载；接口不可用、内容不支持或字段异常时自动回退到用户粘贴 Cookie + yt-dlp，兼顾小白体验与可靠性。
design:
  architecture:
    framework: html
    component: mui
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
    content: 扩展请求模型与路由传递 Cookie
    status: completed
  - id: douyin-service
    content: 新增抖音免 Cookie 详情解析与直链生成
    status: completed
  - id: ytdlp-fallback
    content: 接入主路径回退与临时 Cookie 文件
    status: completed
    dependencies:
      - models-routes-cookie
      - douyin-service
  - id: task-cookie-lifecycle
    content: 任务保存并清理用户 Cookie
    status: completed
    dependencies:
      - ytdlp-fallback
  - id: frontend-cookie-guide
    content: 增加 Cookie 粘贴入口与图文指引
    status: completed
    dependencies:
      - models-routes-cookie
  - id: docs-tests-verify
    content: 补充文档测试并验证用户流程
    status: completed
    dependencies:
      - task-cookie-lifecycle
      - frontend-cookie-guide
---

## User Requirements

云端部署的视频下载服务面向非程序员用户。用户默认不需要接触命令行、配置文件、文件路径或插件。打开网页后，只需粘贴抖音公开视频链接，系统应优先自动解析并下载。

## Product Overview

保持现有网页工作台流程不变，仅增加必要时的辅助入口。公开抖音视频走“免 Cookie 自动解析”路径；当视频不被支持、接口异常或需要授权时，页面再以通俗方式提示用户粘贴自己的 Cookie。全过程不展示技术错误、配置项或路径。

## Core Features

- 公开抖音单视频默认零配置解析，用户无需 Cookie。
- 支持抖音标准链接与分享短链。
- 主路径失败时自动回退到用户粘贴 Cookie 的解析方式。
- 提供简单图文指引，说明如何获取和粘贴 Cookie。
- Cookie 只在本次页面或任务期间使用，不长期保存、不回显、不进入任务详情。
- 不访问登录、私密、付费、主页场景，不绕过验证或版权保护机制。

## Tech Stack Selection

- 后端沿用现有 Python、FastAPI、Pydantic、yt-dlp、httpx。
- 前端沿用现有原生 HTML、CSS、JavaScript，不引入框架。
- 测试沿用 pytest 与 monkeypatch。
- 临时 Cookie 文件使用已忽略的 `tmp/` 目录，不新增依赖。

## Implementation Approach

采用“免 Cookie 主路径 + 用户 Cookie 兜底”的双层策略。

主路径新增 `app/services/douyin_service.py`，负责把标准化后的抖音链接提取为视频 ID，调用移动端详情接口获取公开视频元数据与格式列表，并通过播放地址的重定向取得最终原画地址。下游把该地址交给 yt-dlp 的通用直链下载能力，复用现有进度、取消、文件大小限制和文件落盘流程。

兜底路径保留当前 yt-dlp 流程，并支持用户粘贴 Cookie。服务端把 Cookie 文本标准化为 Netscape 格式，写入唯一临时文件，传给 yt-dlp；请求或任务结束后立即删除。用户 Cookie 优先于全局 `YTDLP_COOKIES_FILE` 兜底配置。

### Key Technical Decisions

- 不采用游客 Cookie 铸造、签名维护、指纹生成方案，避免触碰项目合规边界。
- 不修改 yt-dlp 源码，不依赖未合并 fork。
- 只处理公开单视频；图集、直播、主页、私密、付费内容直接回退或提示。
- 主路径每次解析最多一次详情请求和一次播放地址重定向，时间复杂度为 O(1)。
- 所有最终播放地址继续经过 `security.validate_media_url()` 校验。
- 技术原因只写服务端日志，用户侧只返回通俗提示。

## Implementation Notes

- 当前 `ytdlp_service.py` 已有 `normalize_media_url()`、`cookie_args()`、`_base_command()`、`probe()`、`flatten()`、`download_one()`，应围绕这些入口扩展，避免改写无关流程。
- `_base_command()` 当前固定读取全局 Cookie 文件；需重构为支持显式临时 Cookie 路径，未配置时行为不变。
- `probe()`、`flatten()`、`download_one()` 需先判断抖音链接并尝试免 Cookie 主路径；失败后才按参数中的 Cookie 内容走 yt-dlp。
- `format_id` 使用 `douyin-direct:` 前缀标识免 Cookie 直链；下载时识别该前缀并重新解析出最终播放地址，避免在响应中暴露长链接。
- `TaskView` 不得增加 Cookie 字段；`_Task` 内部字段在任务结束后清空。
- 前端只显示“已粘贴 Cookie”“已清除”等状态，不显示 Cookie 内容。

## Architecture Design

```mermaid
flowchart TD
    A[用户粘贴抖音链接] --> B[URL 安全校验与标准化]
    B --> C{是否抖音公开单视频}
    C -- 是 --> D[移动端详情接口免 Cookie 解析]
    D --> E{解析成功且播放地址合规}
    E -- 是 --> F[返回格式列表]
    F --> G[用户选择清晰度]
    G --> H[yt-dlp 按直链下载]
    E -- 否 --> I{是否有用户 Cookie 或兜底 Cookie}
    I -- 有 --> J[标准化 Cookie 并写临时文件]
    J --> K[yt-dlp 解析下载]
    I -- 无 --> L[显示通俗提示并引导粘贴 Cookie]
```

## Directory Structure

- `app/services/douyin_service.py` # [NEW] 抖音免 Cookie 详情解析、格式映射、播放地址重定向、公开单视频过滤与直链生成。
- `app/services/ytdlp_service.py` # [MODIFY] 接入主路径与兜底路径，新增 Cookie 校验、标准化、临时文件上下文、用户 Cookie 优先逻辑。
- `app/models.py` # [MODIFY] `ProbeRequest` 与 `DownloadRequest` 增加可选 `cookie_content` 字段，`TaskView` 保持不变。
- `app/routes.py` # [MODIFY] 将 `cookie_content` 传入服务层，不回显 Cookie。
- `app/services/task_service.py` # [MODIFY] `_Task` 内部保存 Cookie，`create()` 接收，`_run()` 传递，任务结束清理。
- `app/config.py` # [MODIFY] 为 `yt_dlp_cookies_file` 补充兜底配置说明。
- `static/app.js` # [MODIFY] 增加 Cookie 粘贴框、状态提示、清除按钮、请求携带和错误通俗化。
- `static/index.html` # [MODIFY] 增加 Cookie 粘贴入口与图文指引弹窗，更新通俗话术。
- `static/styles.css` # [MODIFY] 为粘贴框、状态提示和弹窗补充轻量样式。
- `README.md` # [MODIFY] 拆分普通用户步骤与 Cookie 获取步骤，说明隐私边界和合规限制。
- `.env.example` # [MODIFY] 将全局 Cookie 配置标注为可选兜底。
- `tests/test_douyin_service.py` # [NEW] 覆盖详情解析、格式映射、重定向、失败回退条件与 SSRF 校验。
- `tests/test_ytdlp_service.py` # [MODIFY] 覆盖 Cookie 标准化、临时文件清理、主路径回退与错误脱敏。
- `tests/test_task_service.py` # [MODIFY] 覆盖任务内部保存与清理 Cookie，验证任务视图不暴露 Cookie。
- `tests/test_download_integration.py` # [MODIFY] 覆盖请求携带 Cookie 时接口正常且不回显 Cookie。

## Key Code Structures

```python
def validate_cookie_content(content: str | None) -> str | None

def temporary_cookie_file(content: str | None) -> Iterator[Path | None]

def probe(url: str, cookie_content: str | None = None) -> ProbeResult

def download_one(url: str, target_dir: Path, *, cookie_content: str | None = None) -> DownloadOutcome
```