# B 站视频结构化总结扩展

## 功能

- 仅支持 B 站视频链接。
- 匿名直连 B 站字幕接口，优先读取创作者上传字幕，过滤 `ai-*` 自动生成字幕。
- 无创作者字幕时，匿名读取 B 站公开字幕轨道中的 AI 字幕；用户粘贴 Cookie 时可再尝试播放器接口的 AI 字幕。
- 以上失败时回退到 yt-dlp 公开手动字幕链路。
- 仍无可总结字幕时，明确提示；不上传 Cookie，不做语音转写。
- 输出总体概述、核心要点和带时间戳章节；时间戳可跳转视频。
- 短视频同步返回，长视频创建异步任务并展示进度。
- AI 未配置或调用失败时，返回本地结构化降级结果。

## 字幕来源顺序

1. B 站匿名直连接口：
   - `GET https://api.bilibili.com/x/web-interface/view` 获取 `aid` / `cid`
   - `GET https://api.bilibili.com/x/player/v2` 获取字幕列表
   - 过滤 `ai-*` 语言，优先中文，其次英文
   - 请求 `subtitle_url` 并解析 `body[].from/to/content`
2. B 站公开 AI 字幕轨道：
   - `GET https://api.bilibili.com/x/v2/dm/view` 读取 `data.subtitle.subtitles`
   - 只取 `ai-*` 轨道正文，不读取弹幕内容或 `dm_seg`
   - 来源标记为 `bilibili_ai`，并提示 AI 字幕可能不完全准确
3. 用户提供 Cookie 时的 AI 字幕兜底：
   - 公开轨道失败后，再用播放器接口读取 `ai-*` 字幕
4. yt-dlp 回退：
   - `--write-subs`
   - 不启用 `--write-auto-subs`
   - 只读取非自动字幕文件
5. 已下载任务字幕：
   - 读取 `downloads/{task_id}` 中的 VTT/SRT

## 接口

| 方法 | 路径 | 说明 |
|---|---|---|
| `POST` | `/api/summary/structured` | 创建或直接返回结构化总结 |
| `GET` | `/api/summary/tasks/{task_id}` | 查询总结任务进度与结果 |
| `POST` | `/api/summary/tasks/{task_id}/cancel` | 取消总结任务 |
| `GET` | `/api/summary/config` | 查询同步阈值与分片配置 |

请求示例：

```json
{
  "url": "https://www.bilibili.com/video/BV19P4i68Eqg",
  "mode": "auto",
  "max_length": 800
}
```

## 配置

复制 `.env.structured-summary.example` 中的变量到 `.env`，或使用 `docker-compose.structured-summary.yml` 作为 compose override。所有配置都有默认值。

关键配置：

- `SUMMARY_SYNC_MAX_MINUTES`：同步总结阈值，默认 20 分钟。
- `SUMMARY_CHUNK_CHARS`：字幕分片字符数，默认 6000。
- `SUMMARY_MAX_CHUNKS`：最大分片数，默认 12。
- `SUBTITLE_TIMEOUT_SECONDS`：yt-dlp 字幕下载超时，默认 120 秒。
- `BILIBILI_API_TIMEOUT_SECONDS`：B 站公开接口超时，默认 15 秒。
- `BILIBILI_SUBTITLE_MAX_BYTES`：字幕 JSON 最大字节数，默认 5,000,000。

## 边界

- 匿名模式可读取 B 站公开字幕轨道，无需输入 Cookie；用户提供 Cookie 时仅用于播放器 AI 字幕兜底，不读取浏览器登录态。
- 不读取弹幕内容、不做 ASR 语音转写、不实现 WBI 签名或第三方解析。
- yt-dlp 回退仍只读取公开手动字幕；无字幕轨的视频仍会明确提示。
- 不修改旧 `/api/summary` 的行为；旧卡片脚本未加载时仍可使用原总结功能。
- 不新增第三方运行依赖，复用项目已有 FastAPI、Pydantic、httpx、yt-dlp。

## 测试与验收

必须使用项目虚拟环境：

```powershell
cd d:/video_project
.\.venv\Scripts\python.exe -m pytest -q
node --check static/js/structured-summary.js
.\scripts\start.ps1
```

重启后打开 `http://localhost:8000/docs`，确认出现：

- `POST /api/summary/structured`
- `GET /api/summary/tasks/{task_id}`
- `POST /api/summary/tasks/{task_id}/cancel`
- `GET /api/summary/config`

页面按 `Ctrl+F5` 强制刷新后，“视频总结”卡片会被插件替换为“B站视频总结”。
