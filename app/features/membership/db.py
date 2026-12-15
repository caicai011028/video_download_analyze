"""会员体系 SQLite 持久化：用户、订单、事件幂等、每日配额。"""
from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from .config import config

_LOCK = threading.RLock()


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(str(config.database_path), timeout=10, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 10000")
    return conn


@contextmanager
def connection() -> Iterator[sqlite3.Connection]:
    """线程安全的 SQLite 连接上下文，写入用事务、读取自动提交。"""
    with _LOCK:
        conn = _connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


def init_db() -> None:
    path = Path(config.database_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with connection() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id            TEXT PRIMARY KEY,
                email         TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                is_vip        INTEGER NOT NULL DEFAULT 0,
                created_at    REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS orders (
                id                 TEXT PRIMARY KEY,
                user_id            TEXT NOT NULL REFERENCES users(id),
                stripe_session_id  TEXT UNIQUE,
                status             TEXT NOT NULL,
                amount             INTEGER NOT NULL,
                checkout_url       TEXT,
                created_at         REAL NOT NULL,
                paid_at            REAL
            );
            CREATE INDEX IF NOT EXISTS idx_orders_user_status
                ON orders(user_id, status);
            CREATE TABLE IF NOT EXISTS processed_events (
                event_id   TEXT PRIMARY KEY,
                created_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS usage_daily (
                user_key TEXT NOT NULL,
                feature  TEXT NOT NULL,
                day      TEXT NOT NULL,
                count    INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (user_key, feature, day)
            );
            """
        )
