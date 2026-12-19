"""集中读取环境变量与运行配置。"""
from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv() -> None:
    """从项目根目录 .env 补充环境变量；已存在的进程环境变量优先。"""
    env_file = BASE_DIR / ".env"
    if not env_file.is_file():
        return
    try:
        lines = env_file.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return
    for raw_line in lines:
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        if key and key not in os.environ:
            os.environ[key] = value


_load_dotenv()


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int, minimum: int = 0) -> int:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return max(minimum, value)


def _env_path(name: str, default: Path) -> Path:
    raw = os.getenv(name, "").strip()
    return Path(raw) if raw else default


def _detect_ffmpeg_location() -> str:
    """按显式配置、系统 PATH、项目自带 ffmpeg 的顺序探测可执行文件。"""
    configured = os.getenv("FFMPEG_LOCATION", "").strip()
    if configured:
        path = Path(configured).expanduser()
        if path.is_dir():
            for name in ("ffmpeg.exe", "ffmpeg"):
                candidate = path / name
                if candidate.is_file():
                    return str(candidate)
            return ""
        return str(path)

    system = shutil.which("ffmpeg")
    if system:
        return system

    try:
        import imageio_ffmpeg

        bundled = imageio_ffmpeg.get_ffmpeg_exe()
        return bundled if bundled and Path(bundled).is_file() else ""
    except (ImportError, OSError, RuntimeError):
        return ""


@dataclass(frozen=True)
class Settings:
    app_name: str = os.getenv("APP_NAME", "鲸存 WhaleSave")
    base_dir: Path = BASE_DIR
    download_dir: Path = _env_path("DOWNLOAD_DIR", BASE_DIR / "downloads")
    tmp_dir: Path = _env_path("TMP_DIR", BASE_DIR / "tmp")

    access_password: str = os.getenv("ACCESS_PASSWORD", "").strip()
    secret_key: str = os.getenv("SECRET_KEY", "dev-only-secret-change-me")
    session_ttl_days: int = _env_int("SESSION_TTL_DAYS", 7, 1)
    cookie_secure: bool = _env_bool("COOKIE_SECURE", False)
    trust_proxy: bool = _env_bool("TRUST_PROXY", False)
    allow_local_urls: bool = _env_bool("ALLOW_LOCAL_URLS", False)

    rate_limit_per_minute: int = _env_int("RATE_LIMIT_PER_MINUTE", 60, 1)
    heavy_rate_limit_per_minute: int = _env_int("HEAVY_RATE_LIMIT_PER_MINUTE", 20, 1)
    cleanup_interval_minutes: int = _env_int("CLEANUP_INTERVAL_MINUTES", 60, 1)
    max_concurrent_tasks: int = _env_int("MAX_CONCURRENT_TASKS", 2, 1)
    max_batch_urls: int = _env_int("MAX_BATCH_URLS", 20, 1)
    playlist_limit_max: int = _env_int("PLAYLIST_LIMIT_MAX", 50, 1)
    max_file_size_mb: int = _env_int("MAX_FILE_SIZE_MB", 2048, 1)
    task_ttl_hours: int = _env_int("TASK_TTL_HOURS", 24, 1)
    ffmpeg_location: str = _detect_ffmpeg_location()
    yt_dlp_cookies_file: str = os.getenv("YTDLP_COOKIES_FILE", "").strip()
    probe_timeout_seconds: int = _env_int("PROBE_TIMEOUT_SECONDS", 30, 5)
    download_timeout_seconds: int = _env_int("DOWNLOAD_TIMEOUT_SECONDS", 1800, 60)

    # 代理池：动态获取出口 IP，仅用于 B 站链路；留空或未启用时直连。
    proxy_pool_enabled: bool = _env_bool("PROXY_POOL_ENABLED", False)
    proxy_pool_api_url: str = os.getenv("PROXY_POOL_API_URL", "").strip()
    proxy_pool_api_key: str = os.getenv("PROXY_POOL_API_KEY", "").strip()
    # 坏代理剔除接口的基础地址，如 http://127.0.0.1:5010/delete；留空则不剔除。
    proxy_pool_delete_url: str = os.getenv("PROXY_POOL_DELETE_URL", "").strip()
    proxy_pool_ttl_seconds: int = _env_int("PROXY_POOL_TTL_SECONDS", 60, 1)
    proxy_pool_timeout_seconds: int = _env_int("PROXY_POOL_TIMEOUT_SECONDS", 10, 1)

    ai_api_key: str = os.getenv("OPENAI_API_KEY", "").strip()
    ai_base_url: str = os.getenv("AI_BASE_URL", "https://api.openai.com/v1").strip().rstrip("/")
    ai_model: str = os.getenv("AI_MODEL", "gpt-4o-mini").strip()
    vip_demo_code: str = os.getenv("VIP_DEMO_CODE", "WHALE-PRO-2026").strip().upper()
    compliance_notice: str = os.getenv(
        "COMPLIANCE_NOTICE",
        "仅下载你有权保存的内容 · 不破解付费墙与版权保护机制",
    ).strip()

    cors_allow_origins: tuple[str, ...] = tuple(
        origin.strip() for origin in os.getenv("CORS_ALLOW_ORIGINS", "").split(",") if origin.strip()
    )
    host: str = os.getenv("HOST", "0.0.0.0")
    port: int = _env_int("PORT", 8000, 1)

    def ensure_dirs(self) -> None:
        self.download_dir.mkdir(parents=True, exist_ok=True)
        self.tmp_dir.mkdir(parents=True, exist_ok=True)


settings = Settings()
