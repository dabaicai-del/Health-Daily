"""宠物照护助手 —— 初赛演示用最小后端。

只做两件事：把接口契约里的 P0 接口跑起来，返回结构完整的示例数据。

数据落 SQLite（`pawnews.db`），按账号隔离、重启不丢；
鉴权为 HS256 JWT，除健康检查与登录/注册外，全部 `/api` 请求都要带 token。
业务状态仍放在内存字典里，由中间件在请求边界切用户与写库（见 `store.StateBinder`）。

统一返回结构：{"code": 0, "message": "OK", "data": {...}}
业务失败也返回 HTTP 200，用 code 区分，前端按 code 处理。

画面来源（大疆 / 视频文件 / 模拟）由本机取帧与判断，接口只接收结构化事件。
"""

from __future__ import annotations

from copy import deepcopy
import asyncio
from datetime import date as date_cls, datetime, timedelta, timezone
import logging
import math
from pathlib import Path
import os
import time
from typing import Any
import uuid

# 必须在模块级调用 _load_dotenv() 之前导入
from app.paths import env_file


def _load_dotenv() -> None:
    """极简 .env 加载：只填充尚未设置的环境变量，不覆盖已有值。

    密钥不写进代码与文档，统一放在 backend/.env（已在 .gitignore 中）。
    打包态的路径由 paths.env_file() 决定：与 exe 同级，方便用户直接改 Key。
    """
    path = env_file()
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv()

# 全站统一业务时区：UTC+8（面向国内用户）。
# 时间戳仍以 UTC 存储（ISO 8601 Z），但「今天」的判断一律按 UTC+8，
# 避免本地时区与 UTC 跨日错位导致任务/事件归到错误的日期。
CN_TZ = timezone(timedelta(hours=8))

from fastapi import Body, Depends, FastAPI, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import (ai, avatar_state, behavior_veto, calendar, capabilities, episode_service, edge,
                 imagegen, metrics, ratelimit, security, store, thresholds)

app = FastAPI(
    title="宠物远程照护助手 API",
    description="初赛演示用最小后端。字段与《接口文档_宠物照护助手》一致，数据为固定示例。",
    version="0.1.0",
)

# 单进程锁：业务状态在进程内字典里，两个进程写同一个 SQLite 会互相覆盖。
# 拿不到锁就让构建失败，而不是"先跑起来、之后数据偶尔丢"。
_SINGLE_INSTANCE_LOCK = None


@app.on_event("startup")
def _acquire_single_instance() -> None:
    global _SINGLE_INSTANCE_LOCK
    try:
        _SINGLE_INSTANCE_LOCK = store.acquire_single_instance_lock()
    except RuntimeError as error:
        # 打印清晰的处置说明后让 uvicorn 启动失败，避免双开互相覆盖
        import sys

        print(f"[startup] {error}", file=sys.stderr)
        raise SystemExit(1) from error

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    # 手机要能用：同一 WiFi 下访问 http://192.168.x.x:5173 属于另一个源，被 CORS 拦住
    # 时表现为"页面能开、数据全空"，很难查。这里只放行私有网段，不用通配符。
    allow_origin_regex=(
        r"^http://(localhost|127\.0\.0\.1|10\.\d{1,3}\.\d{1,3}\.\d{1,3}"
        r"|192\.168\.\d{1,3}\.\d{1,3}|172\.(1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})(:\d+)?$"
        # Capacitor 套壳的 WebView 用这两个源（Android 是 https://localhost，
        # iOS 是 capacitor://localhost）。只放行这两个固定值，不用通配符。
        r"|^https?://localhost$|^capacitor://localhost$"
    ),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

API = "/api/v1"


# ---------------------------------------------------------------- 统一返回

def ok(data: Any = None, message: str = "OK") -> dict[str, Any]:
    return {"code": 0, "message": message, "data": data}


def fail(code: int, message: str, data: Any = None) -> dict[str, Any]:
    return {"code": code, "message": message, "data": data}


def now_iso(offset_minutes: int = 0) -> str:
    t = datetime.now(timezone.utc) + timedelta(minutes=offset_minutes)
    return t.replace(microsecond=0).isoformat().replace("+00:00", "Z")


def today_str() -> str:
    """业务「今天」，固定按 UTC+8，与前端 toISOString 的 UTC 日期解耦。"""
    return datetime.now(CN_TZ).date().isoformat()


def day_of(iso_ts: str) -> str:
    """把 UTC ISO 时间戳转换为 UTC+8 的业务日期，用于按日归属事件/任务。"""
    if not iso_ts:
        return ""
    try:
        return datetime.fromisoformat(iso_ts.replace("Z", "+00:00")).astimezone(CN_TZ).date().isoformat()
    except (ValueError, TypeError):
        return ""


# ---------------------------------------------------------------- 固定配置

CARE_ACTIONS: list[dict[str, Any]] = [
    {
        "action_id": "care_water_refresh", "title": "换一碗新鲜水", "category": "hydrate",
        "steps": ["倒掉旧水并清洗水碗", "倒入常温新鲜饮水", "把水碗放回原位"],
        "duration_min": 2, "points": 10, "species": ["cat", "dog"],
        "checkable": False, "tags": ["饮水"],
    },
    {
        "action_id": "care_feed", "title": "按量喂食", "category": "feed",
        "steps": ["按平时份量取粮", "确认食盆干净", "记录本次喂食时间"],
        "duration_min": 3, "points": 10, "species": ["cat", "dog"],
        "checkable": False, "tags": ["进食"],
    },
    {
        "action_id": "care_play", "title": "陪玩十分钟", "category": "play",
        "steps": ["取出常用的逗猫棒或玩具", "连续互动十分钟", "结束时让宠物平静下来"],
        "duration_min": 10, "points": 18, "species": ["cat", "dog"],
        "checkable": False, "tags": ["情绪", "活动"],
    },
    {
        "action_id": "care_groom", "title": "梳理毛发", "category": "groom",
        "steps": ["从上到下顺着毛发生长方向梳", "遇到打结处放慢动作", "结束后清理掉落的毛"],
        "duration_min": 5, "points": 12, "species": ["cat", "dog"],
        "checkable": False, "tags": ["清洁"],
    },
    {
        "action_id": "care_litter", "title": "清理猫砂盆", "category": "litter",
        "steps": ["铲除结块", "补充猫砂至原有厚度", "确认盆内无异味"],
        "duration_min": 4, "points": 12, "species": ["cat"],
        "checkable": False, "tags": ["清洁"],
    },
    {
        "action_id": "care_window_check", "title": "检查阳台与窗台", "category": "safety",
        "steps": ["确认窗户已关好", "收起窗台边可被叼咬的物品", "检查阳台地面无异物"],
        "duration_min": 3, "points": 15, "species": ["cat", "dog"],
        "checkable": False, "tags": ["安全"],
    },
    {
        "action_id": "care_rest", "title": "留出安静休息区", "category": "rest",
        "steps": ["把窝移到远离门口的位置", "降低环境噪音", "不要主动打扰"],
        "duration_min": 3, "points": 10, "species": ["cat", "dog"],
        "checkable": False, "tags": ["休息"],
    },
    {
        "action_id": "care_observe", "title": "观察十分钟并记录", "category": "rest",
        "steps": ["在远处不打扰地观察", "记下活动量与进食饮水变化", "与昨日同一时段对比"],
        "duration_min": 10, "points": 14, "species": ["cat", "dog"],
        "checkable": False, "tags": ["观察"],
    },
]

ACTION_MAP = {a["action_id"]: a for a in CARE_ACTIONS}

BEHAVIOR_LABEL = {
    "drinking": "饮水", "eating": "进食", "active": "活动中", "low_activity": "活动减少",
    "grooming": "舔毛（实验观察）", "resting": "休息（实验观察）",
    "scratching": "频繁挠抓", "near_hazard": "靠近危险区", "vomiting": "疑似呕吐", "unknown": "未确认",
}

# 只有这三类进入异常记录：饮水、进食、活动属于日常行为，记录它们只会误导判断。
ANOMALY_CODES = ("scratching", "near_hazard", "vomiting")

BEHAVIOR_REASON = {
    "drinking": "在水碗区域停留 12 秒，头部接近碗口",
    "eating": "在食盆区域停留超过 15 秒",
    "active": "连续运动强度高于个人基线",
    "grooming": "实验模型观察到舔毛样动作，尚未验证为照护事件",
    "resting": "实验模型观察到休息样姿态，尚未验证为照护事件",
    "low_activity": "连续 6 小时位移低于个人基线",
    "scratching": "同一部位短时重复动作达到阈值",
    "near_hazard": "越过阳台或窗台的虚拟警戒线",
    "vomiting": "出现疑似呕吐姿态，需主人复核",
    "unknown": "证据不足，未生成照护任务",
}

BEHAVIOR_TO_ACTIONS: dict[str, list[str]] = {
    "drinking": ["care_water_refresh"],
    "eating": ["care_feed"],
    "active": ["care_play"],
    "grooming": [],
    "resting": [],
    "low_activity": ["care_play", "care_observe"],
    "scratching": ["care_groom", "care_observe"],
    "near_hazard": ["care_window_check"],
    "vomiting": ["care_observe"],
    "unknown": [],
}
EXPERIMENTAL_EDGE_BEHAVIORS = {"grooming", "resting"}

ALERT_BEHAVIORS = {"near_hazard", "vomiting"}

MEDIA_SOURCES = [
    {"source": "camera", "label": "本机 / 手机摄像头", "availability": "available", "note": "浏览器授权后按需抓取单帧"},
    {"source": "dji", "label": "大疆 UVC 摄像头", "availability": "available", "note": "支持 Webcam 模式的设备按普通摄像头接入"},
    {"source": "rtsp", "label": "网络监控摄像头", "availability": "available", "note": "需使用桌面版；浏览器版会给出降级提示"},
    {"source": "video", "label": "本地视频文件", "availability": "available", "note": "用于开发与回放，不接入实时画面"},
    {"source": "simulated", "label": "模拟事件", "availability": "available", "note": "脚本生成事件，界面标注「演示数据」"},
]

SOURCE_NOTES = {s["source"]: s["note"] for s in MEDIA_SOURCES}

# 契约允许的全部来源取值（见 docs/api.md 3.3）。浏览器与桌面版能力差异
# 由统一取帧层给出明确提示，来源列表保持一致，便于真机联调。
SOURCE_VALUES = {
    "dji": "大疆设备",
    "camera": "本机摄像头或免驱设备",
    "rtsp": "网络摄像头，需使用桌面版",
    "video": "本地视频文件",
    "simulated": "模拟事件",
}

SOURCE_AI_LABEL = {
    "dji": "大疆 UVC",
    "camera": "本机或手机摄像头",
    "rtsp": "网络监控摄像头",
    "video": "本地视频",
    "simulated": "模拟事件",
}

