---
name: 集成 douyin-direct-parser 实现抖音免 Cookie 解析下载
overview: 将 douyin-direct-parser 核心源码 vendor 到 WhaleSave 项目，实现抖音链接优先免 Cookie 解析（含多清晰度视频、封面、图文图集），失败时回退 yt-dlp，并接入现有 probe/download/task 流程与前端。
todos:
  - id: vendor-and-foundation
    content: Vendor 解析器源码并补充依赖配置
    status: completed
  - id: douyin-adapter
    content: 实现抖音解析下载适配层与安全校验
    status: completed
    dependencies:
      - vendor-and-foundation
  - id: dispatch-and-wire
    content: 加入平台分发失败回退并接入任务
    status: completed
    dependencies:
      - douyin-adapter
  - id: frontend-and-docs
    content: 补充封面图集前端开关与文档
    status: completed
    dependencies:
      - dispatch-and-wire
  - id: tests-and-regression
    content: 编写单测并回归解析下载流程
    status: completed
    dependencies:
      - frontend-and-docs
---

## 产品概述

为现有视频下载工作台增加抖音链接的免 Cookie 解析能力：用户粘贴抖音分享链接后，可直接获得标题、封面、清晰度和可下载地址；图文作品可获取全部图片，并支持封面与图集一并保存。

## 核心功能

- 识别抖音链接并优先使用免 Cookie 方式解析，普通公开内容无需登录或游客 Cookie。
- 解析结果展示标题、封面、作者、作品 ID、可用清晰度与文件大小。
- 支持下载 1080P、720P、540P 等无水印视频，并接入现有清晰度选择。
- 支持同时下载封面图片。
- 支持抖音图文作品的图集批量保存，多文件自动打包获取。
- 抖音解析失败时自动回退到原有下载方式，并在失败时给出清晰中文提示。
- 保持现有批量任务、进度、取消、文件下载、合规提示与安全边界不变。
- 仅支持公开可访问内容，不破解私密、付费、登录限制或版权保护机制。

## 技术栈

沿用当前项目技术栈：

- 后端：Python 3.10+、FastAPI、Pydantic、httpx、yt-dlp
- 前端：Vue 3 + TypeScript + Vite
- 测试：pytest
- 部署：Docker Compose、Nginx 反向代理
- 新增依赖：`requests 2.31 以上且小于 3`

douyin-direct-parser 上游项目仅有 1 star、2 commits，维护活跃度很低，因此采用 vendor 源码方式引入到项目内自行维护，并保留其 MIT 许可声明。

## 实现方式

### 总体策略

1. 将 douyin-direct-parser 的核心 `client.py` 与下载逻辑复制到 `app/services/douyin_direct/`，只做必要的适配，不保留 CLI 入口。
2. 新增 `douyin_service.py` 作为适配层，把上游 `ParsedResult` 归一化成当前项目的 `ProbeResult`、`FormatOption`、`DownloadOutcome`。
3. 新增 `media_service.py` 作为平台分发层：抖音链接优先走新解析器，其他平台继续走 yt-dlp；抖音解析失败且属于可恢复错误时回退 yt-dlp。
4. 扩展 `DownloadRequest`、`ProbeResult` 与前端类型，加入封面、图集、解析来源等可选字段。
5. 扩展任务队列，使抖音视频、封面、图集都能进入同一个任务目录，并由现有 `/api/files/{task_id}` 提供单文件或 ZIP 下载。

### 关键技术决策

- **probe 阶段不解析全部最终签名地址**：使用 `resolve_video=False` 快速生成多清晰度条目，下载阶段只解析用户选中的一个清晰度，避免每次解析执行多次网络请求。复杂度从每个作品 O(k) 次清晰度解析降为 O(1)，k 为清晰度数量。
- **format_id 自描述**：抖音格式 ID 使用 `dy:<aweme_id>:<ratio>`，图集使用 `dy:<aweme_id>:gallery`，封面使用 `dy:<aweme_id>:cover`，避免引入数据库或额外状态映射。
- **回退边界明确**：仅在解析失败、页面结构变化、网络超时、播放地址失效、上游返回不可恢复 HTTP 错误时回退；SSRF 校验失败、用户取消、参数错误不回退。
- **保持现有安全边界**：复用 `security.validate_media_url()`、`file_service.safe_filename()`、任务并发信号量、进度节流、大小限制与过期清理。
- **避免日志泄漏**：不打印完整签名 URL、Cookie 或 token；如需日志只记录脱敏后的域名与作品 ID。

## 实现细节

- 在 vendor 的客户端中，网络请求超时使用现有配置：解析阶段用 `PROBE_TIMEOUT_SECONDS`，下载阶段用 `DOWNLOAD_TIMEOUT_SECONDS`。
- 上游客户端默认自动跟随重定向；适配时必须改为限制跳数的手动重定向，并对每一跳调用 `security.validate_media_url()`，防止解析数据中的地址造成 SSRF。
- 每次解析创建独立 `requests.Session`，结束后关闭；下载流必须 `stream=True` 并在 finally 中关闭响应。
- 封面与图集图片 URL 来自解析结果，下载前同样进行 SSRF 校验、Content-Type 校验和文件大小上限校验。
- 封面保存为安全文件名加 `_cover.jpg`；图集按序号保存，例如 `01.jpg`、`02.jpg`。
- 现有 `file_service.build_archive()` 已支持多文件 ZIP；需要把 `task_service` 中 `zip_url` 判断从“成功条目数大于 1”改为“任务目录实际文件数大于 1”，否则单条图文图集不会显示 ZIP 地址。
- 新增功能开关 `DOUYIN_DIRECT_ENABLED` 与 `DOUYIN_DIRECT_FALLBACK_TO_YTDLP`，默认开启，便于线上快速关闭 risky 路径。
- README 与 `.env.example` 中关于“抖音解析必须 Cookie”的描述需要改为：抖音优先免 Cookie，仅在回退场景或特殊内容下可能需要部署者提供的 Cookie。

