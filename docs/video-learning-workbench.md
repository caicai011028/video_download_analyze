# 视频学习工具

## 功能

首页 `#smart` 区域提供四个独立学习卡片：

1. **视频总结摘要（P0）**：总体概述、核心要点、带时间戳章节；可复制或下载 Markdown；
2. **字幕 / 转录文本**：带时间戳字幕全文，支持搜索高亮、按章节筛选、复制单条、下载 TXT/SRT 与时间戳跳转；
3. **思维导图可视化**：基于章节与要点生成树状结构，节点可点击展开/收起，并可下载 Markdown 大纲；
4. **AI 问答**：围绕当前视频摘要与字幕上下文连续提问，提供预设问题、可点击的字幕引用时间戳、回答复制与会话 Markdown/JSON 导出；刷新页面后会话清空。

点击首页「解析视频」成功后，会用该链接自动发起一次分析，并把结果同时填入四个卡片。每个卡片也保留独立的任务选择、链接输入与分析按钮；相同输入会复用最近一次分析结果，避免重复请求。页面粘贴 Cookie 时会绕过缓存，分析结果与 Cookie 均不会写入 localStorage。

## 字幕来源

`/api/learning/analyze` 的字幕来源顺序：

1. **在线创作者字幕**：B站接口读取创作者上传字幕，过滤 `ai-*` 自动字幕；匿名失败时可使用页面粘贴的 B站 Cookie 重试；
2. **B站公开 AI 字幕**：匿名读取 B站公开接口的 `data.subtitle` 字幕轨道，只取 `ai-*` 字幕正文，不读取弹幕内容；来源标记为 `bilibili_ai`，并提示“AI 字幕内容可能不完全准确”；
3. **Cookie 下 AI 字幕兜底**：公开轨道读取失败且用户提供 Cookie 时，再尝试播放器接口的 `ai-*` 字幕；
4. **yt-dlp 手动字幕**：以上失败时回退到 `--write-subs` 公开手动字幕；若有 Cookie，则使用临时 Cookie 文件；
5. **本地字幕兜底**：以上都失败时，按链接匹配 `downloads/<task_id>/` 下的本地 `.vtt` / `.srt`，排除文件名含 `auto` 的自动字幕。

绝不读取 `.danmaku.xml`（弹幕文件），不做 ASR 语音转写，不实现 WBI 签名或第三方解析。Cookie 仅用于当前请求，不写日志、不写 `metadata.json`、不落盘保存；Netscape 格式中的 `#HttpOnly_` 行会被正确解析，`SESSDATA` 等 HttpOnly Cookie 不会丢失。各来源失败原因会分别保留，不再合并成误导性的“AI 字幕读取失败”。

本地兜底依赖下载任务完成时写入的 `metadata.json`：

```json
{
  "task_id": "任务 ID",
  "urls": ["原始下载链接"],
  "bvid": "BV...",
  "aid": "av 数字",
  "title": "视频标题",
  "created_at": 1700000000.0
}
```

写入失败仅记录 debug 日志，不影响下载任务的成功状态；`metadata.json` 不计入可下载文件与打包文件。

## 接口

| 方法 | 路径 | 说明 |
|---|---|---|
| `GET` | `/api/learning/subtitle-tasks` | 列出含本地字幕的下载任务 |
| `POST` | `/api/learning/analyze` | 按任务 ID 或视频链接生成总结、字幕时间轴与临时上下文 |
| `POST` | `/api/learning/ask` | 在指定上下文内提问，响应包含 `references` 字幕引用片段 |

`/api/learning/ask` 的 `references` 与 `transcript` 使用同一结构（`seconds` / `timestamp` / `text` / `start` / `end`），前端据此渲染可点击时间戳；未配置 AI Key 或调用失败时仍返回本地引用片段。

分析请求示例：

```json
{ "url": "https://www.bilibili.com/video/BV19P4i68Eqg", "max_length": 3000 }
```

需要登录字幕时，可临时携带 Cookie：