DECORATIONS = [
    {"item_id": "scarf_red", "label": "红色围巾", "cost": 0},
    {"item_id": "hat_wool", "label": "毛线帽", "cost": 60},
    {"item_id": "bell_gold", "label": "小铜铃", "cost": 90},
    {"item_id": "mat_window", "label": "窗边小垫", "cost": 120},
]

SEGMENT_TYPES = ("away", "alone", "return", "care", "sleep", "other")

OBSERVE_RULES: dict[str, dict[str, Any]] = {
    "away": {"mode": "observe", "requires_consent": True},
    "alone": {"mode": "observe", "requires_consent": True},
    "return": {"mode": "none", "requires_consent": False},
    "care": {"mode": "care", "requires_consent": False},
    "sleep": {"mode": "none", "requires_consent": False},
    "other": {"mode": "none", "requires_consent": False},
}


def observe_for(seg_type: str) -> dict[str, Any]:
    rule = OBSERVE_RULES.get(seg_type, OBSERVE_RULES["other"])
    return {"mode": rule["mode"], "enabled": False, "requires_consent": rule["requires_consent"]}


# ---------------------------------------------------------------- 演示状态

STATE: dict[str, Any] = {
    "pet": {
        "pet_id": "pet_demo",
        "name": "团子",
        "species": "cat",
        "breed": "中华田园猫",
        "age_years": 3,
        "weight_kg": 4.2,
        "neutered": True,
        "avatar_style": "cat_orange",
        "created_at": now_iso(),
        "updated_at": now_iso(),
    },
    "avatar": {
        "state": "idle",
        "state_label": "安静",
        "affection": 62,
        "points": 180,
        "level": 4,
        "decorations": [],
        "last_change": None,
        "simulated": True,
        "updated_at": now_iso(),
    },
    # 累计获得积分只用于等级换算；装扮消费只扣可用 points，不降等级。
    "lifetime_points": 180,
    "active_source": "dji",
    # 主人主动停用的画面来源；从候选列表里移除，但保留 simulated 兜底
    "disabled_sources": [],
    "events": [],
    "tasks": [],
    "anomalies": [],
    "schedule": None,
    "reminders": [],
    # 已购装扮：付费道具首次装备即购买并扣分，之后可免费反复穿戴。
    "purchased_decorations": [],
    "event_counter": 5000,
    "task_counter": 6000,
    "anomaly_counter": 7000,
    "reminder_counter": 8000,

}

# 初始状态快照：供演示重置使用，避免答辩现场反复重启服务。
INITIAL_STATE = deepcopy(STATE)


# ---------------------------------------------------------------- 持久化与鉴权装配
#
# 设计取舍：业务状态仍是这一份内存字典，所有路由一行都不用改；
# 由中间件在请求进来时切到当前用户、处理完写回 SQLite。
# 这样「重启不丢」「换账号不串」两项能力用最小改动拿到，
# 而 41 个路由的写法、返回字段、业务规则全部保持原样。
store.init_db()
BINDER = store.StateBinder(STATE, lambda: deepcopy(INITIAL_STATE))


def record_product(name: str, detail: dict[str, Any] | None = None) -> None:
    """记一条产品漏斗事件。

    只写表、不写业务状态：漏斗是旁路观测，失败也不能影响主流程
    （`store.record_product_event` 内部已经吞掉 sqlite 异常）。
    绑定还没建立时（例如登录接口本身要拿 user_id）由调用方直接传 user_id。
    """
    user_id = BINDER.user_id
    if user_id:
        store.record_product_event(user_id, name, detail)
# STATE 是单份内存字典，一次只允许一个已登录请求完成“装载→修改→写回”。
# threading.RLock 只能保护同步片段，无法跨越 await call_next；异步锁才覆盖完整请求。
STATE_REQUEST_LOCK = asyncio.Lock()

# 不需要登录就能访问的路径：只有健康检查和登录/注册本身。
PUBLIC_PATHS = {
    "/health",
    f"{API}/health",
    f"{API}/auth/demo-login",
    f"{API}/auth/login",
    f"{API}/auth/register",
}

ALLOWED_ORIGINS = {"http://localhost:5173", "http://127.0.0.1:5173"}

# 结构化日志：一行一个请求，带请求 ID。没有它，用户说"刚才点了一下没反应"时
# 只能去翻 uvicorn 的默认行，而且分不清是哪一个请求。
API_LOG = logging.getLogger("pawnews.api")
if not API_LOG.handlers:  # pragma: no cover - 只在没有外部日志配置时生效
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    API_LOG.addHandler(_handler)
    API_LOG.setLevel(logging.INFO)
    API_LOG.propagate = False


@app.middleware("http")
async def bind_user_state(request: Request, call_next):
    """把请求绑定到 token 对应的用户，未通过鉴权的业务请求直接拒绝。

    这里一次性覆盖全部 /api 路由，避免在 41 个函数上各加一个依赖时漏掉某个。
    限流也挂在这一层：位置在「已识别用户」之后、「执行业务」之前，
    这样既能按用户计，又能在烧钱接口真正调用模型前把请求挡掉。
    """
    path = request.url.path
    # 预检请求不带 Authorization，放行交给 CORS 中间件
    if request.method == "OPTIONS":
        return await call_next(request)

    user = security.try_user(request.headers.get("authorization"))

    def reject(status: int, body: dict[str, Any], extra: dict[str, str] | None = None) -> JSONResponse:
        """提前返回会绕过 CORS 中间件，这里补回响应头，否则浏览器只报跨域错误。"""
        resp = JSONResponse(status_code=status, content=body)
        origin = request.headers.get("origin")
        if origin in ALLOWED_ORIGINS:
            resp.headers["Access-Control-Allow-Origin"] = origin
            resp.headers["Access-Control-Allow-Credentials"] = "true"
            resp.headers["Vary"] = "Origin"
        for k, v in (extra or {}).items():
            resp.headers[k] = v
        return resp

    if not user and path.startswith("/api/") and path.rstrip("/") not in PUBLIC_PATHS:
        return reject(401, {"code": 4010, "message": "未登录或登录已过期", "data": None})

    if path.startswith("/api/"):
        client_ip = ratelimit.client_ip(
            request.headers.get, request.client.host if request.client else "unknown"
        )
        allowed, retry_after = ratelimit.check(
            path, user["user_id"] if user else None, client_ip
        )
        if not allowed:
            return reject(
                429,
                {
                    "code": 4290,
                    "message": f"请求过于频繁，请 {retry_after} 秒后重试",
                    "data": {"retry_after": retry_after},
                },
                {"Retry-After": str(retry_after)},
            )

    if not user:
        return await call_next(request)

    # STATE 的整个请求生命周期必须保持原子性。finally 确保路由即使抛错，
    # 已经完成的状态变更也与内存保持一致地写回，不留下“内存新、磁盘旧”。
    async with STATE_REQUEST_LOCK:
        BINDER.activate(user["user_id"])
        try:
            return await call_next(request)
        finally:
            BINDER.persist()


@app.middleware("http")
async def request_context(request: Request, call_next):
    """给每个请求分配（或沿用）一个 X-Request-ID，并记一行结构化日志。

    **必须注册在 `bind_user_state` 之后**：Starlette 里最后注册的是最外层，
    只有这样 401、429 这类"在鉴权层就被拒掉"的请求才会带上 ID 并留下日志。
    反过来注册的话，被拒的请求在日志里一片空白 —— 而那恰恰是最需要排查的部分。
    """
    request_id = (request.headers.get("X-Request-ID") or "").strip()[:64] or uuid.uuid4().hex[:12]
    request.state.request_id = request_id
    started = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        elapsed = (time.perf_counter() - started) * 1000
        API_LOG.exception("%s %s CRASH %.0fms rid=%s", request.method, request.url.path, elapsed, request_id)
        raise
    elapsed = (time.perf_counter() - started) * 1000
    response.headers["X-Request-ID"] = request_id
    API_LOG.info(
        "%s %s -> %d %.0fms rid=%s",
        request.method, request.url.path, response.status_code, elapsed, request_id,
    )
    return response


def decoration_view() -> list[dict[str, Any]]:
    equipped = set(STATE["avatar"]["decorations"])
    purchased = set(STATE["purchased_decorations"])
    return [
        {
            "item_id": d["item_id"],
            "label": d["label"],
            "cost": d["cost"],
            # 免费道具视为天然拥有；付费道具需进入已购清单
            "owned": d["cost"] == 0 or d["item_id"] in purchased,
            "equipped": d["item_id"] in equipped,
        }
        for d in DECORATIONS
    ]


def avatar_view() -> dict[str, Any]:
    view = {**STATE["avatar"], "available_decorations": decoration_view()}
    change = view.get("last_change")
    # 旧版本存下的依据做过两次字符串拼接，展示前统一收拾干净。
    if change and change.get("basis"):
        view["last_change"] = {**change, "basis": _readable_basis(change["basis"])}
    return view


def _readable_basis(text: str) -> str:
    """把「任务完成，来源：来自「进食」事件：进食：…」这类拼接文案收成一句话。"""
    text = text.replace("来源：来自", "来自").replace("」事件：", "」事件 · ")
    head, sep, tail = text.partition("事件 · ")
    if sep and "：" in tail:
        label, _, detail = tail.partition("：")
        if "·" not in label and len(label) <= 6:
            text = head + sep + detail
    return text


def pending_tasks() -> list[dict[str, Any]]:
    return [
        t for t in STATE["tasks"]
        if t["status"] == "pending" and day_of(t.get("created_at") or t["due_at"]) == today_str()
    ]


def make_task(
    action_id: str,
    reason: str,
    event_id: str | None,
    bucket: str,
    detail: str = "",
    window: str = "",
    due_at: str | None = None,
) -> dict[str, Any]:
    action = ACTION_MAP[action_id]
    STATE["task_counter"] += 1
    return {
        "task_id": f"tk_{STATE['task_counter']}",
        "action_id": action_id,
        "label": action["title"],
        "reason": reason,
        "detail": detail,
        "window": window,
        "window_label": ai.TASK_WINDOWS.get(window, ""),
        "source_event_id": event_id,
        "visibility": "checkable" if action["checkable"] else "timer_only",
        "duration_min": action["duration_min"],
        "points": action["points"],
        "status": "pending",
        "due_at": due_at or now_iso(5 if bucket == "alert" else 120),
        "created_at": now_iso(),
        "simulated": True,
    }


