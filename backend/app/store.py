"""落库：SQLite 单文件，用户的账号与业务状态都在这里。

为什么状态整块存成 JSON，而不是拆成 pets / events / tasks 三张表：
  业务状态是一个整体（事件被确认后要建任务、任务完成要结算积分、积分影响等级），
  拆表就得在事务里跨表维护一致性，等于把现在的内存逻辑重写一遍。
  初赛要的是「重启不丢」和「换账号不串」，整块 JSON 用最小改动拿到这两点；
  等真的需要按时间范围查询事件时，再把 events 单独抽表，那时代码也稳定了。

并发口径（重要）：
  业务状态仍是单份内存字典，靠中间件在请求进入时切到本用户、退出时写回。
  应用层会在完整的「装载→执行业务→写回」请求周期持有异步锁，保证同进程内
  多用户并发时不会交叉写入。桌面版是单进程部署；若未来改为多进程或多实例，
  需要把状态事务下沉到数据库，而不能依赖进程内锁。
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Callable

from app.paths import data_dir

# 同一进程内串行化切换与写回，避免两个请求交错时把状态写到别人账上
_LOCK = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id    TEXT PRIMARY KEY,
    user_name  TEXT UNIQUE,
    nickname   TEXT NOT NULL,
    pass_hash  TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS user_state (
    user_id    TEXT PRIMARY KEY,
    payload    TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


def db_path() -> Path:
    return data_dir() / "pawnews.db"


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(db_path(), timeout=10)
    conn.row_factory = sqlite3.Row
    # WAL 让读不被写阻塞；桌面端只有一个进程，主要图个稳
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


def init_db() -> None:
    with _LOCK, connect() as conn:
        conn.executescript(SCHEMA)


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


# ---------------------------------------------------------------- 用户

def find_user(user_name: str) -> dict[str, Any] | None:
    with _LOCK, connect() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE user_name = ?", (user_name,)
        ).fetchone()
    return dict(row) if row else None


def get_user(user_id: str) -> dict[str, Any] | None:
    with _LOCK, connect() as conn:
        row = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
    return dict(row) if row else None


def create_user(
    user_name: str, nickname: str, pass_hash: str | None = None
) -> dict[str, Any]:
    """新建用户。user_name 冲突时由调用方决定是报错还是复用。"""
    user_id = f"u_{int(time.time() * 1000)}_{abs(hash(user_name)) % 10000}"
    with _LOCK, connect() as conn:
        conn.execute(
            "INSERT INTO users (user_id, user_name, nickname, pass_hash, created_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (user_id, user_name, nickname, pass_hash, _now()),
        )
    return {"user_id": user_id, "user_name": user_name, "nickname": nickname}


def ensure_user(user_name: str, nickname: str) -> dict[str, Any]:
    """演示登录用：有就复用，没有就建一个无密码账号。"""
    existing = find_user(user_name)
    if existing:
        return {
            "user_id": existing["user_id"],
            "user_name": existing["user_name"],
            "nickname": existing["nickname"],
        }
    return create_user(user_name, nickname, None)


# ---------------------------------------------------------------- 状态

def get_state(user_id: str) -> dict[str, Any] | None:
    with _LOCK, connect() as conn:
        row = conn.execute(
            "SELECT payload FROM user_state WHERE user_id = ?", (user_id,)
        ).fetchone()
    if not row:
        return None
    try:
        value = json.loads(row["payload"])
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None


def put_state(user_id: str, payload: dict[str, Any]) -> None:
    blob = json.dumps(payload, ensure_ascii=False)
    with _LOCK, connect() as conn:
        conn.execute(
            "INSERT INTO user_state (user_id, payload, updated_at) VALUES (?, ?, ?)"
            " ON CONFLICT(user_id) DO UPDATE SET payload = excluded.payload,"
            " updated_at = excluded.updated_at",
            (user_id, blob, _now()),
        )


class StateBinder:
    """把「单份全局状态字典」绑到当前请求的用户上。

    用法：中间件里 activate(user_id) → 处理请求 → persist()。
    activate 只在用户变化时才读写数据库，同一个人连续操作没有额外开销。
    """

    def __init__(self, state: dict[str, Any], factory: Callable[[], dict[str, Any]]):
        self._state = state
        self._factory = factory
        self._user: str | None = None

    @property
    def user_id(self) -> str | None:
        return self._user

    def activate(self, user_id: str) -> None:
        with _LOCK:
            if self._user == user_id:
                return
            payload = get_state(user_id)
            if payload is None:
                payload = self._factory()
                put_state(user_id, payload)
            self._state.clear()
            self._state.update(payload)
            self._user = user_id

    def persist(self) -> None:
        with _LOCK:
            if self._user:
                put_state(self._user, self._state)

    def reset(self) -> None:
        """把当前用户恢复到初始状态（答辩现场的「重置演示数据」）。"""
        with _LOCK:
            if not self._user:
                return
            fresh = self._factory()
            self._state.clear()
            self._state.update(fresh)
            put_state(self._user, fresh)
