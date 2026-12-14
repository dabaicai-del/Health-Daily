"""落库：SQLite 单文件，用户的账号与业务状态都在这里。

## 两层存储，各管各的

- `user_state.payload` 存的是**整块业务状态 JSON**：事件被确认后要建任务、任务完成要结算积分、
  积分影响等级。这些是跨对象的原子操作，拆成散表就得在事务里维护一致性，等于把内存逻辑重写一遍。
- `events` / `tasks` / `observations` / `product_events` 是**查询镜像**：为按时间范围查、
  聚合、保留策略、产品指标准备的。写入时机是每次请求结束（`StateBinder.persist`），
  整表替换保证幂等，读仍然走 JSON —— 这样迁移期间不会出现"两边不一致"的窗口。

为什么现在才抽：初赛只要「重启不丢」「换账号不串」，整块 JSON 用最小改动就拿到了；
等到产品指标、episode 查询、按天聚合真的需要按时间范围读时，再把镜像补上。

## 并发口径（重要）

业务状态仍是单份内存字典，靠中间件在请求进入时切到本用户、退出时写回。
应用层会在完整的「装载→执行业务→写回」请求周期持有异步锁，保证同进程内
多用户并发时不会交叉写入。桌面版是单进程部署；若未来改为多进程或多实例，
需要把状态事务下沉到数据库，而不能依赖进程内锁。
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator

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

-- 查询镜像：事件。整表替换写入，读仍走 user_state。
CREATE TABLE IF NOT EXISTS events (
    user_id      TEXT NOT NULL,
    event_id     TEXT NOT NULL,
    behavior_code TEXT NOT NULL,
    bucket       TEXT,
    confidence   REAL,
    source       TEXT,
    ai_generated INTEGER DEFAULT 0,
    simulated    INTEGER DEFAULT 0,
    detected_at  TEXT NOT NULL,
    reviewed     INTEGER DEFAULT 0,
    corrected_behavior TEXT,
    payload      TEXT NOT NULL,
    position     INTEGER DEFAULT 0,
    PRIMARY KEY (user_id, event_id)
);
CREATE INDEX IF NOT EXISTS idx_events_time ON events(user_id, detected_at DESC);

CREATE TABLE IF NOT EXISTS tasks (
    user_id    TEXT NOT NULL,
    task_id    TEXT NOT NULL,
    action_id  TEXT NOT NULL,
    status     TEXT NOT NULL,
    due_at     TEXT,
    created_at TEXT,
    source_event_id TEXT,
    payload    TEXT NOT NULL,
    position   INTEGER DEFAULT 0,
    PRIMARY KEY (user_id, task_id)
);
CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(user_id, status);

-- 只追加：行为观测。按 (user, at, behavior) 去重，重复同步不会翻倍。
CREATE TABLE IF NOT EXISTS observations (
    user_id    TEXT NOT NULL,
    at         TEXT NOT NULL,
    behavior   TEXT NOT NULL,
    confidence REAL,
    source     TEXT,
    reason     TEXT,
    PRIMARY KEY (user_id, at, behavior)
);
CREATE INDEX IF NOT EXISTS idx_obs_time ON observations(user_id, at);

-- 只追加：产品漏斗事件（展示/确认/纠正/采纳/完成/打开）。
CREATE TABLE IF NOT EXISTS product_events (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    name    TEXT NOT NULL,
    at      TEXT NOT NULL,
    detail  TEXT
);
CREATE INDEX IF NOT EXISTS idx_product_events ON product_events(user_id, name, at);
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


@contextmanager
def connection() -> Iterator[sqlite3.Connection]:
    """借一个连接，出作用域时**关闭**。

    不能只写 `with connect() as conn:` —— 那个上下文管理器只提交事务、不关连接。
    Windows 上未关闭的连接会一直占着 .db 与 -wal 文件：测试里的临时目录删不掉，
    长时间运行的进程也会攒下一堆文件句柄。
    """
    conn = connect()
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def init_db() -> None:
    with _LOCK, connection() as conn:
        conn.executescript(SCHEMA)
        _migrate(conn)


def acquire_single_instance_lock():
    """同一时刻只允许一个后端进程写这个数据库。

    为什么需要：业务状态在**进程内字典**里，靠进程内锁串行化（见模块文档）。
    两个进程各持一份内存状态写同一个 SQLite，会互相覆盖 —— 而症状是"数据偶尔丢了"，
    极难查。桌面壳本来就是单实例，这条是在命令行误开第二个 uvicorn 时拦住。

    返回的文件句柄要一直持有（进程退出自动释放）；拿不到锁时抛 RuntimeError。
    """
    lock_path = Path(str(db_path()) + ".lock")
    handle = open(lock_path, "w", encoding="utf-8")
    try:
        if os.name == "nt":
            import msvcrt

            handle.write("lock")
            handle.flush()
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as error:
        handle.close()
        raise RuntimeError(
            f"另一个后端进程正在使用同一个数据库（{lock_path}）。"
            "请先停掉它：本服务是单进程设计，双开会让两个进程互相覆盖内存状态。"
        ) from error
    return handle


def _migrate(conn: sqlite3.Connection) -> None:
    """老库补列。SQLite 的 CREATE TABLE IF NOT EXISTS 不会给已存在的表加字段。"""
    for table in ("events", "tasks"):
        columns = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
        if "position" not in columns:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN position INTEGER DEFAULT 0")


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


# ---------------------------------------------------------------- 用户

def find_user(user_name: str) -> dict[str, Any] | None:
    with _LOCK, connection() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE user_name = ?", (user_name,)
        ).fetchone()
    return dict(row) if row else None


def get_user(user_id: str) -> dict[str, Any] | None:
    with _LOCK, connection() as conn:
        row = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
    return dict(row) if row else None


def create_user(
    user_name: str, nickname: str, pass_hash: str | None = None
) -> dict[str, Any]:
    """新建用户。user_name 冲突时由调用方决定是报错还是复用。"""
    user_id = f"u_{int(time.time() * 1000)}_{abs(hash(user_name)) % 10000}"
    with _LOCK, connection() as conn:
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

#: 这三样的事实存在表里，不再进 JSON 大字段。JSON 只留 UI 状态（形象、宠物、计数、设置）。
DERIVED_KEYS = ("events", "tasks", "observations")


def get_state(user_id: str) -> dict[str, Any] | None:
    with _LOCK, connection() as conn:
        row = conn.execute(
            "SELECT payload FROM user_state WHERE user_id = ?", (user_id,)
        ).fetchone()
    if not row:
        return None
    try:
        value = json.loads(row["payload"])
    except json.JSONDecodeError:
        return None
    if not isinstance(value, dict):
        return None
    return _with_derived(user_id, value)


def _with_derived(user_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    """把表里的事实合并回内存状态。

    新版 JSON 里**没有** `events`/`tasks`/`observations` 这三个键；老库的 JSON 里还带着。
    所以"键不存在"才是"该从表里读"，而不是"数组为空" —— 空数组是合法的业务状态
    （新账号、刚重置），拿它去猜会读到上一次的残留。
    """
    if "events" not in payload:
        payload["events"] = load_events(user_id)
    if "tasks" not in payload:
        payload["tasks"] = load_tasks(user_id)
    if "observations" not in payload:
        payload["observations"] = load_observations(user_id)
    return payload


def put_state(user_id: str, payload: dict[str, Any], *, strip_derived: bool = True) -> None:
    """写 JSON。默认剥掉三个大字段 —— 它们已经进表了。

    `strip_derived=False` 是**保险**：表写入失败时仍把全量写进 JSON，
    宁可暂时冗余，也不能因为一次磁盘抖动把用户的事件丢掉。
    """
    data = {k: v for k, v in payload.items() if k not in DERIVED_KEYS} if strip_derived else payload
    blob = json.dumps(data, ensure_ascii=False)
    with _LOCK, connection() as conn:
        conn.execute(
            "INSERT INTO user_state (user_id, payload, updated_at) VALUES (?, ?, ?)"
            " ON CONFLICT(user_id) DO UPDATE SET payload = excluded.payload,"
            " updated_at = excluded.updated_at",
            (user_id, blob, _now()),
        )


def load_events(user_id: str) -> list[dict[str, Any]]:
    """按内存里的顺序还原事件（position 就是同步时的列表下标）。"""
    return _load_positions(user_id, "events")


def load_tasks(user_id: str) -> list[dict[str, Any]]:
    return _load_positions(user_id, "tasks")


def _load_positions(user_id: str, table: str) -> list[dict[str, Any]]:
    with _LOCK, connection() as conn:
        rows = conn.execute(
            f"SELECT payload FROM {table} WHERE user_id = ? ORDER BY position ASC, rowid ASC",
            (user_id,),
        ).fetchall()
    return [_maybe_json(row["payload"]) for row in rows]


def load_observations(user_id: str) -> list[dict[str, Any]]:
    with _LOCK, connection() as conn:
        rows = conn.execute(
            "SELECT at, behavior, confidence, source, reason FROM observations"
            " WHERE user_id = ? ORDER BY at ASC",
            (user_id,),
        ).fetchall()
    return [
        {
            "at": row["at"],
            "behavior": row["behavior"],
            "confidence": row["confidence"],
            "source": row["source"],
            "reason": row["reason"],
        }
        for row in rows
    ]


def _maybe_json(value: str) -> dict[str, Any]:
    try:
        parsed = json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


# ---------------------------------------------------------------- 查询镜像

def _blob(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def sync_derived(user_id: str, state: dict[str, Any]) -> bool:
    """把事件 / 任务 / 观测**落成事实**（JSON 里已经不再保存它们）。

    事件与任务**整表替换**（数量小、幂等、不用维护更新钩子），`position` 保留内存里的顺序
    —— 事件是新的在前、任务是插入序，重启后必须一致。观测只补新行，以 `MAX(at)` 为水位，
    兼容"状态里只留最近 10000 条"的裁剪。

    返回值表示"是否完整写成功"：调用方据此决定要不要从 JSON 里剥掉这三个字段。
    失败时**不能剥**，否则数据就真丢了。
    """
    try:
        with _LOCK, connection() as conn:
            events = [e for e in (state.get("events") or []) if isinstance(e, dict) and e.get("event_id")]
            conn.execute("DELETE FROM events WHERE user_id = ?", (user_id,))
            conn.executemany(
                "INSERT INTO events (user_id, event_id, behavior_code, bucket, confidence, source,"
                " ai_generated, simulated, detected_at, reviewed, corrected_behavior, payload, position)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                [
                    (
                        user_id, e["event_id"], e.get("behavior_code") or "unknown", e.get("bucket"),
                        e.get("confidence"), e.get("source"), int(bool(e.get("ai_generated"))),
                        int(bool(e.get("simulated"))), e.get("detected_at") or "", int(bool(e.get("reviewed"))),
                        e.get("corrected_behavior"), _blob(e), index,
                    )
                    for index, e in enumerate(events)
                ],
            )

            tasks = [t for t in (state.get("tasks") or []) if isinstance(t, dict) and t.get("task_id")]
            conn.execute("DELETE FROM tasks WHERE user_id = ?", (user_id,))
            conn.executemany(
                "INSERT INTO tasks (user_id, task_id, action_id, status, due_at, created_at,"
                " source_event_id, payload, position) VALUES (?,?,?,?,?,?,?,?,?)",
                [
                    (
                        user_id, t["task_id"], t.get("action_id") or "", t.get("status") or "pending",
                        t.get("due_at"), t.get("created_at"), t.get("source_event_id"), _blob(t), index,
                    )
                    for index, t in enumerate(tasks)
                ],
            )

            observations = [o for o in (state.get("observations") or []) if isinstance(o, dict) and o.get("at")]
            watermark = conn.execute(
                "SELECT MAX(at) AS m FROM observations WHERE user_id = ?", (user_id,)
            ).fetchone()["m"]
            if not observations:
                conn.execute("DELETE FROM observations WHERE user_id = ?", (user_id,))
            else:
                fresh = [o for o in observations if not watermark or str(o["at"]) > str(watermark)]
                if fresh:
                    conn.executemany(
                        "INSERT OR IGNORE INTO observations (user_id, at, behavior, confidence, source, reason)"
                        " VALUES (?,?,?,?,?,?)",
                        [
                            (user_id, str(o["at"]), o.get("behavior") or "unknown", o.get("confidence"),
                             o.get("source"), o.get("reason"))
                            for o in fresh
                        ],
                    )
        return True
    except sqlite3.Error as error:  # pragma: no cover - 只在磁盘异常时触发
        print(f"[store] 事实表写入失败（{error}），本次退回把全量写进 JSON")
        return False


def record_product_event(user_id: str, name: str, detail: dict[str, Any] | None = None,
                         at: str | None = None) -> None:
    """记一条产品漏斗事件。只追加，不去重 —— 同一动作做两次就是两次。"""
    try:
        with _LOCK, connection() as conn:
            conn.execute(
                "INSERT INTO product_events (user_id, name, at, detail) VALUES (?,?,?,?)",
                (user_id, name, at or _now(), _blob(detail) if detail else None),
            )
    except sqlite3.Error as error:  # pragma: no cover
        print(f"[store] 产品事件写入失败（{error}），不影响业务")


def count_product_events(user_id: str, names: Iterable[str] | None = None,
                         since: str | None = None) -> dict[str, int]:
    """按名字计数。默认返回所有名字的计数，缺的补 0。"""
    wanted = list(names or [])
    query = "SELECT name, COUNT(*) AS c FROM product_events WHERE user_id = ?"
    params: list[Any] = [user_id]
    if since:
        query += " AND at >= ?"
        params.append(since)
    query += " GROUP BY name"
    with _LOCK, connection() as conn:
        rows = conn.execute(query, params).fetchall()
    counts = {row["name"]: row["c"] for row in rows}
    return {name: counts.get(name, 0) for name in wanted} if wanted else counts


def list_product_events(user_id: str) -> list[dict[str, Any]]:
    """取这个用户全部产品事件（只含 name / at）。

    量很小（一次演示几十到几百条），交给上层按业务日分桶比在 SQL 里做时区换算清楚
    —— UTC+8 业务日边界写成 SQL 条件很容易错一天。
    """
    with _LOCK, connection() as conn:
        rows = conn.execute(
            "SELECT name, at FROM product_events WHERE user_id = ? ORDER BY at", (user_id,)
        ).fetchall()
    return [{"name": row["name"], "at": row["at"]} for row in rows]


def events_between(user_id: str, start: str, end: str) -> list[dict[str, Any]]:
    """按时间范围读事件（镜像表）。给 episode 与产品指标用，不参与主链路判定。"""
    with _LOCK, connection() as conn:
        rows = conn.execute(
            "SELECT payload FROM events WHERE user_id = ? AND detected_at >= ? AND detected_at < ?"
            " ORDER BY detected_at",
            (user_id, start, end),
        ).fetchall()
    result = []
    for row in rows:
        try:
            result.append(json.loads(row["payload"]))
        except json.JSONDecodeError:
            continue
    return result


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
                # 新用户：表里还没有事实，JSON 里保留空数组即可（_with_derived 只在缺键时读表）
                put_state(user_id, payload)
            self._state.clear()
            self._state.update(payload)
            self._user = user_id

    def persist(self) -> None:
        with _LOCK:
            if not self._user:
                return
            # 顺序很重要：先把事实写进表，写成功了才允许从 JSON 里剥掉那三个字段。
            # 反过来一旦表写失败，用户的事件就只剩内存里一份。
            synced = sync_derived(self._user, self._state)
            put_state(self._user, self._state, strip_derived=synced)

    def reset(self) -> None:
        """把当前用户恢复到初始状态（答辩现场的「重置演示数据」）。"""
        with _LOCK:
            if not self._user:
                return
            fresh = self._factory()
            self._state.clear()
            self._state.update(fresh)
            # 重置要把表里的事实一起清掉，否则下次读取会把"上一场"的事件捞回来
            synced = sync_derived(self._user, fresh)
            put_state(self._user, fresh, strip_derived=synced)
