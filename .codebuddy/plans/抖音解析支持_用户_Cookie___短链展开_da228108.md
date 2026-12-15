---
name: 抖音解析支持：用户 Cookie + 短链展开
overview: 为现有 yt-dlp 解析链路增加可选的用户 Cookie 文件配置与抖音短链展开，使 `www.douyin.com/video/<id>` 链接可在不内置 Cookie、不破解反爬的前提下解析与下载。
todos:
  - id: add-cookie-config-docs
    content: 增加 YTDLP_COOKIES_FILE 配置、示例与忽略规则
    status: completed
  - id: implement-douyin-support
    content: 实现 Cookie 参数与抖音短链规范化
    status: completed
    dependencies:
      - add-cookie-config-docs
  - id: add-ytdlp-douyin-tests
    content: 补充 yt-dlp 封装的抖音相关测试
    status: completed
    dependencies:
      - implement-douyin-support
  - id: verify-douyin-support
    content: 运行测试并验证解析下载链路
    status: completed
    dependencies:
      - add-ytdlp-douyin-tests
---

## 用户需求

为现有视频解析与下载流程增加抖音支持。用户已明确选择采用以下两项方案：

1. 使用用户本地提供的 Cookie 文件供 yt-dlp 读取，项目本身不内置任何平台 Cookie。
2. 在解析前展开抖音分享短链，将其转换为 yt-dlp 可识别的标准视频链接。

## 产品概述

用户粘贴抖音分享链接或标准视频链接后，系统应能完成解析和下载。若使用分享短链，系统自动展开到标准抖音视频链接；若平台要求匿名 Cookie，则由用户通过本地配置提供。功能保持原有工作台交互不变。

## 核心功能

- 支持 `v.douyin.com` 等抖音分享短链自动展开为标准视频链接。
- 支持可选的用户本地 Cookie 文件，不内置、不提交、不展示 Cookie 内容。
- 抖音解析失败时给出可操作的中文提示。
- 非抖音链接行为保持不变。
- 遵守合规边界：不实现签名绕过、不破解 DRM/付费墙/版权保护机制，不调用第三方解析服务。

## 技术栈选择

- 沿用现有 Python/FastAPI + yt-dlp 技术栈。
- 使用现有依赖 `httpx==0.29.0` 处理短链重定向，不新增依赖。
- 使用现有配置加载机制：`.env` / 环境变量由 `app/config.py` 读取。
- 使用现有测试框架 `pytest` 与 `monkeypatch`。

## 实现方案

采用“配置层新增可选项 + yt-dlp 服务层统一 URL 规范化 + 命令参数注入”的方式：

- 在 `Settings` 中新增 `yt_dlp_cookies_file`，对应环境变量 `YTDLP_COOKIES_FILE`。
- 在 `_base_command()` 中，当该文件存在时追加 `--cookies <path>`；未配置时命令保持不变。
- 在 `ytdlp_service` 中新增 URL 规范化逻辑：
- `v.douyin.com`、`vt.douyin.com` 等短链通过 `httpx` 有限重定向展开。
- `www.iesdouyin.com/share/video/<id>` 等可识别分享地址重写为 `https://www.douyin.com/video/<id>`。
- 最终必须匹配 `https://www.douyin.com/video/<数字ID>`，否则给出明确错误。
- 在 `probe()`、`flatten()`、`download_one()` 入口统一调用规范化，保证解析、批量展开、下载三条链路一致。
- 对短链展开后的最终 URL 再次调用现有 `security.validate_media_url()`，保留 SSRF 防护。

### 关键决策

- **不在路由层改写 URL**：路由已有 `security.validate_media_url()` 做入口校验；服务层规范化能同时覆盖 probe、批量展开和后台下载任务，避免多处重复逻辑。
- **不内置 Cookie**：Cookie 由用户本地文件提供，符合项目合规边界；文件路径可配置，内容不进入日志与响应。
- **不实现签名算法**：yt-dlp 已内置 Douyin extractor，本方案只补足其所需的本地 Cookie 和短链输入格式，不绕过平台验证挑战。
- **短链展开限定域名与跳数**：避免通用 URL 跟随重定向带来的 SSRF 风险；短链解析限时，失败时提示用户改用标准链接。

### 性能与可靠性

- 非抖音链接直接返回，零额外网络开销。
- 抖音短链每个 URL 最多一次 `GET`、最多 5 次重定向，时间复杂度 O(1)；网络等待使用短超时上限。
- Cookie 参数注入仅在构造 yt-dlp 命令时发生，开销可忽略。
- 所有重定向最终 URL 必须再次通过 `validate_media_url()`，防止跳转到内网或本地地址。
- 配置错误（Cookie 文件不存在、短链无法展开、最终 URL 非抖音视频）应转换为 HTTP 400 或可被任务系统展示的中文错误。

## 实现注意事项

- `_base_command()` 当前注入 `--ffmpeg-location`；Cookie 参数应追加在同一命令构造位置，保持命令集中管理。
- 现有 `_friendly_error()` 已把 yt-dlp 错误翻译成中文；需补充 `Fresh cookies` 的提示，引导用户配置 `YTDLP_COOKIES_FILE`。
- `flatten()` 当前失败会回退原 URL；抖音短链展开失败应 fail fast，避免创建注定失败的任务。
- `task_service._run()` 已捕获 `HTTPException.detail` 并展示给任务项，服务层可直接抛出带中文 detail 的 `HTTPException`。
- `.env` 已忽略；还应避免用户把 Cookie 文件放进仓库。建议忽略 `cookies.txt` 与 `*.cookies.txt`，并在 README 中建议放在项目外或使用本地忽略文件。
- 不修改 `PublicConfig`，不把 Cookie 文件路径或状态暴露给前端。
- 修改配置后需重启服务；README 需明确说明。

## 架构关系

解析链路：
`POST /api/probe` → `security.validate_media_url()` → `ytdlp_service.probe()` → `normalize_media_url()` → yt-dlp（可选 `--cookies`）

下载链路：
`POST /api/download` → `security.validate_media_url()` → `task_service.create()` → `ytdlp_service.flatten()` → `download_one()` → yt-dlp（可选 `--cookies`）

## 目录结构

```text
d:/video_project/
├── app/
│   ├── config.py                 # [MODIFY] 新增 yt_dlp_cookies_file 配置，读取 YTDLP_COOKIES_FILE 环境变量。
│   └── services/
│       └── ytdlp_service.py      # [MODIFY] 新增 Cookie 参数注入、抖音短链规范化、最终 URL 校验与友好错误提示；在 probe/flatten/download_one 入口统一调用。
├── tests/
│   └── test_ytdlp_service.py     # [MODIFY] 新增 Cookie 参数、短链展开、失败提示与规范化调用测试。
├── .env.example                  # [MODIFY] 增加 YTDLP_COOKIES_FILE 示例与说明。
├── .gitignore                    # [MODIFY] 增加本地 Cookie 文件忽略规则，避免误提交。
└── README.md                     # [MODIFY] 补充抖音支持说明、Cookie 获取/配置方式、短链支持与合规边界。
```

## 关键代码结构

```python
def normalize_media_url(url: str) -> str

def cookie_args() -> list[str]
```