```json
{
  "url": "https://www.bilibili.com/video/BV19P4i68Eqg",
  "max_length": 3000,
  "cookie_content": "SESSDATA=...; bili_jct=..."
}
```

或按本地任务：

```json
{ "download_task_id": "任务 ID", "max_length": 3000 }
```

问答请求示例：

```json
{
  "context_id": "分析返回的上下文 ID",
  "question": "这个视频主要讲了什么？",
  "history": [{ "role": "user", "content": "上一个问题" }]
}
```

所有接口均需登录（站点开启访问密码时）并受速率限制保护。上下文过期或服务重启后，`/ask` 返回 404，需重新分析。

## 配置

复制 `.env.video-learning.example` 中的变量到 `.env`。所有配置都有默认值：

| 变量 | 默认值 | 说明 |
|---|---|---|
| `LEARNING_QA_MAX_HISTORY` | 10 | 问答携带的历史消息条数 |
| `LEARNING_QA_MAX_CONTEXT_CHARS` | 12000 | 字幕上下文最大字符数 |
| `LEARNING_QA_MAX_ANSWER_TOKENS` | 700 | 单次回答最大 tokens |
| `LEARNING_CONTEXT_TTL_MINUTES` | 60 | 临时上下文有效期 |
| `LEARNING_CONTEXT_MAX_ENTRIES` | 100 | 服务端缓存上下文上限 |

AI 问答复用通用 `OPENAI_API_KEY` / `AI_BASE_URL` / `AI_MODEL`。未配置 Key 或调用失败时，返回本地字幕关键词匹配片段并附带提示。

## 实现结构

```text
app/features/structured_summary/
├── service.py            # summarize_segments() 复用结构化总结逻辑
├── subtitle_source.py    # B站创作者/AI 字幕、yt-dlp 手动字幕、本地 VTT/SRT
├── learning_service.py   # 在线优先+本地兜底分析、时间轴构建、AI 问答与字幕引用
├── learning_router.py    # /api/learning/* 路由
├── learning_models.py    # 请求/响应模型，AskResponse.references 字幕引用
├── local_catalog.py      # 本地字幕扫描、metadata 读写、链接匹配
└── context_store.py      # 临时问答上下文存储
frontend/src/components/LearningCards.vue   # 四卡片渲染、章节筛选、导图折叠、导出与问答引用
frontend/src/composables/useLearning.js     # 分析结果与字幕派生数据、导出文本
frontend/src/composables/useQa.js            # SSE 流式问答与引用
frontend/src/styles/video-learning-cards.css # 四卡片与工具条样式（由原生版本迁移）
```

旧 `/api/summary/*`、下载、文件接口路径保持不变；总结生成接口新增免费每日次数/VIP 校验，会员演示激活码已移除，改为账号 + 支付体系。

## 测试与验收

必须使用项目虚拟环境：

```powershell
cd d:/video_project
.\.venv\Scripts\python.exe -m pytest -q
cd frontend && npm run build
.\scripts\start.ps1
```

浏览器验收步骤：

1. 打开首页，确认 `#smart` 区域四个卡片可见，且每个卡片都有导出/复制工具条；
2. 粘贴 B 站链接并点击「解析视频」；
3. 解析成功后，四个卡片应显示「正在生成分析结果…」，随后自动填入总结、字幕、思维导图和问答上下文；再次输入同一链接应提示“已复用最近一次分析结果”；
4. 字幕搜索应高亮命中文本，章节筛选应只显示对应时间段；时间戳点击应打开源视频对应位置；
5. 总结可复制/下载 Markdown，字幕可下载 TXT/SRT，导图可下载 Markdown 大纲；
6. AI 问答预设问题可填入输入框；提问后应显示可点击的字幕引用时间戳；回答可复制，会话可导出 Markdown/JSON；
7. 下载任务完成后，本地字幕任务下拉框应自动刷新；
8. 若字幕需登录且本地无兜底，四个卡片应显示包含在线失败原因的提示；上下文过期时问答卡片应提示重新分析。
