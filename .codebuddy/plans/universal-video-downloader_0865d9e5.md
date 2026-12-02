---
name: universal-video-downloader
overview: 在空目录 d:/video_project 从零搭建一个轻量但可商用的「万能视频下载网站」：原生 HTML/CSS/JS 前端复刻参考站清爽蓝色工具站风格并强化付费引导，Python FastAPI 轻量封装 yt-dlp（不修改开源项目源码），支持单视频/批量下载、字幕与 AI 总结翻译、VIP 演示，并兼顾公网部署的鉴权、限流与安全边界。
design:
  architecture:
    framework: html
  styleKeywords:
    - 云蓝工具站
    - 浅色高级感
    - 渐变主按钮
    - 大圆角卡片
    - 柔和阴影
    - 订阅转化
    - 微动效
    - 响应式
  fontSystem:
    fontFamily: PingFang SC
    heading:
      size: 36px
      weight: 800
    subheading:
      size: 20px
      weight: 600
    body:
      size: 15px
      weight: 400
  colorSystem:
    primary:
      - "#2563EB"
      - "#4F46E5"
      - "#0EA5E9"
    background:
      - "#F8FAFC"
      - "#FFFFFF"
      - "#EEF2FF"
    text:
      - "#0F172A"
      - "#475569"
      - "#FFFFFF"
    functional:
      - "#16A34A"
      - "#DC2626"
      - "#F59E0B"
      - "#DBEAFE"
todos:
  - id: backend-skeleton
    content: 创建 FastAPI 骨架、配置模型、鉴权和统一接口结构
    status: completed
  - id: download-core
    content: 封装下载引擎探测、单视频下载、批量队列与安全校验
    status: completed
    dependencies:
      - backend-skeleton
  - id: frontend-ui
    content: 使用 [skill:agent-browser] 对照参考站实现响应式页面
    status: completed
    dependencies:
      - backend-skeleton
  - id: ai-vip
    content: 实现字幕、总结翻译降级和会员演示交互
    status: completed
    dependencies:
      - download-core
      - frontend-ui
  - id: deploy-security
    content: 完成 Docker 部署、限流清理和合规提示配置
    status: completed
    dependencies:
      - download-core
  - id: test-verify
    content: 用 pytest 和 [skill:playwright-cli] 执行端到端验证
    status: completed
    dependencies:
      - ai-vip
      - deploy-security
  - id: acceptance
    content: 使用 [skill:agent-browser] 截图整理交付说明并请求验收
    status: completed
    dependencies:
      - test-verify
---

## 用户需求

- 搭建一个可通过电脑和手机访问的视频下载网站，用户粘贴链接即可解析并保存视频到本地。
- 支持单个链接下载和多个链接、播放列表的批量下载，解决平台不便下载、限制多、清晰度有限等问题。
- 优先覆盖成熟下载引擎原生支持的主流平台；不内置他人登录凭据，不破解版权保护或付费内容。
- 提供视频字幕、内容总结、字幕翻译等增值能力；无外部智能服务配置时给出可用的本地降级结果和明确提示。
- 提供会员价格卡、权益对比、解锁弹窗和模拟激活码，突出实用价值并引导付费，但不接入真实支付。
- 支持公网部署和两个阶段交付：先人工确认方案，再分步骤开发、自主测试验证，最后提交验收。

## 产品概述

产品是一个清爽、可信赖、偏订阅转化的视频下载工作台。视觉参考“浅色云蓝工具站”风格：大面积留白、蓝色渐变按钮、圆角卡片、柔和阴影、细粒度动效，比参考站更强调“4K 原画、批量处理、手机可存、随时随地”的价值锚点。

## 核心功能

- 链接解析与下载：展示标题、封面、时长、可用格式，用户选择清晰度后下载。
- 批量任务队列：一次提交多个链接或播放列表，统一显示进度、结果和打包入口。
- 字幕与智能工具：提取字幕，生成内容摘要，提供原文和译文对照。
- 会员演示：免费与会员权益对比、价格锚点、解锁弹窗、模拟激活码。
- 公网安全与合规：访问密码、访问频率和资源限制、过期文件清理、版权合规提示。