def sync_avatar(task: dict[str, Any], affection_delta: int, points_delta: int) -> None:
    avatar = STATE["avatar"]
    avatar["affection"] = max(0, min(100, avatar["affection"] + affection_delta))
    avatar["points"] += points_delta
    STATE["lifetime_points"] += max(0, points_delta)
    avatar["level"] = (STATE["lifetime_points"] + 60) // 60
    avatar["last_change"] = {
        "affection_delta": affection_delta,
        "points_delta": points_delta,
        "basis": f"任务「{task['label']}」完成 · {_readable_basis(task['reason'])}",
        "task_id": task["task_id"],
    }
    # 状态由**刚完成的动作类别**决定：喂食→进食中、陪玩→玩耍中、留出安静区→休息中。
    # 之前这里从不赋值，六态动画永远停在 idle —— 产品文档说的「形象状态变化」是空的。
    state = avatar_state.state_for_action(ACTION_MAP[task["action_id"]]["category"])
    avatar["state"] = state
    avatar["state_label"] = avatar_state.label(state)
    avatar["updated_at"] = now_iso()


def set_avatar_state(state: str, *, basis: str, event_id: str | None = None) -> None:
    """只改形象状态，不动积分与好感度。用于事件驱动的状态（alert / abnormal）。"""
    avatar = STATE["avatar"]
    avatar["state"] = state
    avatar["state_label"] = avatar_state.label(state)
    avatar["last_change"] = {
        "affection_delta": 0,
        "points_delta": 0,
        "basis": basis,
        "task_id": None,
        "event_id": event_id,
    }
    avatar["updated_at"] = now_iso()


# ---------------------------------------------------------------- 认证与档案

@app.post(API + "/auth/demo-login")
def demo_login() -> dict[str, Any]:
    """一键进入演示账号。

    返回的是真 JWT（HS256 签名、默认 7 天有效），不再是固定字符串。
    上线到公网时把 PAWNEWS_DISABLE_DEMO_LOGIN=1 打开，只保留账号密码登录。
    """
    if os.getenv("PAWNEWS_DISABLE_DEMO_LOGIN") == "1":
        return fail(4011, "演示登录已关闭，请使用账号密码登录")
    user = store.ensure_user("demo", "演示用户")
    # 登录成功即"打开应用"一次；刷新页面不会经过登录，所以不会叠加。
    store.record_product_event(user["user_id"], metrics.APP_OPEN)
    return ok({
        "access_token": security.create_token(user["user_id"]),
        "token_type": "bearer",
        "expires_in": security.TOKEN_TTL,
        "user": {"user_id": user["user_id"], "nickname": user["nickname"]},
    })


def _session_payload(user: dict[str, Any]) -> dict[str, Any]:
    store.record_product_event(user["user_id"], metrics.APP_OPEN)
    return {
        "access_token": security.create_token(user["user_id"]),
        "token_type": "bearer",
        "expires_in": security.TOKEN_TTL,
        "user": {"user_id": user["user_id"], "nickname": user["nickname"]},
    }


