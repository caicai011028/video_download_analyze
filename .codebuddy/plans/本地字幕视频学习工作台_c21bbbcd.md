---
name: 本地字幕视频学习工作台
overview: 在现有 FastAPI + 静态前端项目中，以新增模块/插件方式实现纯视频学习界面：本地字幕总结、带时间戳转录、思维导图、AI 问答；隐藏下载工作台但保留既有下载代码与接口。
design:
  architecture:
    framework: html
  styleKeywords:
    - 现代玻璃拟态
    - 蓝紫青渐变
    - 清晰信息层级
    - 学习工作台
    - 动态微交互
    - 响应式单页
  fontSystem:
    fontFamily: PingFang SC
    heading:
      size: 30px
      weight: 700
    subheading:
      size: 18px
      weight: 600
    body:
      size: 14px
      weight: 400
  colorSystem:
    primary:
      - "#2563EB"
      - "#7C3AED"
      - "#0EA5E9"
    background:
      - "#F6F8FC"
      - "#FFFFFF"
      - "#EEF2FF"
    text:
      - "#0F172A"
      - "#475569"
      - "#FFFFFF"
    functional:
      - "#16A34A"
      - "#F59E0B"
      - "#DC2626"
      - "#2563EB"
todos:
  - id: finish-step3-apis
    content: 补齐请求模型、注册学习路由、接入 metadata 写入挂接
    status: completed
  - id: verify-step3
    content: 用虚拟环境验证导入与 linter 并汇报第 3 步
    status: completed
    dependencies:
      - finish-step3-apis
  - id: build-learning-ui
    content: 确认后新增纯学习界面脚本与样式插件
    status: completed
    dependencies:
      - verify-step3
  - id: add-tests-docs
    content: 确认后补齐接口测试、文档与配置示例
    status: completed
    dependencies:
      - build-learning-ui
  - id: validate-service
    content: 确认后运行 pytest、重启服务并验收界面与接口
    status: completed
    dependencies:
      - add-tests-docs
---

## User Requirements

用户要求将当前页面重构为纯视频学习界面，只保留 4 个核心功能：视频总结摘要、带时间戳的字幕或转录文本展示、可折叠展开的思维导图、针对当前视频内容的 AI 问答。下载工作台需要在界面上隐藏，但既有下载能力和接口不能破坏。

字幕来源已确认改为本地字幕：只读取已下载任务目录中的 `.vtt` 和 `.srt` 字幕文件，不读取 `.danmaku.xml`，不输入 Cookie，不做 ASR，不调用在线字幕接口。下载时需要新增 `metadata.json`，保存链接与任务 ID 的映射，后续支持仅输入链接自动匹配本地字幕。

## Product Overview

页面是一个单页“视频学习工作台”：顶部提供链接输入或本地字幕任务选择；主体分为摘要、字幕时间轴、思维导图、AI 问答四个区域。用户可在当前任务上下文内连续提问，刷新页面后会话清空。

## Core Features

- 本地字幕扫描：自动列出含 VTT/SRT 的下载任务，排除 `auto` 自动字幕。
- 链接匹配：通过 `metadata.json` 将 BV/av 链接映射到对应本地字幕任务。
- 总结摘要：生成总体概述、核心要点和章节时间戳。
- 字幕展示：按时间顺序展示字幕，点击时间戳可跳转视频。
- 思维导图：基于章节和要点生成树状结构，支持点击展开和收起。
- AI 问答：围绕当前总结和字幕上下文回答，上下文仅在当前页面生命周期内有效。
- 过程要求：每一步执行前需要用户确认，完成后汇报并等待下一步确认。

## Tech Stack Selection

沿用现有项目技术栈：

- 后端：FastAPI、Pydantic v2、httpx、Python 标准库。
- 前端：原生 HTML、CSS、JavaScript，不引入组件库或前端构建工具。
- 字幕来源：本地文件 `downloads/{task_id}/*.vtt`、`*.srt`。
- 测试：pytest，统一使用项目虚拟环境 `d:/video_project/.venv/Scripts/python.exe`。
- 启动：继续通过 `scripts/start.ps1`，不切换系统 Python。