## 技术栈选择

- 前端：原生 HTML、CSS、JavaScript，无构建链；静态资源由后端直接托管。
- 后端：Python 3.11+，FastAPI，Uvicorn；使用 Pydantic 做请求和响应校验。
- 下载核心：`yt-dlp` 作为 Python 依赖，通过 `python -m yt_dlp` 命令行方式封装，不复制、不修改其源码。
- 依赖工具：ffmpeg 与 ffprobe，用于音视频合并、转封装和字幕处理；Docker 镜像内内置。
- 数据存储：不使用数据库；任务状态和进度保存在内存，文件保存在 `downloads/`，配置来自环境变量。
- 部署：Dockerfile 与 docker-compose.yml；可部署到公网服务器，也可本地启动验证。

## Implementation Approach

采用“静态前端 + 轻量 API + 下载引擎封装”的分层方案。后端只负责链接校验、任务编排、进度聚合、文件分发和智能服务代理；所有平台适配交给成熟开源下载引擎，从而最小化自研风险和维护成本。

关键决策：

- 选择命令行封装而不是 fork 源码：升级依赖即可获得站点适配更新，避免维护庞大的抓取代码。
- 选择无数据库：符合轻量目标，但服务重启后任务队列清空；文件保留，并在 README 明确说明。
- 选择可选智能服务：配置兼容接口时调用真实服务；未配置时使用本地抽取式摘要和基础翻译提示，不伪装成真实 AI。
- 选择前端本地会员状态：首版只做演示和交互验证，不接真实支付，不涉及商户密钥和订单系统。
- 公网场景默认启用访问密码、签名 Cookie、SSRF 校验、并发和大小限制；这是可用性和安全性的必要成本。

性能与可靠性：

- 下载是 I/O 密集型操作；后端全局并发默认 2 个任务，单任务分片并发默认 4，避免打满带宽或被目标站点限流。
- 进度事件按 100 ms 节流写入内存任务对象，避免高频轮询和页面抖动。
- 批量任务顺序或受限并发执行，播放列表设置条目上限，完成后按需生成 ZIP。
- 文件清理任务按过期时间删除 `downloads/` 和 `tmp/` 中的临时文件，避免磁盘无限增长。

## Implementation Notes

- 工作区 `d:/video_project` 已验证为空目录；所有文件均为新增，无需兼容旧代码。
- 本机 Python 3.11.7 和 3.12.3 可用；ffmpeg 与 yt-dlp 未在 PATH，开发阶段通过 pip 依赖和本机 ffmpeg 安装说明解决，Docker 环境内置。
- 已用本机 Edge 无头浏览器访问参考站并截图，确认其视觉结构；实施阶段继续用浏览器验证桌面和手机尺寸。
- 使用固定版本的 yt-dlp 依赖，不自动执行引擎自更新，避免供应链和不可控版本变化。
- URL 仅允许 http 和 https；解析后校验主机不能是环回、私网、链路本地或云元数据地址，降低 SSRF 风险。
- 不提供 Cookie 上传入口；不在日志中打印完整 URL、查询参数、账号信息或文件内容。
- 文件名统一安全化处理，文件访问只能通过任务 ID 和后端生成的下载链接完成。
- 页面和接口必须包含合规提示：仅下载用户有权保存的内容，不用于绕过付费、授权或版权保护机制。

## Architecture Design

```mermaid
flowchart LR
  U[用户浏览器] --> W[静态前端]
  W --> A[FastAPI 网关和鉴权]
  A --> R[API 路由]
  R --> T[内存任务队列]
  T --> Y[yt-dlp 命令行封装]
  Y --> F[下载文件目录]
  T --> S[字幕和智能服务]
  S --> R
  F --> R
  R --> W
```

模块关系：