## 架构设计

```mermaid
flowchart TD
    A[前端 /api/probe 与 /api/download] --> B[media_service 分发层]
    B -->|抖音域名| C[douyin_service 适配层]
    B -->|其他平台| F[ytdlp_service]
    C --> D[douyin_direct vendor 客户端]
    C --> G[douyin_direct 下载器]
    D --> H[iesdouyin 分享页 _ROUTER_DATA]
    G --> I[downloads/task_id]
    F --> I
    I --> J[file_service 单文件或 ZIP]
    C -->|可恢复失败| F
```

数据链路：

- 解析链路：前端 → `/api/probe` → `media_service.probe()` → `douyin_service.probe()` → vendor client → `ProbeResult`
- 下载链路：前端 → `/api/download` → `task_service.create()` → `media_service.flatten()` → `media_service.download_one()` → 任务目录 → `/api/files/{task_id}`
- 其他平台完全保持原链路：前端 → `/api/probe` 或 `/api/download` → `ytdlp_service`

## 目录结构

```text
d:/video_project/
├── requirements.txt                                      # [MODIFY] 新增 requests 依赖，保留 yt-dlp 作为回退与通用平台下载引擎。
├── .env.example                                          # [MODIFY] 增加 douyin-direct 开关与说明，更新抖音 Cookie 描述。
├── README.md                                             # [MODIFY] 更新架构、配置项、接口说明与抖音免 Cookie 能力说明。
├── 交付说明.md                                            # [MODIFY] 更新能力清单与已知边界，不再表述抖音解析必须 Cookie。
├── app/
│   ├── config.py                                         # [MODIFY] 新增 douyin_direct_enabled、douyin_direct_fallback_enabled 配置。
│   ├── models.py                                         # [MODIFY] ProbeResult 增加 media_type、pics、source 等可选字段；DownloadRequest 增加 with_cover、with_gallery。
│   ├── routes.py                                         # [MODIFY] /api/probe 改调 media_service.probe；下载仍经 task_service，但请求模型扩展。
│   └── services/
│       ├── media_service.py                              # [NEW] 平台识别、抖音优先分发、失败回退、统一 probe/flatten/download_one 入口。
│       ├── douyin_service.py                             # [NEW] 抖音适配层：归一化解析结果、生成 format_id、处理封面与图集下载。
│       ├── task_service.py                               # [MODIFY] 改调 media_service；透传封面/图集选项；按实际文件数生成 zip_url。
│       └── douyin_direct/
│           ├── __init__.py                               # [NEW] 导出 vendor 客户端的少量公开对象。
│           ├── client.py                                 # [NEW] 从 douyin-direct-parser vendor 的核心解析客户端；适配超时、手动重定向校验与资源关闭。
│           ├── downloader.py                             # [NEW] vendor 并改造流式下载逻辑；加入大小上限、取消检查、Content-Type 与文件安全名处理。
│           └── LICENSE                                   # [NEW] 保留上游 MIT License 与版权声明，满足合规要求。
├── frontend/src/
│   ├── types/api.ts                                      # [MODIFY] 增加 ProbeResult 可选字段与 DownloadRequest 对应前端字段。
│   ├── composables/useTasks.ts                           # [MODIFY] 增加 withCover、withGallery 状态并随下载请求提交。
│   └── components/Workbench.vue                          # [MODIFY] 在解析结果区增加“同时下载封面”“同时下载图集”开关，图集开关按结果可用性显示。
└── tests/
    ├── test_douyin_service.py                            # [NEW] 用 mock HTML 与 mock session 验证解析、格式映射、封面图集提取与异常分支。
    ├── test_media_service.py                             # [NEW] 验证抖音分发、非抖音透传、失败回退与不回退场景。
    └── test_task_service.py                              # [MODIFY] 覆盖封面/图集参数透传与 ZIP 地址按实际文件数生成。
```

## 关键接口约定

```python
def probe(url: str) -> ProbeResult: ...

def flatten(url: str, limit: int) -> list[dict[str, str]]: ...

def download_one(
    url: str,
    target_dir: Path,
    *,
    format_id: str | None = None,
    with_cover: bool = False,
    with_gallery: bool = False,
    on_progress: Callable[[float], None] | None = None,
    should_cancel: Callable[[], bool] | None = None,
) -> DownloadOutcome: ...
```

`format_id` 约定：

- `dy:<aweme_id>:1080p|720p|540p`：抖音视频清晰度
- `dy:<aweme_id>:gallery`：抖音图文图集
- `dy:<aweme_id>:cover`：抖音封面

## 验证计划

- 后端单测：新增 douyin_service 与 media_service 测试，全部使用 mock，不依赖真实抖音网络。
- 回归测试：运行现有 pytest，确保 yt-dlp、安全、配置、CORS、任务、字幕等测试通过。
- 手动验证：使用仓库 README 提供的公开样例链接解析，确认标题、封面、多清晰度、图集与下载 ZIP 正常。
- 前端验证：`npm run type-check` 与 `npm run build`，确认新增类型与开关不影响构建。