## Implementation Approach

采用“功能包内部补完 + 前端插件覆盖 + 下载流程最小挂接”的方案。

当前第 1 步文档复核和第 2 步本地字幕核心模块已完成。现在需要继续第 3 步剩余工作，然后依次完成界面、测试和验收。

核心策略：

1. 后端新增 `/api/learning/subtitle-tasks`、`/api/learning/analyze`、`/api/learning/ask`，完全独立于旧 `/api/summary`。
2. 分析服务通过本地字幕任务读取字幕，复用现有分片总结、结构化 JSON 解析和本地降级能力。
3. 分析结果返回 `context_id`、摘要结果和完整带时间戳字幕，避免问答时重复上传完整字幕。
4. AI 问答使用服务端内存上下文存储，前端只保存 `context_id` 和当前会话消息。
5. 下载成功流程仅新增一次 `metadata.json` 写入，不改动 yt-dlp 调用参数和下载主流程。
6. 前端新增独立脚本和样式，页面加载后隐藏下载工作台并注入纯学习界面。

性能与可靠性：

- 本地任务扫描复杂度为任务数乘字幕文件数，读取元数据而非字幕全文；适合当前本地目录规模。
- 问答上下文按 `context_id` 缓存，AI 请求只发送受长度限制的字幕片段和历史消息。
- 通过 `LEARNING_QA_MAX_CONTEXT_CHARS`、`LEARNING_QA_MAX_HISTORY`、`LEARNING_CONTEXT_TTL_MINUTES` 控制成本与内存占用。
- 分包后仍需保持旧 `/api/summary`、下载、字幕、翻译、会员演示接口不变。

## Implementation Notes

- 当前明确缺口：
- `learning_models.py` 缺少 `LearningAnalyzeRequest`。
- `learning_router.py` 尚未注册到 `registration.py`。
- `task_service.py` 下载成功后尚未调用 `write_metadata()`。
- 只读取 `.vtt` 和 `.srt`，排除文件名含 `auto` 的自动字幕，绝不读取 `.danmaku.xml`。
- `metadata.json` 写入不得影响媒体文件打包和清理；写入失败不应导致下载任务失败。
- AI 未配置或调用失败时，问答返回字幕关键词匹配片段，并携带清晰提示。
- 日志只记录任务 ID、字幕条数、上下文状态，不记录字幕全文、API Key 或 Cookie。
- 保持开闭原则：不修改 `app.js`、`styles.css`、旧下载路由和旧总结路由。

## Architecture Design

```mermaid
flowchart TD
    UI[学习界面插件] --> API1[GET /api/learning/subtitle-tasks]
    UI --> API2[POST /api/learning/analyze]
    UI --> API3[POST /api/learning/ask]
    API1 --> Catalog[local_catalog 扫描下载目录]
    API2 --> LearnService[learning_service 分析服务]
    API3 --> LearnService
    LearnService --> Catalog
    LearnService --> SubtitleSource[本地 VTT/SRT 解析]
    LearnService --> SummaryService[结构化总结服务]
    LearnService --> ContextStore[临时上下文存储]
    TaskService[下载任务完成] --> Metadata[写入 metadata.json]
    Metadata --> Catalog
```

## Directory Structure Summary

当前实现需在已有功能包内补完接口，并新增纯学习界面插件、测试和文档。既有业务文件只保留最小挂接。

