# B 站代理池接入与部署指南

## 背景与目标

服务器出口 IP 被 B 站封禁后，B 站的视频下载、字幕读取、封面代理三条链路会同时失效。B 站风控是「出口 IP 级」的，`api.bilibili.com`、`www.bilibili.com`、`hdslb.com` 共用同一出口 IP，只让其中一条走代理不够。

本项目已内置**代理池客户端**：应用主动调用代理池 API 动态获取 `ip:port`，失败自动换新 IP 并可通知池子剔除坏代理。作用范围**仅限 B 站链路**——视频下载/解析、字幕接口、封面图走代理，抖音/腾讯视频/AI 接口等其他服务保持直连，避免无关平台被「脏 IP」牵连、节省代理流量、缩小故障影响面。

合规前提：仅用于正常速率的个人数据保存，遵守 B 站服务条款与 robots.txt；不破解付费墙或版权保护机制。

## 架构与调用链

```text
[代理池服务 proxy-pool-plus]  (Docker: API 5010 + schedule + Redis)
        ▲ HTTP GET /get?format=text   ▲ HTTP GET /delete?proxy=ip:port
        │                              │
app/services/proxy_pool.py   get_proxy() / mark_bad() / is_enabled()
        │                              │
        ├── app/services/ytdlp_service.py   视频解析 probe / 下载 download_one（--proxy）
        ├── app/features/structured_summary/bilibili_subtitles.py   字幕接口
        └── app/routes.py  cover()   B 站封面（hdslb.com）
```

代理池默认未启用（`.env` 中 `PROXY_POOL_ENABLED=false`），此时三条链路行为与改造前完全一致（直连）。

| 环节 | 关键位置 | 行为 |
| --- | --- | --- |
| 取代理 | `app/services/proxy_pool.py` `get_proxy()` | 调用代理池 API，解析 `proxy` 字段 / `ip`+`port` / 纯文本，统一为 `http://ip:port`；缓存 TTL 内复用，并发安全 |
| 失效换新 | `app/services/proxy_pool.py` `mark_bad()` | 清缓存，并在配置时调用 `/delete` 剔除坏代理（锁外请求、短超时、失败静默） |
| 命令注入 | `app/services/ytdlp_service.py` `_base_command()` | B 站链接追加 `--proxy`，失败换代理重试一次；非 B 站平台不注入 |
| 字幕注入 | `app/features/structured_summary/bilibili_subtitles.py` `_run_subtitle_request()` | 构造 `httpx.Client` 时传 `proxy=`，失败换新代理重试一次 |
| 封面注入 | `app/routes.py` `cover()` | host 含 `bilibili`/`hdslb` 时传 `proxy=`，其他直连 |

## 一、部署代理池服务（proxy-pool-plus）

以 `shuier0615/proxy-pool-plus`（基于 jhao104/proxy_pool 重构，MIT）为例。它用 Redis 存储代理，`docker-compose.yml` 已编排好 API 服务、调度器与 Redis，一条命令全部启动。

**1. 拉代码并启动**

```bash
cd /opt
git clone https://github.com/shuier0615/proxy-pool-plus.git
cd proxy-pool-plus
docker compose up -d --build
```

compose 已包含：API 服务（5010 端口，gunicorn 4 workers）、调度进程（`proxyPool.py schedule`，定时抓取+校验）、Redis 7（开启 appendonly 持久化，数据卷 `redis_data`）。无需单独安装 Redis。

**2. 等待代理积累并验证**

代理池刚启动时池子是空的，调度器需要几分钟抓取+校验才会积累可用代理。

```bash
# 容器状态，proxy_pool 显示 healthy 才算就绪
docker compose ps

# 健康检查（含 Redis 连通性）
curl http://127.0.0.1:5010/health

# 池内代理数量
curl http://127.0.0.1:5010/count

# 取一个代理（确认返回格式为 ip:port）
curl 'http://127.0.0.1:5010/get?format=text'
```

若 `/count` 长时间为 0，手动抓一轮：

```bash
docker compose exec proxy_pool python proxyPool.py fetch
```

**3. 安全提醒**

compose 将 API 绑定到 `0.0.0.0:5010`，接口无鉴权。若服务器有公网 IP，务必用防火墙/安全组限制 5010 端口只允许本机或内网访问，Redis 同理不要暴露 `6379`。