- `routes.py` 暴露探测、下载、任务查询、文件下载、字幕处理、总结翻译和登录接口。
- `task_service.py` 管理任务生命周期，调用下载封装，解析进度，控制并发和过期清理。
- `ytdlp_service.py` 构造安全命令，解析 JSON 元数据和 stderr 进度，清洗格式列表和输出文件名。
- `ai_service.py` 统一封装兼容接口和本地降级逻辑，前端不直接接触智能服务密钥。
- `security.py` 统一处理访问密码、签名 Cookie、SSRF 校验和简单 IP 限流。
- `file_service.py` 负责安全路径生成、文件存在性校验、ZIP 打包和定期清理。

## Directory Structure

```text
d:/video_project/
├── app/
│   ├── __init__.py                 # [NEW] 应用包标识。
│   ├── main.py                     # [NEW] 创建 FastAPI 应用，挂载静态目录和异常处理器。
│   ├── config.py                   # [NEW] 读取环境变量，集中管理下载目录、并发、大小、密码等配置。
│   ├── models.py                   # [NEW] 定义请求响应模型、任务状态、格式选项等结构。
│   ├── security.py                 # [NEW] 实现登录密码校验、签名 Cookie、URL 安全校验和 IP 限流。
│   ├── routes.py                   # [NEW] 实现 probe、download、task、file、summary、translate、login 等接口。
│   └── services/
│       ├── __init__.py             # [NEW] 服务包标识。
│       ├── ytdlp_service.py        # [NEW] 封装探测、格式解析、下载命令、字幕参数和进度解析。
│       ├── task_service.py         # [NEW] 内存任务队列、任务状态推进、并发控制、取消与超时处理。
│       ├── ai_service.py           # [NEW] 总结和翻译服务，支持兼容接口与本地抽取式降级。
│       └── file_service.py         # [NEW] 文件名安全化、ZIP 打包、文件分发和过期文件清理。
├── static/
│   ├── index.html                  # [NEW] 单页应用结构：导航、Hero、工作台、任务区、会员区、工具区、页脚。
│   ├── styles.css                  # [NEW] 参考站风格视觉系统、响应式布局、渐变按钮、卡片和微动效。
│   └── app.js                      # [NEW] 表单提交、登录、解析、下载、轮询、批量、VIP 和 AI 交互。
├── scripts/
│   ├── start.ps1                   # [NEW] Windows 本地启动脚本，检查依赖并启动 Uvicorn。
│   └── start.sh                    # [NEW] Linux 本地启动脚本，便于服务器快速验证。
├── tests/
│   ├── conftest.py                 # [NEW] pytest 公共夹具，临时目录和配置替身。
│   ├── test_security.py            # [NEW] 覆盖 URL 校验、私网拦截、鉴权和限流逻辑。
│   ├── test_ytdlp_service.py       # [NEW] 通过模拟命令输出验证元数据清洗、格式映射和进度解析。
│   ├── test_task_service.py        # [NEW] 验证任务创建、状态流转、并发上限和失败处理。
│   └── test_ai_service.py          # [NEW] 验证无密钥降级、摘要截断和翻译结果清洗。
├── downloads/                      # [NEW] 运行时生成的下载结果目录，不提交版本控制。
├── tmp/                            # [NEW] 运行时生成的临时文件和打包目录，不提交版本控制。
├── requirements.txt                # [NEW] FastAPI、Uvicorn、yt-dlp、httpx、pytest 等依赖。
├── .env.example                    # [NEW] 环境变量样例：访问密码、AI 配置、限制参数、清理周期。
├── Dockerfile                      # [NEW] Python 运行镜像，安装 ffmpeg 和项目依赖。
├── docker-compose.yml              # [NEW] 端口、环境变量、下载目录挂载和重启策略。
├── .dockerignore                   # [NEW] 排除下载文件、缓存、测试和本地虚拟环境。
├── .gitignore                      # [NEW] 排除缓存、虚拟环境、下载文件、环境变量和临时文件。
└── README.md                       # [NEW] 安装、启动、Docker 部署、环境变量、安全边界和验收说明。
```

## Key Code Structures