```text
d:/video_project/
├── app/
│   ├── main.py
│   │   # [KEEP] 保留现有 install_structured_summary(app) 注册钩子。
│   ├── services/
│   │   └── task_service.py
│   │       # [MODIFY] 下载成功且存在 succeeded 项时，调用 write_metadata(task_id, urls, title)。写入失败静默降级，不影响下载结果。
│   └── features/structured_summary/
│       ├── learning_config.py
│       │   # [KEEP] 已新增。学习问答与上下文配置。
│       ├── learning_models.py
│       │   # [MODIFY] 补充 LearningAnalyzeRequest，字段包含 url、download_task_id、max_length；保持本地字幕二选一校验在路由层显式完成。
│       ├── context_store.py
│       │   # [KEEP] 已新增。context_id 对应临时字幕和摘要上下文。
│       ├── local_catalog.py
│       │   # [KEEP] 已新增。扫描 VTT/SRT、读写 metadata、按 BV/av 匹配任务。
│       ├── learning_service.py
│       │   # [KEEP OR MINOR FIX] 已新增。实现本地字幕分析、字幕时间轴构建和 AI 问答；必要时修正异常提示与边界。
│       ├── learning_router.py
│       │   # [MODIFY] 修正学习接口依赖与响应；等待注册。
│       ├── registration.py
│       │   # [MODIFY] install(app) 同时注册旧 router 和新增 learning_router。
│       ├── models.py
│       │   # [KEEP] 保留旧结构化总结模型。
│       ├── service.py
│       │   # [KEEP] 复用结构化总结、时间戳格式化和本地降级。
│       ├── subtitle_source.py
│       │   # [KEEP] 复用本地任务字幕读取与 VTT/SRT 时间轴解析。
│       └── router.py
│           # [KEEP] 旧 /api/summary 接口保持不变。
├── static/
│   ├── index.html
│   │   # [MODIFY] 在现有结构化总结脚本之后新增 video-learning.css 和 video-learning.js 引用。
│   ├── js/
│   │   └── video-learning.js
│   │       # [NEW] 隐藏下载工作台，注入纯学习界面；完成任务选择或链接分析；渲染摘要、字幕、思维导图和问答。
│   └── css/
│       └── video-learning.css
│           # [NEW] 学习工作台布局、卡片、时间轴、可折叠导图、聊天气泡和响应式样式。
├── tests/
│   ├── test_local_catalog.py
│   │   # [NEW] 覆盖 VTT/SRT 扫描、auto 排除、metadata 读写、链接匹配。
│   ├── test_learning_service.py
│   │   # [NEW] 覆盖本地任务解析、分析响应、字幕时间轴、AI 问答与本地降级。
│   ├── test_learning_router.py
│   │   # [NEW] 覆盖 /api/learning/* 接口、鉴权、错误提示与 OpenAPI 可见性。
│   └── test_task_metadata_hook.py
│       # [NEW] 覆盖下载成功后 metadata.json 写入且不破坏原任务状态。
├── docs/
│   └── video-learning-workbench.md
│       # [NEW] 说明功能边界、字幕来源、metadata 格式、接口、配置和验收步骤。
├── .env.video-learning.example
│   # [NEW] LEARNING_* 配置项示例。
└── e2e-video-learning.yaml

# [NEW] 学习界面端到端验收快照。

## 设计风格

采用现代深色与浅色对比的学习工作台视觉：浅色玻璃卡片、蓝紫青渐变点缀、柔和阴影和清晰信息层级。页面为桌面端单页布局，顶部为品牌与输入控制区，底部为状态栏；原下载工作台由插件隐藏。

## 页面与区块

### 顶部导航与输入区

左侧显示视频学习工作台品牌，中间输入 B 站链接或选择本地字幕任务，右侧显示分析按钮和 AI 状态。

### 摘要区

作为 P0 核心区域突出显示，使用大卡片展示总体概述、核心要点和章节时间戳；要点支持快速复制到问答输入框。

### 字幕时间轴区

左侧或独立面板展示带时间戳的字幕列表，支持滚动浏览和搜索过滤；点击时间戳跳转到源视频对应时间。

### 思维导图区

以中心主题和分支节点展示章节结构，节点可点击折叠展开；使用纯 CSS 和 SVG 连线，不引入第三方库。

### AI 问答区

右侧固定聊天面板，展示当前视频上下文问答；包含问题输入、发送按钮、清空会话按钮和无 AI 配置提示。

### 底部状态栏

显示当前字幕来源任务、字幕条数、上下文状态和服务提示，保持轻量不干扰主内容。