## 二、配置本项目

在项目根目录 `.env` 中填写。地址写法取决于部署方式：

- **本机直接运行**（非 Docker，uvicorn）：与代理池同机时用 `127.0.0.1`。
- **Docker Compose 部署本项目**：容器内的 `127.0.0.1` 指向容器自身，须用 `host.docker.internal` 访问宿主机上的代理池。`docker-compose.yml` 已配置 `extra_hosts: host.docker.internal:host-gateway` 并透传全部 `PROXY_POOL_*` 变量。

```env
# Docker 部署（推荐写法）
PROXY_POOL_ENABLED=true
PROXY_POOL_API_URL=http://host.docker.internal:5010/get?format=text
PROXY_POOL_DELETE_URL=http://host.docker.internal:5010/delete
PROXY_POOL_API_KEY=
PROXY_POOL_TTL_SECONDS=60
PROXY_POOL_TIMEOUT_SECONDS=10
```

若本机直接运行项目，把上面两个地址里的 `host.docker.internal` 换成 `127.0.0.1` 即可。

| 变量 | 说明 | 默认 |
| --- | --- | --- |
| `PROXY_POOL_ENABLED` | 是否启用代理池；`false` 时全部直连 | `false` |
| `PROXY_POOL_API_URL` | 取代理接口地址；支持 JSON `proxy` 字段 / JSON `ip`+`port` / 纯文本三种返回 | 空 |
| `PROXY_POOL_DELETE_URL` | 坏代理剔除接口基础地址，代码拼 `?proxy=ip:port`；留空则不剔除 | 空 |
| `PROXY_POOL_API_KEY` | 代理池鉴权密钥，作为 `X-API-Key` 请求头发送；IP 白名单模式留空 | 空 |
| `PROXY_POOL_TTL_SECONDS` | 单个代理缓存秒数，避免每次请求都调 API | `60` |
| `PROXY_POOL_TIMEOUT_SECONDS` | 取代理/剔除接口的超时秒数 | `10` |

修改 `.env` 后需重启服务才生效。Docker Compose 部署的本项目同样读取项目根目录 `.env`。

## 三、验证整合

1. 代理池就绪后，在网页 probe 一个 B 站视频链接，确认能正常解析（不再返回 412/403）。
2. 观察项目日志：出现 `已从代理池获取出口代理` 说明代理注入成功。
3. 让一个代理失效，观察日志出现 `代理失效，已清除缓存，下次将重新获取` 与 `已从代理池剔除失效代理`，确认换新与回收生效。
4. 回归测试：`pytest -q`（当前 204 passed）。

## 四、代理返回格式

`_parse_response()` 按以下优先级解析，兼容常见自建/商业代理池：

1. JSON 的 `proxy` 字段，如 `{"proxy": "http://1.2.3.4:8080"}`；
2. JSON 的 `ip` + `port` 字段，如 `{"ip": "1.2.3.4", "port": 8080}`（也支持嵌在 `data`/`result` 里）；
3. 纯文本 `ip:port` 或 `http://ip:port`。

若你的代理池返回格式不同，把一段真实响应发我，微调解析分支即可。

## 五、故障与降级

- **代理池不可用**（接口超时/格式不符/未配置）：`get_proxy()` 返回空串，对应链路降级为直连并记 warning 日志，不会导致整个应用不可用。
- **单个代理失效**：失败后 `mark_bad()` 清缓存并（如配置）通知池子剔除，下次请求自动换新 IP；B 站下载/字幕/封面各重试一次。
- **B 站仍被拦截**：多半是代理质量而非代码问题——免费代理对 B 站风控命中率很低。

## 六、现实提醒与后续

proxy-pool-plus 抓取的是**免费代理源**。`/count` 可能有数百条，但真正能过 B 站反爬的可能寥寥无几。代码层三条链路已全部打通，实际稳定性取决于代理质量。

若验证下来成功率很差，建议接入付费/短效代理的提取接口：该项目支持自定义 fetcher（README 称 8 行代码即可新增代理源），把付费代理 API 作为上游即可保持「采集+校验+分发」框架不变。需要时我可帮你写这个适配器。