```python
from typing import Literal
from pydantic import BaseModel, Field

TaskStatus = Literal["queued", "running", "done", "failed", "canceled"]

class ProbeRequest(BaseModel):
    url: str

class FormatOption(BaseModel):
    format_id: str
    ext: str
    resolution: str | None = None
    vcodec: str | None = None
    acodec: str | None = None
    filesize: int | None = None

class ProbeResult(BaseModel):
    title: str
    thumbnail: str | None = None
    duration: int | None = None
    description: str = ""
    formats: list[FormatOption] = Field(default_factory=list)

class DownloadRequest(BaseModel):
    urls: list[str]
    format_id: str | None = None
    playlist_limit: int = 20
    with_subtitles: bool = False
    auto_subtitles: bool = False
    subtitle_langs: list[str] = Field(default_factory=list)

class TaskItem(BaseModel):
    url: str
    title: str = ""
    status: TaskStatus = "queued"
    progress: float = 0
    message: str = ""
    file_name: str | None = None

class TaskView(BaseModel):
    id: str
    status: TaskStatus
    progress: float
    message: str = ""
    items: list[TaskItem] = Field(default_factory=list)
    download_url: str | None = None
    zip_url: str | None = None
```

## 设计风格

采用“浅色云蓝工具站 + 高级订阅质感”。整体保留参考站的干净、克制和信息密度：浅灰白背景、蓝色强调、圆角大卡片、柔和阴影、细渐变扫描线、淡蓝模糊光斑和呼吸状态点。付费引导通过更明确的价值文案、价格锚点、会员徽章和渐变主按钮体现，避免夸张促销感。

## 页面与区块规划

### 屏幕一：首页下载工作台

- 顶部导航：左侧品牌标识和名称，中间功能入口，右侧登录状态和会员入口，整体轻薄固定。
- Hero 区：大标题“视频下载，一键保存到本地”，蓝色高亮短语；副标题强调高清、批量、手机可存。
- 输入区：大尺寸链接输入框和蓝色渐变解析按钮，下方展示平台支持、安全边界和合规提示。
- 数据胶囊：绿色呼吸点、支持站点数量、今日处理量、最高清晰度等动态或静态价值数据。

### 屏幕二：解析结果与任务队列

- 顶部导航：与首页一致，保证跨区域视觉连续性。
- 视频预览卡：封面、标题、时长、来源、格式标签，形成清晰的信息层级。
- 格式选择区：以紧凑表格展示清晰度、扩展名、音视频信息和文件大小，主推荐格式高亮。
- 批量队列：逐条显示文件名、进度条、状态和结果，支持打包下载入口。

### 屏幕三：会员和智能工具区

- 顶部导航：保持一致，并通过“升级会员”按钮引导。
- 价格卡：免费版与会员版并列，会员版使用蓝色描边和推荐角标，突出批量、高清和智能权益。
- 解锁弹窗：居中玻璃拟态卡片，展示权益清单、模拟激活码输入和明确演示说明。
- 智能工具：字幕、总结、翻译三栏工作台，原文和译文对照展示， placeholders 清晰。

## 交互与响应式

桌面端采用最大宽度约束的居中小网格与四列价值卡；平板降为两列；手机端单列布局，输入框和主按钮全宽，任务区使用吸底快捷操作条。所有按钮具有悬停抬升、按下回弹和焦点环；进度、状态点、卡片入场使用轻量动画。

## Agent Extensions

### Skill

- **agent-browser**
- Purpose: 访问并复核参考站视觉，实施后分别截取桌面和手机尺寸页面，检查布局、配色、卡片层级和动效。
- Expected outcome: 产出参考站风格对照结论，以及本项目的桌面和手机视觉截图，确认设计还原度。
- **playwright-cli**
- Purpose: 对登录、链接解析、选择格式、下载任务、批量队列、会员解锁和智能工具区执行浏览器端到端交互验证。
- Expected outcome: 形成可复现的浏览器测试流程，发现并报告交互、响应式和接口联调问题。

### SubAgent

- **code-explorer**
- Purpose: 在后续需要扩展或定位接口调用链时，快速梳理模块定义、引用关系和影响范围。
- Expected outcome: 提供准确的模块依赖与调用点清单，降低后续改动回归风险。