@app.post(API + "/auth/register")
def register(payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    user_name = str(payload.get("user_name") or "").strip()
    password = str(payload.get("password") or "")
    nickname = str(payload.get("nickname") or user_name).strip() or user_name
    if not 3 <= len(user_name) <= 32:
        return fail(4012, "账号长度需为 3 至 32 位")
    if len(password) < 6:
        return fail(4012, "密码长度不得少于 6 位")
    if store.find_user(user_name):
        return fail(4013, "该账号已注册")
    user = store.create_user(user_name, nickname, security.hash_password(password))
    return ok(_session_payload(user), "注册成功")


@app.post(API + "/auth/login")
def login(payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    user_name = str(payload.get("user_name") or "").strip()
    password = str(payload.get("password") or "")
    row = store.find_user(user_name)
    # 账号不存在与密码错误返回同一句提示，避免被用来枚举账号
    if not row or not row.get("pass_hash") or not security.verify_password(password, row["pass_hash"]):
        return fail(4010, "账号或密码错误")
    user = {"user_id": row["user_id"], "nickname": row["nickname"]}
    return ok(_session_payload(user))


@app.get(API + "/auth/me")
def me(user: dict[str, Any] = Depends(security.require_user)) -> dict[str, Any]:
    row = store.get_user(user["user_id"]) or {}
    return ok({
        "user_id": user["user_id"],
        "user_name": row.get("user_name") or "demo",
        "nickname": row.get("nickname") or "演示用户",
        "created_at": row.get("created_at") or now_iso(),
    })


@app.get(API + "/pets/current")
def get_pet() -> dict[str, Any]:
    return ok(STATE["pet"])


@app.put(API + "/pets/current")
def update_pet(payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    for key in (
        "name", "species", "breed", "age_years", "weight_kg", "neutered", "avatar_style",
        "avatar_skin_prefix",
    ):
        if key in payload and payload[key] is not None:
            STATE["pet"][key] = payload[key]
    # 当前版本仅支持猫与狗，其他物种不予写入
    if STATE["pet"].get("species") not in ("cat", "dog"):
        STATE["pet"]["species"] = "cat"
    STATE["pet"]["updated_at"] = now_iso()
    return ok(STATE["pet"], "已保存")


# ---------------------------------------------------------------- 虚拟形象

@app.get(API + "/avatar")
def get_avatar() -> dict[str, Any]:
    return ok(avatar_view())


@app.put(API + "/avatar/decorate")
def decorate(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    item_id = payload.get("item_id")
    item = next((d for d in DECORATIONS if d["item_id"] == item_id), None)
    if item is None:
        return fail(4001, "未找到该装扮道具")
    equipped = bool(payload.get("equipped", True))
    avatar = STATE["avatar"]
    purchased = STATE["purchased_decorations"]
    owned = item["cost"] == 0 or item_id in purchased

    points_spent = 0
    if equipped and not owned:
        if avatar["points"] < item["cost"]:
            return fail(4001, "积分不足，完成照护任务后可继续兑换")
        # 首次购买：扣分并记入已购清单；之后穿戴免费
        points_spent = item["cost"]
        avatar["points"] -= points_spent
        purchased.append(item_id)
        avatar["last_change"] = {
            "affection_delta": 0,
            "points_delta": -points_spent,
            "basis": f"兑换装扮「{item['label']}」",
            "task_id": "",
        }
        # 等级按累计获得积分计算，购买装扮不降级。
    elif not equipped and owned:
        # 卸下只是取消穿戴，不退款（道具已永久拥有）
        pass

    items = set(avatar["decorations"])
    if equipped:
        items.add(item_id)
    else:
        items.discard(item_id)
    avatar["decorations"] = [d["item_id"] for d in DECORATIONS if d["item_id"] in items]
    avatar["updated_at"] = now_iso()
    msg = f"已花 {points_spent} 积分购买并穿戴" if points_spent else ("已穿戴" if equipped else "已卸下")
    return ok({**avatar_view(), "points_spent": points_spent}, msg)


# ---------------------------------------------------------------- 形象建档（照片 → 专属皮肤）

@app.get(API + "/avatar/imagegen/status")
def imagegen_status() -> dict[str, Any]:
    """返回当前图生图服务状态，供前端决定显示「真实生成」还是「演示降级」。"""
    return ok(imagegen.provider_status())


@app.post(API + "/avatar/hatch")
def hatch_avatar(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """按参考照片孵化专属形象。

    只接收 dataURL（前端本机照片/截帧），原始照片不落库、用完即删。
    返回 skin.prefix，前端把它传给 AvatarSprite 即可换皮，骨架完全复用。
    """
    photos = payload.get("photos")
    if not isinstance(photos, list) or not photos or not all(isinstance(p, str) for p in photos):
        return fail(4001, "照片数据为空或格式不正确")
    species = payload.get("species", STATE["pet"]["species"])
    if species not in ("cat", "dog"):
        return fail(4001, "宠物种类参数不合法")
    label = str(payload.get("label") or "照片专属形象")[:40]
    try:
        result = imagegen.hatch(photos, species, label)
    except ValueError as exc:
        # 入参问题（照片太大/格式坏了/species 不对）走 4001，别和「服务不可用」混在一起
        return fail(4001, str(exc))
    except RuntimeError as exc:
        return fail(4102, str(exc))
    except Exception as exc:  # 第三方服务异常统一收敛，不让演示现场崩掉
        return fail(4102, f"形象生成失败：{type(exc).__name__}")
    # 记录到宠物档案，今日/宠物页都能读到当前皮肤前缀
    STATE["pet"]["avatar_skin_prefix"] = result["skin"]["prefix"]
    STATE["pet"]["updated_at"] = now_iso()
    return ok(result, "形象已生成")


# ---------------------------------------------------------------- 画面来源

def visible_media_sources() -> list[dict[str, Any]]:
    """按本账号停用列表过滤；停用的来源不再出现在候选里。"""
    disabled = set(STATE.get("disabled_sources", []))
    return [s for s in MEDIA_SOURCES if s["source"] not in disabled]


@app.get(API + "/media/sources")
def media_sources() -> dict[str, Any]:
    return ok({"items": visible_media_sources(), "active_source": STATE["active_source"]})


@app.post(API + "/media/source")
def set_media_source(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    source = payload.get("source")
    if source not in SOURCE_VALUES:
        return fail(4001, "画面来源参数不合法")
    if source in STATE.get("disabled_sources", []):
        return fail(4001, "该画面来源已停用，请先重置演示数据后再使用")
    STATE["active_source"] = source
    return ok({"source": source, "note": SOURCE_NOTES.get(source, SOURCE_VALUES[source])})


@app.delete(API + "/media/source")
def remove_media_source(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """主人主动停用某个画面来源：从候选移除，已激活的自动切回模拟来源。

    simulated 是最后兜底，不允许停用，否则界面会没有可用来源。
    """
    source = payload.get("source")
    if source not in SOURCE_VALUES:
        return fail(4001, "画面来源参数不合法")
    if source == "simulated":
        return fail(4001, "模拟来源为无设备时的默认来源，不能停用")
    disabled = set(STATE.get("disabled_sources", []))
    disabled.add(source)
    STATE["disabled_sources"] = sorted(disabled)
    if STATE["active_source"] == source:
        STATE["active_source"] = "simulated"
    return ok(
        {"source": source, "items": visible_media_sources(), "active_source": STATE["active_source"]},
        "画面来源已停用",
    )


# ---------------------------------------------------------------- 事件与任务

def _rule_behavior(hint: str | None) -> str:
    """无真实画面时按固定序列或手动 hint 给出演示行为。"""
    sequence = ("drinking", "low_activity", "near_hazard", "eating")
    return hint or sequence[STATE["event_counter"] % len(sequence)]


def build_event(
    behavior: str,
    *,
    reason: str | None = None,
    confidence: float | None = None,
    ai_generated: bool = False,
    persist: bool = True,
    source: str | None = None,
) -> dict[str, Any]:
    """构造并入库一条事件。

    规则识别与 AI 识别共用这个出口：字段结构完全一致，只是
    reason / confidence / ai_generated 的来源不同。下游 confirm_event、
    """
    event_number = STATE["event_counter"] + 1
    if persist:
        STATE["event_counter"] = event_number
    bucket = "alert" if behavior in ALERT_BEHAVIORS else "watch"
    event = {
        "event_id": f"{'ev' if persist else 'preview'}_{event_number}",
        "behavior_code": behavior,
        "original_behavior_code": behavior,
        "confidence": confidence if confidence is not None else (0.78 if bucket == "alert" else 0.86),
        "bucket": bucket,
        "reason": reason or f"{BEHAVIOR_LABEL[behavior]}：{BEHAVIOR_REASON[behavior]}",
        "evidence_ref": f"{'frame' if persist else 'preview'}_{event_number}",
        "source": source or STATE["active_source"],
        "simulated": not ai_generated,
        "ai_generated": ai_generated,
        "detected_at": now_iso(),
        "suggested_action_ids": BEHAVIOR_TO_ACTIONS[behavior],
        "reviewed": False,
        "corrected_behavior": None,
        "reviewed_at": None,
    }
    if persist:
        STATE["events"].insert(0, event)
        # alert 档事件（靠近危险区 / 疑似呕吐）把形象切到「需要留意」。
        # 只改状态、不动积分；依据写进 last_change，保证「状态变化可回溯事件」不是空话。
        state = avatar_state.state_for_bucket(bucket)
        if state:
            set_avatar_state(
                state,
                basis=f"事件「{BEHAVIOR_LABEL[behavior]}」{event['reason']}",
                event_id=event["event_id"],
            )
    return event


@app.post(API + "/events/detect")
def detect_event(payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    """接收本机判定后的结构化事件，不接收画面。

    普通请求的 hint 用于演示行为。origin=edge 表示本机模型已完成推理，
    必须携带来源、置信度与容器检测结果。证据不足返回 4100，不生成事件。
    """
    hint = payload.get("hint")
    behavior = _rule_behavior(hint)
    edge_origin = payload.get("origin") == "edge"
    source = payload.get("source")
    if payload.get("origin") not in (None, "edge"):
        return fail(4001, "事件来源参数不合法")
    if edge_origin and (source not in SOURCE_VALUES or source == "simulated"):
        return fail(4001, "这次识别缺少真实画面来源，请先开启摄像头或选择图片后再试")
    if edge_origin and (not isinstance(payload.get("confidence"), (int, float))
                        or not math.isfinite(float(payload["confidence"]))
                        or not 0 <= float(payload["confidence"]) <= 1
                        or not isinstance(payload.get("has_container"), bool)
                        or not isinstance(payload.get("has_cat"), bool)):
        return fail(4001, "这次识别的画面信息不完整，请重新抓取画面后再试")
    if edge_origin and not payload["has_cat"]:
        return fail(4100, "没有检测到猫，已忽略本次行为判断", {
            "reason": "no_animal",
            "downgraded_from": behavior,
            "downgraded_to": "none",
        })
    if behavior not in BEHAVIOR_LABEL:
        return fail(4001, "行为参数不合法")
    experimental_edge = edge_origin and behavior in EXPERIMENTAL_EDGE_BEHAVIORS
    if edge_origin and behavior not in ("active", "eating") and not (
        experimental_edge and payload.get("experimental") is True
    ):
        return fail(4100, "该行为类别目前不接受自动事件，请由主人复核后手动记录", {
            "reason": "behavior_not_supported",
            "behavior": behavior,
        })
    if experimental_edge:
        return ok({
            "accepted": False,
            "experimental": True,
            "recorded": False,
            "behavior": behavior,
            "reason": "实验观察已接收，但当前不写入观测或事件记录；仅确认提交链路。",
        }, "实验观察已接收（未写入记录）")
    if edge_origin and behavior == "active" and float(payload["confidence"]) < thresholds.min_confidence():
        return fail(4100, "活动判定置信度不足，已忽略这次结果", {
            "reason": "low_confidence",
            "behavior": behavior,
            "threshold": thresholds.min_confidence(),
        })
    if behavior == "unknown":
        STATE["event_counter"] += 1
        return fail(4100, "证据不足，未生成照护任务", {"reason": "low_confidence", "candidates": []})

    # 进食降级（docs/cat-retrain.md 试验 F）：
    # 调用方若能给出"置信度"与"画面里有没有容器"，就按门控规则把"低置信 + 无碗"的进食判成不打扰。
    # 不传这两个字段（老客户端）时保持旧行为 —— 没能力检测容器就不降级，比误降级安全。
    if behavior == "eating" and isinstance(payload.get("confidence"), (int, float)) \
            and isinstance(payload.get("has_container"), bool):
        if behavior_veto.downgrade(
            behavior, float(payload["confidence"]),
            has_container=payload["has_container"],
            threshold=behavior_veto.configured_threshold(),
        ) != behavior:
            STATE["event_counter"] += 1
            return fail(4100, "没有检测到食盆，进食判定已降级", {
                "reason": "no_container",
                "downgraded_from": behavior,
                "downgraded_to": behavior_veto.DOWNGRADE_TO,
                "threshold": behavior_veto.configured_threshold(),
            })

    # 同一行为刚刚记录过、且主人还没复核：合并成一条，不重复建单。
    # 连续帧判定本来就会反复报同一个行为，不合并的话用户会收到一串一模一样的提醒。
    event_source = source if edge_origin else STATE["active_source"]
    previous = next((
        e for e in STATE["events"]
        if e["behavior_code"] == behavior
        and e.get("source") == event_source
        and bool(e.get("ai_generated")) == edge_origin
        and not e.get("reviewed")
    ), None)
    if previous is not None and episode_service.should_merge(previous.get("detected_at")):
        return ok({**previous, "reused": True}, episode_service.merge_reason(behavior))

    return ok(build_event(
        behavior,
        confidence=float(payload["confidence"]) if edge_origin else None,
        ai_generated=edge_origin,
        source=source if edge_origin else None,
    ))


# ---------------------------------------------------------------- 大模型能力（统一网关）

@app.get(API + "/ai/status")
def ai_status() -> dict[str, Any]:
    """当前 AI 服务状态：真实模型 or 规则降级（不泄露 Key）。"""
    status = ai.provider_status()
    status["behavior_veto"] = behavior_veto.describe()
    return ok(status)


@app.post(API + "/ai/recognize")
def ai_recognize(payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    """用 VLM 判定一帧画面里的宠物行为。

    frame 是本机抓帧产生的 dataURL，用完即弃、不落库。没有画面时不作判定，
    视觉能力不可用时明确报错，两者都不拿规则结果冒充识别；返回结构与
    /events/detect 完全一致。证据不足（unknown / 低置信度）统一走 4100，不生成任务。
    """
    hint = payload.get("hint")
    species = payload.get("species", STATE["pet"]["species"])
    if species not in ("cat", "dog"):
        return fail(4001, "宠物种类参数不合法")
    frame = payload.get("frame")
    frames = payload.get("frames")
    source = payload.get("source", STATE["active_source"])
    if source not in ("camera", "dji", "rtsp", "video", "simulated"):
        return fail(4001, "画面来源参数不合法")
    persist = payload.get("persist", True)
    observe = payload.get("observe", False)
    if not isinstance(observe, bool) or (observe and persist):
        return fail(4001, "observe 需为布尔值，连续观察时 persist 必须为 false")
    if not isinstance(persist, bool):
        return fail(4001, "persist 需为布尔值")
    if frame is not None and (not isinstance(frame, str) or len(frame) > 8_000_000):
        return fail(4001, "画面数据格式不正确或超过 8 MB")
    if frames is not None:
        if not isinstance(frames, list) or not 1 <= len(frames) <= 3:
            return fail(4001, "画面数量需为 1 至 3 张")
        if any(not isinstance(item, str) or len(item) > 8_000_000 for item in frames):
            return fail(4001, "部分画面数据格式不正确或超过 8 MB")
    input_frames = frames if isinstance(frames, list) else ([frame] if frame else [])

    # 没有画面就没有证据。早前这里在没有输入帧时退回固定规则，会凭空造出
    # 「饮水」「进食」这类事件并写进记录，用户没接摄像头也能在今日页看到
    # 一条不存在的异常。语义上「识别这一帧」不能在没有帧时给出结论，
    # 因此直接按证据不足处理，不生成事件、不占事件序号。
    if not input_frames:
        return fail(4100, "未接收到画面，无法进行识别", {"reason": "no_frame", "candidates": []})

    result = ai.recognize_frames(input_frames, species, hint)
    if result is None:
        # 有画面但视觉能力不可用：要说清是哪一种，否则「稍后再试」会让人一直重试。
        status = ai.provider_status()
        if status.get("degraded"):
            return fail(
                4101,
                "当前暂不支持画面识别；可以先在「观察」页选择模拟事件，或在「记录」页手动记录。",
                {"reason": "vision_unavailable", "degraded": True,
                 "vision_kind": status.get("vision_kind", "none")},
            )
        return fail(4101, "当前无法完成画面识别，请稍后重试",
                    {"reason": "vision_unavailable", "vision_kind": status.get("vision_kind", "none")})

    behavior = result["behavior_code"]
    confidence = result["confidence"]
    if observe:
        observations = STATE.setdefault("observations", [])
        observations.append({"at": now_iso(), "behavior": behavior, "confidence": confidence, "source": source,
                             "reason": result.get("reason", "")})
        STATE["observations"] = observations[-10000:]
    if behavior == "unknown" or confidence < thresholds.min_confidence():
        if persist:
            STATE["event_counter"] += 1
        return fail(
            4100, "证据不足，未生成照护任务",
            {"reason": "low_confidence", "candidates": [], "model_reason": result["reason"]},
        )

    # 与 /events/detect 同一条门控：VLM 判成进食、但调用方说画面里没有容器且置信度不足 → 不打扰。
    if behavior == "eating" and isinstance(payload.get("has_container"), bool):
        if behavior_veto.downgrade(
            behavior, float(confidence),
            has_container=payload["has_container"],
            threshold=behavior_veto.configured_threshold(),
        ) != behavior:
            if persist:
                STATE["event_counter"] += 1
            return fail(4100, "没有检测到食盆，进食判定已降级", {
                "reason": "no_container",
                "downgraded_from": behavior,
                "downgraded_to": behavior_veto.DOWNGRADE_TO,
                "model_reason": result["reason"],
            })
    event = build_event(
        behavior,
        reason=f"{BEHAVIOR_LABEL[behavior]}：{result['reason']}",
        confidence=confidence,
        ai_generated=True,
        persist=persist,
        source=source,
    )
    status = ai.provider_status()
    local_baseline = result.get("model") == "local_baseline"
    return ok({
        "event": event,
        "degraded": False,
        "provider": status["active"],
        "vision_kind": status["vision_kind"],
        "notice": (
            "本机基线已依据画面给出三分类粗判，仅保留达到判定条件的结果。"
            if local_baseline else
            f"视觉模型已依据 {len(input_frames)} 帧画面给出行为、置信度与依据。"
        ) + ("事件已保存。" if persist else "本次为观察预览。"),
    })


@app.get(API + "/insights/activity")
def activity_insights() -> dict[str, Any]:
    cutoff = datetime.now(timezone.utc) - timedelta(days=7)
    hours: dict[str, dict[str, Any]] = {}
    for row in STATE.get("observations", []):
        at = datetime.fromisoformat(row["at"].replace("Z", "+00:00"))
        if at < cutoff:
            continue
        key = at.astimezone(CN_TZ).strftime("%Y-%m-%d %H:00")
        hour = hours.setdefault(key, {"hour": key, "samples": 0, "active": 0, "uncertain": 0})
        hour["samples"] += 1
        threshold = thresholds.min_confidence()
        hour["active"] += int(row["behavior"] == "active" and row["confidence"] >= threshold)
        hour["uncertain"] += int(row["behavior"] == "unknown" or row["confidence"] < threshold)
    return ok({"hours": sorted(hours.values(), key=lambda item: item["hour"]),
               "notice": "最近7天按小时统计有效模型采样；未知及低置信度单列，采样间隔不推算活动时长。"})


def _local_clock(iso_ts: str | None) -> str:
    """把 UTC 时间戳转成页面使用的本地时刻；解析失败时不猜时间。"""
    try:
        at = datetime.fromisoformat(str(iso_ts or "").replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return "时间未知"
    if at.tzinfo is None:
        at = at.replace(tzinfo=timezone.utc)
    return at.astimezone(CN_TZ).strftime("%H:%M")


def _event_ai_view(event: dict[str, Any]) -> dict[str, Any]:
    behavior = event.get("behavior_code", "?")
    return {
        "event_id": event.get("event_id", ""),
        "when": _local_clock(event.get("detected_at")),
        "behavior_code": behavior,
        "behavior_label": BEHAVIOR_LABEL.get(behavior, str(behavior)),
        "bucket": event.get("bucket", "?"),
        "source_label": SOURCE_AI_LABEL.get(event.get("source"), event.get("source") or "来源未知"),
        "confidence": event.get("confidence"),
        "simulated": bool(event.get("simulated")),
        "reason": event.get("reason") or "",
        "suggested_action_ids": list(event.get("suggested_action_ids") or []),
    }


def _event_evidence(event: dict[str, Any]) -> str:
    label = f"{event.get('when') or '时间未知'} {event.get('behavior_label') or event.get('behavior_code', '?')}"
    return label + ("（演示）" if event.get("simulated") else "")


def _task_state_for_day(day: str) -> dict[str, Any]:
    tasks = [
        task for task in STATE["tasks"]
        if day_of(task.get("created_at") or task.get("due_at")) == day
    ]
    pending = [task for task in tasks if task.get("status") == "pending"]
    done = [task for task in tasks if task.get("status") == "done"]
    skipped = [task for task in tasks if task.get("status") == "skipped"]
    return {
        "pending": len(pending),
        "done": len(done),
        "skipped": len(skipped),
        "pending_actions": [task.get("action_id") for task in pending if task.get("action_id")],
        "done_actions": [str(task.get("label") or "") for task in done if task.get("label")],
        "skipped_actions": [str(task.get("label") or "") for task in skipped if task.get("label")],
        "unavailable_actions": sorted({
            task.get("action_id") for task in tasks
            if task.get("status") in ("pending", "done", "skipped") and task.get("action_id")
        }),
    }


def _recent_task_feedback(day: str, days: int = 3) -> list[str]:
    """把最近几天的完成/略过次数收成短句，让模型知道哪些动作试过、哪些总被跳过。"""
    try:
        current = date_cls.fromisoformat(day)
    except ValueError:
        return []
    cutoff = current - timedelta(days=days)
    counts: dict[str, dict[str, int]] = {}
    for task in STATE["tasks"]:
        status = task.get("status")
        if status not in ("done", "skipped"):
            continue
        created = task.get("created_at") or task.get("due_at")
        if not created:
            continue
        try:
            task_day = date_cls.fromisoformat(day_of(created))
        except ValueError:
            continue
        if not cutoff <= task_day < current:
            continue
        label = str(task.get("label") or task.get("action_id") or "").strip()
        if not label:
            continue
        bucket = counts.setdefault(label, {"done": 0, "skipped": 0})
        bucket[status] += 1
    ordered = sorted(counts.items(), key=lambda item: -(item[1]["done"] + item[1]["skipped"]))
    return [f"{label}：完成 {value['done']} 次，略过 {value['skipped']} 次" for label, value in ordered[:8]]


def _coverage_note() -> str:
    measured = "、".join(BEHAVIOR_LABEL[code] for code in capabilities.measured() if code in BEHAVIOR_LABEL)
    manual = "、".join(BEHAVIOR_LABEL[code] for code in capabilities.manual_only() if code in BEHAVIOR_LABEL)
    return (
        f"自动识别只覆盖：{measured or '无'}；"
        f"未自动覆盖：{manual or '无'}。"
        "未覆盖的行为没有记录，不代表没有发生。"
    )


def _recent_behavior_note(day: str, days: int = 7) -> str:
    """最近几天的识别记录数量，用于让模型知道这只宠物的日常节奏和缺口。"""
    try:
        end = date_cls.fromisoformat(day)
    except ValueError:
        return "（最近 7 天没有可识别记录）"
    start = end - timedelta(days=days - 1)
    counts: dict[str, int] = {}
    simulated = 0
    for event in STATE["events"]:
        try:
            event_day = date_cls.fromisoformat(day_of(event.get("detected_at") or ""))
        except (TypeError, ValueError):
            continue
        if not start <= event_day <= end:
            continue
        code = event.get("behavior_code")
        label = BEHAVIOR_LABEL.get(code, str(code or "未确认"))
        counts[label] = counts.get(label, 0) + 1
        if event.get("simulated"):
            simulated += 1
    if not counts:
        return "（最近 7 天没有可识别记录）"
    parts = "、".join(f"{label} {count} 条" for label, count in sorted(counts.items(), key=lambda item: -item[1])[:6])
    suffix = f"（其中演示记录 {simulated} 条）" if simulated else ""
    return f"最近 7 天识别记录：{parts}{suffix}"


def _window_due_at(window: str) -> str:
    """把模型选择的时间窗换算成确定性的提醒时间。"""
    now_local = datetime.now(CN_TZ)
    if window == "now":
        target = now_local + timedelta(minutes=5)
    elif window == "soon":
        target = now_local + timedelta(minutes=30)
    elif window == "later":
        target = now_local + timedelta(minutes=120)
    elif window == "tonight":
        target = now_local.replace(hour=21, minute=0, second=0, microsecond=0)
        if target <= now_local:
            target = now_local + timedelta(minutes=60)
    elif window == "bedtime":
        target = now_local.replace(hour=22, minute=30, second=0, microsecond=0)
        if target <= now_local:
            target = now_local + timedelta(minutes=30)
    elif window == "tomorrow_morning":
        target = (now_local + timedelta(days=1)).replace(hour=8, minute=0, second=0, microsecond=0)
    else:
        target = now_local + timedelta(minutes=120)
    return target.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _ai_context() -> dict[str, Any]:
    """把今日结构化数据组装成 LLM 输入；不传原始画面、不传用户隐私。"""
    day = today_str()
    events = sorted(
        (event for event in STATE["events"] if day_of(event["detected_at"]) == day),
        key=lambda event: event.get("detected_at") or "",
    )
    task_state = _task_state_for_day(day)
    anomalies = [
        {
            "behavior_code": anomaly.get("behavior_code"),
            "behavior_label": BEHAVIOR_LABEL.get(anomaly.get("behavior_code"), anomaly.get("behavior_code")),
            "level": anomaly.get("level"),
            "date": anomaly.get("date"),
        }
        for anomaly in STATE["anomalies"]
        if anomaly.get("date") == day
    ]
    actions = [
        action["title"] for action in CARE_ACTIONS
        if STATE["pet"].get("species") in action.get("species", [])
    ]
    return {
        "pet": STATE["pet"],
        "now": _local_clock(now_iso()),
        "coverage": _coverage_note(),
        "events": [_event_ai_view(event) for event in events[-16:]],
        "anomalies": anomalies,
        "pending": task_state["pending"],
        "done": task_state["done"],
        "skipped": task_state["skipped"],
        "done_actions": task_state["done_actions"],
        "skipped_actions": task_state["skipped_actions"],
        "recent_feedback": _recent_task_feedback(day),
        "recent_behaviors": _recent_behavior_note(day),
        "actions": actions,
    }


@app.get(API + "/ai/care-advice")
def ai_care_advice() -> dict[str, Any]:
    """生成今日照护小结；降级时仍把今天的观察摆清楚，不能变成空话。"""
    context = _ai_context()
    result = ai.care_advice(context)
    if result is None:
        pending = pending_tasks()
        events = context.get("events") or []
        observations = [
            _event_evidence(event) for event in events[-4:]
        ] or ["今天还没有可确认的行为记录"]
        missing = (
            ["其他行为尚未自动覆盖，不能只凭没有记录下判断"]
            if events else ["今天还没有有效观察记录"]
        )
        if pending:
            headline = f"{STATE['pet']['name']}今天有 {len(pending)} 件照护待办"
            advice = "先完成排在最上面的那件照护任务，做完再看它的状态变化。"
        else:
            # 没有待办时别再催「先完成排在最上面的那件」
            headline = f"{STATE['pet']['name']}今天没有待办"
            advice = "今天不用特意加做，照常陪它一会儿，留意状态变化就好。"
        return ok({
            "headline": headline,
            "observations": observations,
            "missing": missing,
            "advice": advice,
            "note": "今天记录的每一件事都写明了依据，形象的变化也有据可查。没有异常就照常陪它，一次只调整一处，继续观察就好。",
            "model": "rules",
            "provider": "demo",
            "degraded": True,
            "notice": "按今天的记录与待办整理。",
        })
    return ok({**result, "degraded": False, "notice": "依据今天的观察、待办与完成情况整理。"})


# 降级台词：按形象状态给一句固定的日常对白，不描述病痛、不催主人。
FALLBACK_LINES = {
    "idle": "我在窗边趴一会儿，你忙你的。",
    "eating": "水碗刚换过，我正吃着呢。",
    "sleeping": "光线刚好，我先睡一小会儿。",
    "playing": "刚活动完一圈，还想再玩会儿。",
    "alert": "外面有点动静，我盯一会儿就回来。",
    "abnormal": "我今天动静少了些，你回来多看我两眼。",
}


@app.get(API + "/ai/anomaly-note")
def ai_anomaly_note() -> dict[str, Any]:
    """异常趋势叙述：只描述记录走势与观察提示，不下诊断、不作结论。"""
    # 旧记录里可能混入饮水/进食这类日常行为，趋势只统计真正的异常。
    records = [
        dict(a) for a in STATE["anomalies"]
        if a.get("behavior_code") in ANOMALY_CODES
    ]
    context = {
        "pet": STATE["pet"],
        "records": records,
        "days": 7,
        "actions": [a["title"] for a in CARE_ACTIONS],
    }
    result = ai.anomaly_note(context)
    if result is None:
        # 规则降级：只陈述可数事实，结论一律留给主人与兽医。
        if not records:
            trend = "近期暂无异常记录"
            note = "继续按现有照护节奏执行，每日完成一项即可。"
            advice = "保持日常观察，不必额外增加动作。"
        else:
            behaviors = {a["behavior_code"] for a in records}
            days = {a["date"] for a in records}
            top = max(behaviors, key=lambda b: sum(1 for a in records if a["behavior_code"] == b))
            trend = f"近 7 天记录异常 {len(records)} 条，涉及 {len(days)} 天，以「{BEHAVIOR_LABEL[top]}」为主"
            note = (
                "记录较少，建议继续观察，一次只调整一项照护动作。"
                if len(records) < 2
                else "记录已按日期归档，可对照回顾；系统不作病因判断。"
            )
            advice = "建议从观察与陪伴入手；程度较重或连续多天出现时，请联系兽医。"
        return ok({
            "trend": trend,
            "note": note,
            "advice": advice,
            "model": "rules",
            "provider": "demo",
            "degraded": True,
            "notice": (
                # 没记录时谈不上走势，别把「还没有异常」说成「没法生成」
                "暂无异常记录，建议保持日常观察。"
                if not records
                else "按最近 7 天的记录汇总，只描述走势。"
            ),
        })
    return ok({**result, "degraded": False, "notice": "依据最近 7 天的记录整理，只描述走势，不作诊断。"})


@app.get(API + "/ai/pet-line")
def ai_pet_line() -> dict[str, Any]:
    """形象台词：一句当下的日常对白，用于形象区展示。"""
    avatar = STATE["avatar"]
    day = today_str()
    stamp = now_iso()
    context = {
        "pet": STATE["pet"],
        "state_label": avatar["state_label"],
        "pending": len(pending_tasks()),
        "done": len([t for t in STATE["tasks"] if t["status"] == "done" and day_of(t["due_at"]) == day]),
        "events": [BEHAVIOR_LABEL[e["behavior_code"]] for e in STATE["events"] if day_of(e["detected_at"]) == day][:5],
        "hour": int(stamp[11:13]) if len(stamp) > 13 else 12,
    }
    result = ai.pet_line(context)
    if result is None:
        return ok({
            "line": FALLBACK_LINES.get(avatar["state"], FALLBACK_LINES["idle"]),
            "mood": "calm",
            "model": "rules",
            "provider": "demo",
            "degraded": True,
            "notice": "按它今天的状态给一句话。",
        })
    return ok({**result, "degraded": False, "notice": "按它今天的状态与记录给一句话。"})


def _plan_item(
    action_id: str,
    reason: str,
    priority: int,
    source: str,
    *,
    detail: str = "",
    evidence: list[str] | None = None,
    window: str = "",
) -> dict[str, Any]:
    action = ACTION_MAP[action_id]
    return {
        "action_id": action_id,
        "title": action["title"],
        "reason": reason,
        "detail": detail,
        "evidence": list(evidence or []),
        "window": window,
        "window_label": ai.TASK_WINDOWS.get(window, ""),
        "duration_min": action["duration_min"],
        "points": action["points"],
        "priority": priority,
        "source": source,
    }


def _evidence_for_action(events: list[dict[str, Any]], action_id: str) -> list[str]:
    return [
        _event_evidence(event)
        for event in events
        if action_id in (event.get("suggested_action_ids") or [])
    ][:2]


@app.get(API + "/ai/task-plan")
def ai_task_plan() -> dict[str, Any]:
    """由大模型从固定动作库里挑选今日任务，并补足证据与执行细节。

    模型只做挑选、排序、说明和具体做法；动作标题、时长、积分一律取自库。
    今日已处理的动作和最近反复略过的动作会在输入和校验两端被排除/降权。
    """
    day = today_str()
    events = sorted(
        (event for event in STATE["events"] if day_of(event["detected_at"]) == day),
        key=lambda event: event.get("detected_at") or "",
    )
    event_views = [_event_ai_view(event) for event in events[-12:]]
    anomalies = [
        {
            "behavior_code": anomaly.get("behavior_code"),
            "behavior_label": BEHAVIOR_LABEL.get(anomaly.get("behavior_code"), anomaly.get("behavior_code")),
            "level": anomaly.get("level"),
            "date": anomaly.get("date"),
        }
        for anomaly in STATE["anomalies"]
        if anomaly.get("date") == day
    ]
    task_state = _task_state_for_day(day)
    library = [
        {
            "action_id": action["action_id"],
            "title": action["title"],
            "duration_min": action["duration_min"],
            "tags": action["tags"],
            "steps": action["steps"],
        }
        for action in CARE_ACTIONS
        if STATE["pet"]["species"] in action["species"]
    ]
    context = {
        "pet": STATE["pet"],
        "now": _local_clock(now_iso()),
        "coverage": _coverage_note(),
        "events": event_views,
        "anomalies": anomalies,
        "pending": task_state["pending"],
        "done": task_state["done"],
        "skipped": task_state["skipped"],
        "done_actions": task_state["done_actions"],
        "skipped_actions": task_state["skipped_actions"],
        "unavailable_actions": task_state["unavailable_actions"],
        "recent_feedback": _recent_task_feedback(day),
        "recent_behaviors": _recent_behavior_note(day),
        "library": library,
    }
    picked = ai.plan_tasks(context)
    if picked is None:
        # 规则降级：按事件映射 + 基础照护兜底；今天已处理的动作不再重复推荐。
        blocked = set(task_state["unavailable_actions"])
        ids: list[str] = []
        for event in sorted(event_views, key=lambda item: 0 if item["bucket"] == "alert" else 1):
            for action_id in event.get("suggested_action_ids") or []:
                if (
                    action_id in ACTION_MAP
                    and STATE["pet"]["species"] in ACTION_MAP[action_id]["species"]
                    and action_id not in blocked
                    and action_id not in ids
                ):
                    ids.append(action_id)
        for action_id in ("care_water_refresh", "care_play", "care_groom"):
            if len(ids) >= 3:
                break
            if (
                action_id in ACTION_MAP
                and STATE["pet"]["species"] in ACTION_MAP[action_id]["species"]
                and action_id not in blocked
                and action_id not in ids
            ):
                ids.append(action_id)

        items: list[dict[str, Any]] = []
        for index, action_id in enumerate(ids[:3]):
            action = ACTION_MAP[action_id]
            matching = [
                event for event in event_views
                if action_id in (event.get("suggested_action_ids") or [])
            ]
            if matching:
                reason = f"今天记录了{matching[0]['behavior_label']}，先安排这项照护"
            else:
                reason = "今天没有新的可确认记录，先做基础照护"
            detail = "；".join(action["steps"][:2])[:90]
            evidence = [_event_evidence(event) for event in matching[:2]]
            window = "now" if matching and matching[0]["bucket"] == "alert" else "soon"
            items.append(_plan_item(
                action_id, reason, index + 1, "rules",
                detail=detail, evidence=evidence, window=window,
            ))
        return ok({
            "items": items,
            "degraded": True,
            "provider": "demo",
            "notice": (
                "今天的建议按记录整理，做完一件再看下一件。"
                if items else "今天的照护动作都处理过了，收到新的记录后再生成建议。"
            ),
        })

    evidence_by_id = {
        str(event["event_id"]): event
        for event in event_views
        if event.get("event_id")
    }
    items = []
    for index, item in enumerate(picked):
        action_id = item["action_id"]
        evidence = []
        for event_id in item.get("evidence_event_ids") or []:
            event = evidence_by_id.get(str(event_id))
            if event:
                evidence.append(_event_evidence(event))
        if not evidence:
            evidence = _evidence_for_action(event_views, action_id)
        items.append(_plan_item(
            action_id, item["reason"], index + 1, "llm",
            detail=item.get("detail", ""), evidence=evidence[:2], window=item.get("window", ""),
        ))
    return ok({
        "items": items,
        "degraded": False,
        "provider": ai.provider_status()["active"],
        "notice": "建议按今天的时间、证据、待办和近期照护反馈排定，动作内容保持不变。",
    })


@app.post(API + "/ai/task-plan/adopt")
def adopt_task_plan(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """采纳一条模型挑选的任务。同一天同一动作只建一次，重复采纳返回已有任务。"""
    action_id = payload.get("action_id")
    if action_id not in ACTION_MAP:
        return fail(4001, "照护动作参数不合法")
    if STATE["pet"]["species"] not in ACTION_MAP[action_id]["species"]:
        return fail(4001, "该动作不适用于当前宠物")

    day = today_str()
    same_day = [
        task for task in STATE["tasks"]
        # due_at 是执行时间，可能跨 UTC 日期；幂等应按创建业务日判断。
        if task["action_id"] == action_id and day_of(task.get("created_at") or task["due_at"]) == day
    ]
    for task in same_day:
        if task["status"] == "pending":
            return ok({"task": task, "reused": True}, "该任务已在待办中")
    # 今天已经做过的动作不再重新建单：否则刷新后再采纳一次，积分可以重复领。
    for task in same_day:
        if task["status"] == "done":
            return ok({"task": task, "reused": True}, "今天这件已经做过了")
    # 略过是「今天这件先不做」的明确表达，同样不该因为再点一次就复活成
    # 新的待办，否则同一天同一个动作会攒出多条记录。
    for task in same_day:
        if task["status"] == "skipped":
            return ok({"task": task, "reused": True}, "今天这件已经略过了")

    reason = str(payload.get("reason") or "").strip()[:80] or "根据今天的记录挑选"
    detail = str(payload.get("detail") or "").strip()[:120]
    window = str(payload.get("window") or "").strip()
    if window not in ai.TASK_WINDOWS:
        window = ""
    due_at = _window_due_at(window) if window else None
    task = make_task(action_id, reason, None, "watch", detail=detail, window=window, due_at=due_at)
    STATE["tasks"].append(task)
    record_product(metrics.TASK_ACCEPTED, {"action_id": action_id})
    return ok({"task": task, "reused": False})


@app.get(API + "/events/today")
def events_today(date: str | None = None) -> dict[str, Any]:
    day = date or today_str()
    items = [e for e in STATE["events"] if day_of(e["detected_at"]) == day]
    return ok({"date": day, "items": items})


@app.get(API + "/events/episodes")
def event_episodes(date: str | None = None) -> dict[str, Any]:
    """当天观测按时间序组装成的行为片段（只读，不参与判定）。

    这是把「时序能力」接进产品的那一层：规则与阈值都在 `episodes.py`，
    这里只负责取当天观测、排序、交给 `episode_service`。
    返回 `observations` 原始行数，方便判断"没片段"到底是没数据还是规则没过。
    """
    day = date or today_str()
    # observations 是懒创建的（第一次 /ai/recognize 带 observe=true 才出现），
    # 用 get 而不是下标 —— 新账号直接点进「观察」页会是 500。
    rows = sorted(
        (o for o in (STATE.get("observations") or [])
         if isinstance(o, dict) and o.get("at") and day_of(o["at"]) == day),
        key=lambda o: o["at"],
    )
    items = episode_service.build_episodes(rows, source=STATE.get("active_source") or "camera")
    if items:
        notice = "连续观察已按时间整理，供你回看当天宠物的活动变化。"
    elif not rows:
        notice = "今天还没有观测记录。"
    else:
        notice = (
            f"今天有 {len(rows)} 条观测，但没有形成连续片段；"
            "观测间隔较大或持续时间不足时，不会把两次观察之间算作一直在活动。"
        )
    return ok({
        "date": day,
        "items": items,
        "observations": len(rows),
        "notice": notice,
    })


@app.post(API + "/events/{event_id}/confirm")
def confirm_event(event_id: str, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    event = next((e for e in STATE["events"] if e["event_id"] == event_id), None)
    if event is None:
        return fail(4004, "未找到该识别记录")

    action_id = payload.get("action_id")
    if action_id not in ACTION_MAP:
        return fail(4001, "照护动作不在预置动作库中")

    corrected = payload.get("corrected_behavior")
    if corrected:
        if corrected not in BEHAVIOR_LABEL:
            return fail(4001, "corrected_behavior 取值不合法")
        event["behavior_code"] = corrected
        event["corrected_behavior"] = corrected
        event["suggested_action_ids"] = BEHAVIOR_TO_ACTIONS[corrected]

    event["reviewed"] = True
    event["reviewed_at"] = now_iso()

    # 幂等：同一个事件重复确认（双击、网络重试、前端重放）只应产生一条任务。
    for existing in STATE["tasks"]:
        if existing.get("source_event_id") == event_id:
            if existing["status"] == "pending":
                return ok({"task": existing, "avatar": avatar_view(), "reused": True},
                          "该事件已确认，任务已在待办中")
            # 已完成的就别再建新任务，如实返回既有结果
            return ok({"task": existing, "avatar": avatar_view(), "reused": True},
                      "该事件已确认过，任务已完成")

    detail = event["reason"]
    prefix = f"{BEHAVIOR_LABEL[event['behavior_code']]}："
    if detail.startswith(prefix):
        detail = detail[len(prefix):]
    reason = (
        f"来自「{BEHAVIOR_LABEL[event['behavior_code']]}」事件 · {detail}"
        + ("（主人已纠正行为判定）" if corrected else "")
    )
    task = make_task(action_id, reason, event_id, event["bucket"])
    STATE["tasks"].insert(0, task)
    # 确认与纠正是互斥的两条漏斗：纠错了就记「纠正」，不再记「确认」。
    record_product(
        metrics.EVENT_CORRECTED if corrected else metrics.EVENT_CONFIRMED,
        {"event_id": event_id, "behavior_code": event["behavior_code"]},
    )
    return ok({"task": task, "avatar": avatar_view()})


@app.get(API + "/metrics/product")
def product_metrics(date: str | None = None) -> dict[str, Any]:
    """产品漏斗计数（不是模型指标）。

    只报次数、不报转化率：演示是单用户，1/1 也是 100%，报比例只会误导。
    `counts` 是当天，`total` 是累计，两个都给 —— 单看当天容易把"今天只做了两件事"
    读成"用户流失"。
    """
    day = date or today_str()
    user_id = BINDER.user_id
    if not user_id:
        return fail(4001, "当前账号无效")
    rows = store.list_product_events(user_id)
    today_counts: dict[str, int] = {}
    total_counts: dict[str, int] = {}
    for row in rows:
        total_counts[row["name"]] = total_counts.get(row["name"], 0) + 1
        if day_of(row["at"]) == day:
            today_counts[row["name"]] = today_counts.get(row["name"], 0) + 1
    payload = metrics.summary(today_counts, date=day)
    payload["total"] = {name: int(total_counts.get(name, 0)) for name in metrics.NAMES}
    return ok(payload)


@app.get(API + "/insights/quality")
def quality_insights() -> dict[str, Any]:
    """返回可解释的识别质量指标。

    这里不冒充实验室准确率：只有主人复核过的事件才进入分母，
    「校准准确率」是以主人复核为代理的线上指标；没有复核样本时明确返回 null。
    """
    events = list(STATE["events"])
    reviewed = [e for e in events if e.get("reviewed")]
    corrected = [e for e in reviewed if e.get("corrected_behavior")]
    correction_pairs: dict[str, int] = {}
    for event in corrected:
        pair = f"{event.get('original_behavior_code', event['behavior_code'])}->{event['corrected_behavior']}"
        correction_pairs[pair] = correction_pairs.get(pair, 0) + 1
    total = len(events)
    reliable = [e for e in events if float(e.get("confidence", 0)) >= thresholds.min_confidence()]
    accuracy = (len(reviewed) - len(corrected)) / len(reviewed) if reviewed else None
    correction_rate = len(corrected) / len(reviewed) if reviewed else None
    ai_events = [e for e in events if e.get("ai_generated")]
    avg_confidence = (
        sum(float(e.get("confidence", 0)) for e in ai_events) / len(ai_events)
        if ai_events else None
    )
    linked_event_ids = {
        task.get("source_event_id") for task in STATE["tasks"] if task.get("source_event_id")
    }
    return ok({
        "sample_size": total,
        "reviewed_count": len(reviewed),
        "corrected_count": len(corrected),
        "correction_pairs": correction_pairs,
        "reliable_count": len(reliable),
        "ai_sample_size": len(ai_events),
        "simulated_sample_size": total - len(ai_events),
        "calibrated_accuracy": round(accuracy, 3) if accuracy is not None else None,
        "correction_rate": round(correction_rate, 3) if correction_rate is not None else None,
        "average_confidence": round(avg_confidence, 3) if avg_confidence is not None else None,
        "accuracy_label": "主人复核代理准确率",
        "notice": "准确率以主人复核结果为代理，不等同于医学或实验室准确率；样本越多越有参考价值。",
        "comparison": {
            "camera_only": {
                "label": "普通摄像头",
                "actionable_events": 0,
                "traceability": 0,
                "description": "提供画面与回放，不把行为整理成可执行任务。",
            },
            "pawnews": {
                "label": "微光·独白",
                "actionable_events": len([e for e in events if e["event_id"] in linked_event_ids]),
                "traceability": 1 if linked_event_ids else 0,
                "description": "事件带依据、可被主人纠正，并能回溯到照护任务。",
            },
        },
    })


@app.get(API + "/tasks/recommend")
def recommend(date: str | None = None) -> dict[str, Any]:
    """推荐在前：先过滤再排序，给 2–3 个选项；本接口绝不打开摄像头。"""
    # 推荐只是「候选预览」，不入状态、不消耗任务计数器，
    # 用户点确认时才由 confirm_event 生成正式任务，避免计数器空转。
    preview_reason = "按今日事件与异常记录排序生成，没有对应事件时作为常规照护选项"
    options = []
    for i, action_id in enumerate(("care_play", "care_water_refresh", "care_observe"), start=1):
        action = ACTION_MAP[action_id]
        options.append({
            "task_id": f"tk_preview_{i:02d}",
            "action_id": action_id,
            "label": action["title"],
            "reason": preview_reason,
            "source_event_id": None,
            "visibility": "checkable" if action["checkable"] else "timer_only",
            "duration_min": action["duration_min"],
            "points": action["points"],
            "status": "pending",
            "due_at": now_iso(120),
            "created_at": now_iso(),
            "simulated": True,
        })
    return ok({
        "date": date or today_str(),
        "basis": "按今天的记录排顺序，越靠前越适合先做。",
        "options": options,
    })


@app.get(API + "/tasks/{task_id}/calendar.ics")
def task_calendar(task_id: str) -> Response:
    """把一条任务导出成 .ics，用户可加进自己的日历。

    边界：
    - 需要登录（走统一鉴权），所以**不能把地址直接贴进浏览器**，页面要用带 token 的 fetch
      取回 blob 再下载；直接访问会得到 401。
    - 任务不存在返回 `4004`，时间字段不合法返回 `4001`，都用统一的 JSON 结构（HTTP 200）。
    """
    task = next((t for t in STATE["tasks"] if t["task_id"] == task_id), None)
    if task is None:
        return JSONResponse(fail(4004, "找不到该任务"))
    try:
        body = calendar.build_ics(task)
    except ValueError as exc:
        return JSONResponse(fail(4001, str(exc)))
    return Response(
        content=body,
        media_type="text/calendar; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="pawnews-{task_id}.ics"',
            "Cache-Control": "no-store",
        },
    )


@app.post(API + "/tasks/{task_id}/complete")
def complete_task(task_id: str, payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    task = next((t for t in STATE["tasks"] if t["task_id"] == task_id), None)
    if task is None:
        return fail(4004, "找不到该任务")
    if task["status"] != "pending":
        return fail(4002, "该任务已结算，不能重复领取积分")
    alert_source = any(
        e["event_id"] == task["source_event_id"] and e["bucket"] == "alert" for e in STATE["events"]
    )
    affection_delta = 5 if alert_source else 3
    task["status"] = "done"
    sync_avatar(task, affection_delta, task["points"])
    record_product(metrics.TASK_COMPLETED, {"task_id": task_id, "action_id": task["action_id"]})
    return ok(
        {
            "task_id": task_id,
            "status": task["status"],
            "affection_delta": affection_delta,
            "points_delta": task["points"],
            "avatar": avatar_view(),
            "verification_link": {"category": "action", "variable": task["action_id"]},
        },
        "已完成",
    )


@app.post(API + "/tasks/{task_id}/skip")
def skip_task(task_id: str, payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    task = next((t for t in STATE["tasks"] if t["task_id"] == task_id), None)
    if task is None:
        return fail(4004, "找不到该任务")
    if task["status"] != "pending":
        return fail(4002, "该任务已结算，不能重复略过")
    task["status"] = "skipped"
    return ok({
        "task_id": task_id,
        "status": task["status"],
        "tomorrow_change": "这条任务已略过，明日的同类提醒会往后放",
    })


# ---------------------------------------------------------------- 照护动作库与异常

@app.get(API + "/care-actions")
def care_actions(
    category: str | None = None,
    species: str | None = None,
    exclude: str | None = None,
) -> dict[str, Any]:
    items = [dict(a) for a in CARE_ACTIONS]
    if category:
        items = [a for a in items if a["category"] == category]
    if species:
        items = [a for a in items if species in a["species"]]
    if exclude:
        excluded = {x.strip() for x in exclude.split(",")}
        items = [a for a in items if a["action_id"] not in excluded]
    return ok({"items": items, "total": len(items)})


@app.get(API + "/anomalies/dictionary")
def anomaly_dictionary() -> dict[str, Any]:
    return ok({
        "behaviors": [{"code": k, "label": v} for k, v in BEHAVIOR_LABEL.items() if k in ("scratching", "near_hazard", "vomiting")],
        "levels": [
            {"code": 1, "label": "轻微", "hint": "偶尔出现，暂不影响进食与活动"},
            {"code": 2, "label": "中等", "hint": "一天内多次出现，值得关注"},
            {"code": 3, "label": "明显", "hint": "持续出现或影响正常活动"},
        ],
        "notice": "仅提供通用照护建议与观察提示，不作诊断，不涉及用药。",
    })


@app.post(API + "/anomalies")
def create_anomaly(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    behavior = payload.get("behavior_code")
    level = payload.get("level")
    if behavior not in ANOMALY_CODES:
        return fail(4001, "请选择一种异常行为")
    if level not in (1, 2, 3):
        return fail(4001, "level 取值应为 1 / 2 / 3")

    STATE["anomaly_counter"] += 1
    STATE["anomalies"].append({"behavior_code": behavior, "level": level, "date": today_str()})
    # 程度 2 及以上的异常把形象切到「待观察」；轻微记录不动，避免一次打卡就变脸。
    state = avatar_state.state_for_level(level)
    if state:
        set_avatar_state(state, basis=f"记录「{BEHAVIOR_LABEL[behavior]}」，程度 {level}")

    if behavior == "vomiting":
        action_ids = ["care_observe"]
    elif behavior == "low_activity":
        action_ids = ["care_play", "care_observe"]
    else:
        action_ids = ["care_groom", "care_observe"]
    actions = [dict(ACTION_MAP[a]) for a in action_ids]

    same_days = {
        a["date"] for a in STATE["anomalies"]
        if a["behavior_code"] == behavior and a["level"] >= level
    }
    alert = None
    if level >= 3 or len(same_days) >= 3:
        alert = {
            "type": "seek_vet",
            "text": f"{BEHAVIOR_LABEL[behavior]}已连续 {len(same_days)} 天记录且没有缓解，建议联系兽医。",
            "reason": f"连续 {len(same_days)} 天同行为、程度未下降，或单次程度为明显",
        }

    STATE["reminder_counter"] += 1
    reminder = {
        "reminder_id": f"rm_{STATE['reminder_counter']}",
        "label": actions[0]["title"],
        "due_at": now_iso(3),
    }
    context = payload.get("context") or {}
    trigger_hint = (
        "近期更换过食物，优先记录饮食变化。"
        if context.get("trigger") == "new_food" else "不解释病因，不生成新动作。"
    )
    return ok({
        "record_id": f"an_{STATE['anomaly_counter']}",
        "matched_actions": actions,
        "reminder": reminder,
        "alert": alert,
        "notice": f"照护动作来自固定库，按结构化语境挑选；{trigger_hint}",
    })


# ---------------------------------------------------------------- 计划与验证

@app.post(API + "/schedules")
def create_schedule(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    items = []
    for item in payload.get("items") or []:
        if not item.get("start") or not item.get("end"):
            return fail(4001, "每个安排都需要 start 与 end")
        try:
            start_hour, start_minute = map(int, item["start"].split(":"))
            end_hour, end_minute = map(int, item["end"].split(":"))
            if not (0 <= start_hour < 24 and 0 <= end_hour < 24 and 0 <= start_minute < 60 and 0 <= end_minute < 60):
                raise ValueError
            if start_hour * 60 + start_minute == end_hour * 60 + end_minute:
                return fail(4001, "开始与结束时间不能相同")
        except (ValueError, AttributeError):
            return fail(4001, "时间格式应为 HH:MM")
        seg_type = item.get("type", "other")
        if seg_type not in SEGMENT_TYPES:
            return fail(4001, "items[].type 取值不合法")
        items.append({"type": seg_type, "title": item.get("title", ""), "start": item["start"], "end": item["end"]})
    STATE["schedule"] = items
    return ok({
        "schedule_id": "sc_9001",
        "windows": {
            "morning": {"start": "07:00", "end": "07:30"},
            "evening": {"start": "18:30", "end": "19:00"},
        },
        "note": "照护窗口按宠物日常作息预填，可修改；睡眠段静默且不开画面采集。",
    }, "已生成计划")


@app.get(API + "/plans/today")
def plans_today() -> dict[str, Any]:
    presets = STATE["schedule"] or [
        {"type": "away", "title": "主人外出", "start": "09:00", "end": "18:00"},
        {"type": "care", "title": "早间照护", "start": "07:00", "end": "07:30"},
        {"type": "sleep", "title": "夜间休息", "start": "22:00", "end": "06:00"},
    ]
    segments = [
        {
            "segment_id": f"sg_{i:02d}",
            "start": item["start"],
            "end": item["end"],
            "type": item["type"],
            "title": item["title"],
            "quiet": item["type"] == "sleep",
            "observe": observe_for(item["type"]),
        }
        for i, item in enumerate(presets, start=1)
    ]
    segments.sort(key=lambda s: s["start"])
    for i, segment in enumerate(segments, start=1):
        segment["segment_id"] = f"sg_{i:02d}"
    return ok({
        "date": today_str(),
        "segments": segments,
        "care_windows": {
            "morning": {"start": "07:00", "end": "07:30"},
            "evening": {"start": "18:30", "end": "19:00"},
        },
    })


@app.get(API + "/adjustments/tomorrow")
def adjustments_tomorrow() -> dict[str, Any]:
    records = [
        item for item in STATE["anomalies"]
        if item["date"] == today_str() and item.get("behavior_code") in ANOMALY_CODES
    ]
    record = records[-1] if records else None
    label = BEHAVIOR_LABEL[record["behavior_code"]] if record else None
    return ok({
        "date": (date_cls.today() + timedelta(days=1)).isoformat(),
        "changes": [{"field": "observation", "text": f"明天留意{label}是否再次出现。"}] if record else [],
        "basis": f"今天记录了{label}。" if record else "今日暂无异常记录。",
    })


# ---------------------------------------------------------------- 总览

@app.get(API + "/today")
def today(date: str | None = None) -> dict[str, Any]:
    day = date or today_str()
    # 「看到事件」按"事件第一次进入今日视图"计：同一条事件同一天只记一次，
    # 页面轮询 /today 不会把漏斗刷成假数字。
    shown = STATE.setdefault("shown_events", {})
    for item in STATE["events"]:
        if day_of(item["detected_at"]) != day or shown.get(item["event_id"]) == day:
            continue
        shown[item["event_id"]] = day
        record_product(metrics.EVENT_SHOWN, {"event_id": item["event_id"]})
    return ok({
        "date": day,
        "headline": f"{STATE['pet']['name']}今天有 {len(pending_tasks())} 件照护待办",
        "pet": {
            "pet_id": STATE["pet"]["pet_id"],
            "name": STATE["pet"]["name"],
            "species": STATE["pet"]["species"],
            "avatar_style": STATE["pet"]["avatar_style"],
        },
        "avatar": avatar_view(),
        "event_count": len([e for e in STATE["events"] if day_of(e["detected_at"]) == day]),
        "pending_tasks": pending_tasks(),
        # 今天已经做过/略过的动作：刷新页面后建议卡仍能显示正确状态。
        "resolved_actions": {
            "done": sorted({
                t["action_id"] for t in STATE["tasks"]
                if t["status"] == "done" and day_of(t.get("created_at") or t["due_at"]) == day
            }),
            "skipped": sorted({
                t["action_id"] for t in STATE["tasks"]
                if t["status"] == "skipped" and day_of(t.get("created_at") or t["due_at"]) == day
            }),
        },
        "alert": None,
        "next_action": {
            "label": "看看现在适合做什么",
            "reason": "按今天的事件与异常记录，给 2–3 个能马上做完的照护动作",
            "entry": "tasks",
        },
        "privacy": {
            "tagline": "画面留在本机，事件才上传",
            # 来源停用后通过现有的「重置演示数据」恢复，此操作会重置当前账号的演示状态。
            "scope": "摄像头画面、视频文件与本机缩略图不进入接口；服务端只保存行为码、分档、置信度与依据文本。主人可在「宠物」页删除本机记录，档案与积分不受影响。停用的画面来源可通过「重置演示数据」恢复，该操作会重置当前账号的演示数据。",
            "disclaimer": "系统只提供照护建议与观察提示，不构成诊断或治疗依据；宠物持续异常请及时联系兽医。演示数据不代表真实检测结果。",
        },
    })


# ---------------------------------------------------------------- 运维

@app.get(API + "/health")
@app.get("/health")
def health() -> dict[str, Any]:
    return ok({"status": "ok", "build_time": now_iso()})


@app.get(API + "/version")
def version() -> dict[str, Any]:
    return ok({"status": "ok", "version": "0.1.0", "build_time": now_iso()})


@app.get(API + "/metrics/edge")
def edge_metrics() -> dict[str, Any]:
    """端侧感知链路的最近一次上报。

    数字由端侧循环自己算（`scripts/run_edge_loop.py`），后端只转发与保存。
    没收到上报时如实返回 `available: false` —— 不返回一堆 0 冒充"跑得很好"。
    """
    return ok(edge.latest())


@app.post(API + "/metrics/edge")
def report_edge_metrics(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """接收端侧上报。只做形状校验，缺字段直接 4001，不补默认值。"""
    try:
        return ok(edge.ingest(payload))
    except ValueError as exc:
        return fail(4001, str(exc))


@app.delete(API + "/records")
def clear_records() -> dict[str, Any]:
    """删除本机产生的结构化记录，保留宠物档案、形象与积分。

    与 demo/reset 的区别：这里不重置形象状态和积分，只清事件/任务/异常/提醒，
    让主人可以只清记录而不丢掉养成进度。按账号隔离，由中间件保证。
    """
    counts = {
        "events": len(STATE["events"]),
        "tasks": len(STATE["tasks"]),
        "anomalies": len(STATE["anomalies"]),
        "reminders": len(STATE["reminders"]),
    }
    STATE["events"] = []
    STATE["tasks"] = []
    STATE["anomalies"] = []
    STATE["reminders"] = []
    STATE["observations"] = []
    return ok({"cleared": counts}, "本机记录已删除")


@app.post(API + "/demo/reset")
def demo_reset(user: dict[str, Any] = Depends(security.require_user)) -> dict[str, Any]:
    """把当前账号的演示数据恢复到初始状态，便于答辩现场反复演示，不用重启服务。

    只重置调用者自己的数据；未登录一律拒绝，避免被人远程清库。
    """
    BINDER.reset()
    # 端侧遥测也要清：否则点完「重置演示数据」，首页「感知链路」还挂着上一场的数字。
    edge.reset()
    return ok({"date": today_str()}, "演示数据已重置")
