"""健康日常管理 —— 初赛演示用最小后端。

只做两件事：把接口文档里的 P0 接口跑起来，返回结构完整的示例数据。
数据保存在进程内存里，重启即恢复初始状态，不接数据库。

统一返回结构：{"code": 0, "message": "OK", "data": {...}}
业务失败也返回 HTTP 200，用 code 区分，前端按 code 处理。
"""

from __future__ import annotations

import hashlib
from datetime import date as date_cls, datetime, timedelta, timezone
from typing import Any

from fastapi import Body, FastAPI, File, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(
    title="健康日常管理 API",
    description="初赛演示用最小后端。字段与《接口文档_健康日常管理》一致，数据为固定示例。",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

API = "/api/v1"
DEMO_TOKEN = "demo-jwt-token-string"


# ---------------------------------------------------------------- 统一返回

def ok(data: Any = None, message: str = "OK") -> dict[str, Any]:
    return {"code": 0, "message": message, "data": data}


def fail(code: int, message: str, data: Any = None) -> dict[str, Any]:
    return {"code": code, "message": message, "data": data}


def now_iso(offset_minutes: int = 0) -> str:
    t = datetime.now(timezone.utc) + timedelta(minutes=offset_minutes)
    return t.replace(microsecond=0).isoformat().replace("+00:00", "Z")


# ---------------------------------------------------------------- 每日卡片素材

CARD_POOL: dict[str, dict[str, Any]] = {
    "good": {
        "tone": "light",
        "illustrations": ["sunlit_room", "green_leaves", "town_sunrise"],
        "quotes": [
            "今天的光挺好，慢慢来。",
            "状态不错的时候，多做一个选择也不累。",
        ],
        "lines": [
            ["想做的事可以先挑一件开始。", "中间记得给自己留一点空。"],
            ["顺手记一下今天吃得怎么样。", "不用刻意，记下来就好。"],
        ],
    },
    "neutral": {
        "tone": "neutral",
        "illustrations": ["coffee_leaves", "orchid", "blue_sky"],
        "quotes": [
            "不用把每件事都安排满。",
            "按自己的节奏来就好。",
        ],
        "lines": [
            ["今天有几件小事，做完一件就少一件。", "记得喝口水再继续。"],
            ["坐着久了就起来走两步。", "剩下的等一会儿再说。"],
        ],
    },
    "tired": {
        "tone": "gentle",
        "illustrations": ["cloud", "fog_sunset"],
        "quotes": [
            "今天可以先放下一件事。",
            "累的时候，少做一点也是可以的。",
        ],
        "lines": [
            ["不用把每件事都做完。", "歇一会儿再继续。"],
            ["先把最要紧的那件做完。", "其他的留给明天。"],
        ],
    },
    "default": {
        "tone": "neutral",
        "illustrations": ["morning_window", "water_cup", "shoes", "book_coffee"],
        "quotes": [
            "慢一点也没关系，按自己的节奏来就好。",
            "今天也可以只做一件小事。",
        ],
        "lines": [
            ["今天有三件小事，做完一件就少一件。", "记得给自己留一会儿发呆的时间。"],
            ["窗外什么样？看一眼再继续。", "水杯空了就去接一杯。"],
        ],
    },
}


def build_card(mood: str | None, day: date_cls) -> dict[str, Any]:
    """按情绪档位取图与文案。未打卡时走 default 档位。

    选取只依赖档位与日期，保证 POST /moods 与 GET /today 返回同一张卡。
    """
    key = mood if mood in ("good", "neutral", "tired") else "default"
    pool = CARD_POOL[key]
    illustrations = pool["illustrations"]
    quotes = pool["quotes"]
    lines = pool["lines"]

    # 组内按日期轮换，避免每天都是同一张
    idx = day.toordinal() % len(illustrations)
    q_idx = day.toordinal() % len(quotes)
    l_idx = day.toordinal() % len(lines)

    return {
        "mood": mood if key != "default" else None,
        "source": "mood" if key != "default" else "default",
        "illustration": illustrations[idx],
        "quote": quotes[q_idx],
        "lines": lines[l_idx],
        "text_enabled": STATE["card_text_enabled"],
    }


# ---------------------------------------------------------------- 演示数据

STATE: dict[str, Any] = {
    "card_text_enabled": True,
    "profile": {
        "gender": "female",
        "age": 20,
        "height_cm": 165,
        "weight_kg": 54,
        "activity_level": "moderate",
        "goal": "maintain",
        "target_kcal": 1900,
        "dietary_notes": ["少吃辛辣"],
        "updated_at": now_iso(),
    },
    "dishes": [
        {
            "dish_id": "d_1001",
            "canteen": "一食堂",
            "window": "二楼家常菜",
            "name": "番茄炒蛋",
            "aliases": ["西红柿炒蛋"],
            "standard_portion_g": 150,
            "kcal_per_100g": 92,
            "tags": ["家常", "素食"],
            "image_url": None,
            "verified": True,
        },
        {
            "dish_id": "d_1002",
            "canteen": "一食堂",
            "window": "二楼家常菜",
            "name": "青椒肉丝",
            "aliases": [],
            "standard_portion_g": 150,
            "kcal_per_100g": 128,
            "tags": ["家常"],
            "image_url": None,
            "verified": True,
        },
        {
            "dish_id": "d_1007",
            "canteen": "一食堂",
            "window": "主食窗口",
            "name": "米饭",
            "aliases": ["白米饭"],
            "standard_portion_g": 200,
            "kcal_per_100g": 116,
            "tags": ["主食"],
            "image_url": None,
            "verified": True,
        },
    ],
    "meals": [],
    "discomforts": [],
    "moods": {},
    "mood_counter": 3000,
    "meal_counter": 6000,
    "discomfort_counter": 7000,
    "reminder_counter": 8000,
    "reminders": [
        {
            "reminder_id": "r_8002",
            "type": "activity",
            "label": "起身活动 3 分钟",
            "due_at": now_iso(30),
            "status": "pending",
            "source": "discomfort",
            "silent": False,
            "delivered_at": None,
            "related_id": None,
        },
        {
            "reminder_id": "r_8003",
            "type": "sleep",
            "label": "准备休息",
            "due_at": now_iso(180),
            "status": "pending",
            "source": "schedule",
            "silent": False,
            "delivered_at": None,
            "related_id": None,
        },
    ],
    "schedule": None,
}

RELIEF_METHODS: dict[str, list[dict[str, Any]]] = {
    "waist": [
        {
            "method_id": "relief_waist_01",
            "title": "起身伸展",
            "steps": ["站起来，双手扶腰", "缓慢向左右各转 10 秒", "坐下前先活动一下髋部"],
            "duration_min": 3,
            "suitable_levels": [1, 2],
        }
    ],
    "eye": [
        {
            "method_id": "relief_eye_01",
            "title": "远眺放松",
            "steps": ["看向六米外的地方 20 秒", "闭眼转动眼球", "把屏幕亮度调低一档"],
            "duration_min": 2,
            "suitable_levels": [1, 2, 3],
        }
    ],
    "neck": [
        {
            "method_id": "relief_neck_01",
            "title": "颈部放松",
            "steps": ["下巴微收，后颈拉长", "缓慢左右转头", "肩膀向后绕两圈"],
            "duration_min": 3,
            "suitable_levels": [1, 2],
        }
    ],
    "wrist": [
        {
            "method_id": "relief_wrist_01",
            "title": "手腕舒展",
            "steps": ["手掌向前推，保持 10 秒", "反方向轻拉手指", "甩手放松"],
            "duration_min": 2,
            "suitable_levels": [1, 2, 3],
        }
    ],
    "other": [
        {
            "method_id": "relief_general_01",
            "title": "起身走动",
            "steps": ["离开座位走一圈", "喝几口水", "深呼吸三次"],
            "duration_min": 3,
            "suitable_levels": [1, 2, 3],
        }
    ],
}

PART_LABELS = {
    "waist": "腰部",
    "eye": "眼部",
    "neck": "颈部",
    "wrist": "手腕",
    "other": "其他",
}


# ---------------------------------------------------------------- 认证与档案

@app.post(API + "/auth/demo-login")
def demo_login() -> dict[str, Any]:
    return ok(
        {
            "access_token": DEMO_TOKEN,
            "token_type": "bearer",
            "expires_in": 86400,
            "user": {"user_id": "u_demo", "nickname": "演示用户"},
        }
    )


@app.get(API + "/auth/me")
def me() -> dict[str, Any]:
    return ok(
        {
            "user_id": "u_demo",
            "username": "demo",
            "nickname": "演示用户",
            "created_at": now_iso(),
        }
    )


@app.get(API + "/profile")
def get_profile() -> dict[str, Any]:
    return ok(STATE["profile"])


@app.put(API + "/profile")
def update_profile(payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    profile = STATE["profile"]
    for key in ("gender", "age", "height_cm", "weight_kg", "activity_level", "goal", "dietary_notes"):
        if key in payload and payload[key] is not None:
            profile[key] = payload[key]

    # 粗算目标热量：不追求医学精度，只用于提示松紧
    weight = float(profile["weight_kg"])
    base = weight * 30
    factor = {"low": 1.0, "moderate": 1.1, "high": 1.25}.get(profile["activity_level"], 1.1)
    adjust = {"lose": -250, "maintain": 0, "gain": 200}.get(profile["goal"], 0)
    profile["target_kcal"] = int(round(base * factor + adjust))
    profile["updated_at"] = now_iso()
    return ok(profile, "已保存")


# ---------------------------------------------------------------- 菜品表

@app.get(API + "/dishes")
def list_dishes(
    canteen: str | None = None,
    window: str | None = None,
    keyword: str | None = None,
    page: int = 1,
    page_size: int = 50,
) -> dict[str, Any]:
    items = STATE["dishes"]
    if canteen:
        items = [d for d in items if d["canteen"] == canteen]
    if window:
        items = [d for d in items if d["window"] == window]
    if keyword:
        items = [
            d
            for d in items
            if keyword in d["name"] or any(keyword in a for a in d["aliases"])
        ]
    total = len(items)
    start = max(page - 1, 0) * page_size
    return ok(
        {
            "items": items[start : start + page_size],
            "page": page,
            "page_size": page_size,
            "total": total,
        }
    )


@app.post(API + "/dishes")
def create_dish(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    if not payload.get("name") or payload.get("kcal_per_100g") is None:
        return fail(4001, "缺少 name 或 kcal_per_100g")

    duplicate = any(
        d["name"] == payload["name"] and d["window"] == payload.get("window")
        for d in STATE["dishes"]
    )
    if duplicate:
        return fail(4009, "同一食堂窗口下已存在同名菜品")

    dish_id = f"d_{1000 + len(STATE['dishes']) + 1}"
    dish = {
        "dish_id": dish_id,
        "canteen": payload.get("canteen", ""),
        "window": payload.get("window", ""),
        "name": payload["name"],
        "aliases": payload.get("aliases", []),
        "standard_portion_g": payload.get("standard_portion_g", 150),
        "kcal_per_100g": payload["kcal_per_100g"],
        "tags": payload.get("tags", []),
        "image_url": None,
        "verified": False,
    }
    STATE["dishes"].append(dish)
    return ok({"dish_id": dish_id, "verified": False}, "添加成功")


# ---------------------------------------------------------------- 饮食记录

@app.post(API + "/meals/recognize")
async def recognize_meal(
    image: UploadFile | None = File(default=None),
    canteen: str | None = Query(default=None),
) -> dict[str, Any]:
    """识别只返回候选菜品，不返回热量。

    demo 模式：请求带 ?quality=low 时返回 4100，用于演示不可信时的点选回退。
    """
    if canteen == "__empty__":
        return fail(4101, "尚未录入菜品表，无法进行候选匹配")

    if image is not None:
        raw = await image.read()
        if len(raw) < 2048:
            return fail(
                4100,
                "照片中的菜品无法可靠确认，请从菜品表点选",
                {"photo_id": "p_5001", "reason": "low_quality", "candidates": []},
            )

    dishes = STATE["dishes"][:2]
    return ok(
        {
            "photo_id": "p_5001",
            "candidates": [
                {
                    "dish_id": d["dish_id"],
                    "name": d["name"],
                    "confidence": round(0.93 - i * 0.05, 2),
                    "portion_hint": "standard",
                }
                for i, d in enumerate(dishes)
            ],
            "uncertain_areas": [],
            "note": "识别结果仅用于确认菜品，热量在创建记录时由菜品表计算",
        }
    )


def _dish_by_id(dish_id: str) -> dict[str, Any] | None:
    return next((d for d in STATE["dishes"] if d["dish_id"] == dish_id), None)


@app.post(API + "/meals")
def create_meal(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    items_in = payload.get("items") or []
    if not items_in:
        return fail(4001, "items 至少需要 1 项")

    items_out = []
    subtotal = 0.0
    for item in items_in:
        dish = _dish_by_id(item.get("dish_id", ""))
        if dish is None:
            return fail(4004, f"菜品不存在：{item.get('dish_id')}")

        ratio = float(item.get("portion_ratio", 1.0))
        ratio = min(max(ratio, 0.3), 3.0)
        kcal = round(dish["standard_portion_g"] * dish["kcal_per_100g"] / 100 * ratio)
        subtotal += kcal
        items_out.append(
            {
                "dish_id": dish["dish_id"],
                "name": dish["name"],
                "portion_ratio": ratio,
                "kcal": kcal,
                "estimated": ratio != 1.0,
                "basis": "份量由用户调整，按标准份量折算" if ratio != 1.0 else "菜品表标准份量",
            }
        )

    STATE["meal_counter"] += 1
    meal_id = f"m_{STATE['meal_counter']}"
    day = payload.get("date") or date_cls.today().isoformat()

    meal = {
        "meal_id": meal_id,
        "date": day,
        "meal_type": payload.get("meal_type", "lunch"),
        "photo_id": payload.get("photo_id"),
        "items": items_out,
        "subtotal_kcal": int(round(subtotal)),
        "note": payload.get("note", ""),
        "created_at": now_iso(),
    }
    STATE["meals"].append(meal)

    day_total = sum(m["subtotal_kcal"] for m in STATE["meals"] if m["date"] == day)
    target = STATE["profile"]["target_kcal"]
    suggestion = None
    if day_total > target:
        suggestion = {
            "type": "activity",
            "text": "今天摄入比目标多一些，饭后走一会儿。",
            "action": {
                "action_id": "act_walk",
                "label": "饭后活动 15 分钟",
                "duration_min": 15,
            },
        }

    return ok(
        {
            "meal_id": meal_id,
            "date": day,
            "meal_type": meal["meal_type"],
            "items": items_out,
            "subtotal_kcal": meal["subtotal_kcal"],
            "day_total_kcal": day_total,
            "target_kcal": target,
            "suggestion": suggestion,
        },
        "记录成功",
    )


@app.get(API + "/meals")
def list_meals(date: str = Query(...)) -> dict[str, Any]:
    meals = [
        {
            "meal_id": m["meal_id"],
            "meal_type": m["meal_type"],
            "subtotal_kcal": m["subtotal_kcal"],
            "item_count": len(m["items"]),
            "created_at": m["created_at"],
        }
        for m in STATE["meals"]
        if m["date"] == date
    ]
    return ok({"date": date, "meals": meals})


@app.get(API + "/meals/summary")
def meal_summary(date: str = Query(...)) -> dict[str, Any]:
    meals = [m for m in STATE["meals"] if m["date"] == date]
    by_meal = {"breakfast": 0, "lunch": 0, "dinner": 0, "snack": 0}
    for m in meals:
        by_meal[m["meal_type"]] = by_meal.get(m["meal_type"], 0) + m["subtotal_kcal"]

    total = sum(by_meal.values())
    target = STATE["profile"]["target_kcal"]
    exceeded = total > target

    return ok(
        {
            "date": date,
            "total_kcal": total,
            "target_kcal": target,
            "remaining_kcal": max(target - total, 0),
            "by_meal": by_meal,
            "estimated_ratio": 0.33,
            "exceeded": exceeded,
            "suggestion": (
                {
                    "type": "activity",
                    "text": "今天摄入比目标多一些，饭后走一会儿。",
                    "action": {
                        "action_id": "act_walk",
                        "label": "饭后活动 15 分钟",
                        "duration_min": 15,
                    },
                }
                if exceeded
                else None
            ),
        }
    )


# ---------------------------------------------------------------- 情绪状态

@app.post(API + "/moods")
def create_mood(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    mood = payload.get("mood")
    if mood not in ("good", "neutral", "tired"):
        return fail(4001, "mood 取值应为 good / neutral / tired")

    day_str = payload.get("date") or date_cls.today().isoformat()
    try:
        day = date_cls.fromisoformat(day_str)
    except ValueError:
        return fail(4001, "date 格式应为 YYYY-MM-DD")

    existing = STATE["moods"].get(day_str)
    if existing:
        mood_id = existing["mood_id"]
        existing.update({"mood": mood, "note": payload.get("note", "")})
    else:
        STATE["mood_counter"] += 1
        mood_id = f"mo_{STATE['mood_counter']}"
        STATE["moods"][day_str] = {
            "mood_id": mood_id,
            "date": day_str,
            "mood": mood,
            "note": payload.get("note", ""),
        }

    card = build_card(mood, day)
    return ok(
        {
            "mood_id": mood_id,
            "date": day_str,
            "mood": mood,
            "card": card,
            "tone": CARD_POOL[mood]["tone"],
            "notice": "状态由本人标记，只用于调整卡片文案与提醒节奏，不作情绪判断",
        },
        "记录成功",
    )


@app.post(API + "/moods/{mood_id}/feedback")
def mood_feedback(mood_id: str, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    fit = bool(payload.get("fit", True))
    record = next((m for m in STATE["moods"].values() if m["mood_id"] == mood_id), None)
    if record is None:
        return fail(4004, "找不到该情绪记录")

    return ok(
        {
            "mood_id": mood_id,
            "fit": fit,
            "next_change": (
                "下次会换一组文案和配图，档位不变"
                if not fit
                else "已记录，继续保持这一组风格"
            ),
        }
    )


# ---------------------------------------------------------------- 不适与舒缓

@app.get(API + "/discomfort/dictionary")
def discomfort_dictionary() -> dict[str, Any]:
    return ok(
        {
            "parts": [{"code": k, "label": v} for k, v in PART_LABELS.items()],
            "levels": [
                {"code": 1, "label": "轻微", "hint": "略有感觉，不影响做事"},
                {"code": 2, "label": "中等", "hint": "比较明显，想休息一下"},
                {"code": 3, "label": "明显", "hint": "影响正常活动"},
            ],
            "notice": "仅提供通用缓解放松方法与就医提醒，不作诊断",
        }
    )


@app.post(API + "/discomforts")
def create_discomfort(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    part = payload.get("part")
    level = payload.get("level")
    if part not in PART_LABELS:
        return fail(4001, "part 取值不合法")
    if level not in (1, 2, 3):
        return fail(4001, "level 取值应为 1 / 2 / 3")

    STATE["discomfort_counter"] += 1
    record_id = f"dc_{STATE['discomfort_counter']}"
    day = payload.get("date") or date_cls.today().isoformat()

    methods = [
        m
        for m in RELIEF_METHODS.get(part, RELIEF_METHODS["other"])
        if level in m["suitable_levels"]
    ] or RELIEF_METHODS["other"]

    STATE["discomforts"].append(
        {
            "record_id": record_id,
            "date": day,
            "part": part,
            "level": level,
            "note": payload.get("note", ""),
            "completed": False,
        }
    )

    STATE["reminder_counter"] += 1
    reminder = {
        "reminder_id": f"r_{STATE['reminder_counter']}",
        "type": "activity",
        "label": f"{PART_LABELS[part]}放松 {methods[0]['duration_min']} 分钟",
        "due_at": now_iso(3),
        "status": "pending",
        "source": "discomfort",
        "silent": False,
        "delivered_at": None,
        "related_id": record_id,
    }
    STATE["reminders"].append(reminder)

    # 硬规则：同部位连续 3 天且程度未下降 -> 就医提示
    same_part_days = {
        d["date"]
        for d in STATE["discomforts"]
        if d["part"] == part and d["level"] >= level
    }
    alert = None
    if len(same_part_days) >= 3:
        alert = {
            "type": "seek_care",
            "text": f"{PART_LABELS[part]}不适已连续记录 {len(same_part_days)} 天且没有缓解，建议去校医院看看。",
            "reason": f"连续 {len(same_part_days)} 天同部位、程度未下降",
            "action": None,
        }

    return ok(
        {
            "record_id": record_id,
            "matched_methods": methods,
            "reminder": {
                "reminder_id": reminder["reminder_id"],
                "label": reminder["label"],
                "due_at": reminder["due_at"],
            },
            "alert": alert,
            "notice": "动作来自固定方法库，按部位与程度匹配，不生成解释",
        },
        "记录成功",
    )


@app.post(API + "/discomforts/{record_id}/complete")
def complete_discomfort(record_id: str, payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    record = next((d for d in STATE["discomforts"] if d["record_id"] == record_id), None)
    if record is None:
        return fail(4004, "找不到该不适记录")
    record["completed"] = bool(payload.get("completed", True))
    return ok(
        {
            "record_id": record_id,
            "completed": record["completed"],
            "feedback": payload.get("feedback", "same"),
        }
    )


# ---------------------------------------------------------------- 计划与提醒

@app.post(API + "/schedules")
def create_schedule(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    items = payload.get("items") or []
    for item in items:
        if not item.get("start") or not item.get("end"):
            return fail(4001, "每个安排都需要 start 与 end")
        if item["end"] <= item["start"]:
            return fail(4001, "end 必须晚于 start")

    has_workout = any(i.get("type") == "workout" for i in items)
    meal_windows = {
        "breakfast": {"start": "07:00", "end": "07:40"},
        "lunch": {"start": "11:30", "end": "12:20"},
        "dinner": (
            {"start": "17:30", "end": "18:20"}
            if has_workout
            else {"start": "18:10", "end": "18:50"}
        ),
    }
    STATE["schedule"] = {"items": items, "meal_windows": meal_windows, "has_workout": has_workout}

    return ok(
        {
            "schedule_id": "s_9001",
            "meal_windows": meal_windows,
            "dinner_shifted": has_workout,
            "shift_reason": "当日有健身安排，晚餐窗口前移" if has_workout else None,
        },
        "已生成计划",
    )


@app.get(API + "/plans/today")
def plans_today() -> dict[str, Any]:
    schedule = STATE["schedule"]
    segments = []
    meal_plan = []

    if schedule:
        for item in schedule["items"]:
            segments.append(
                {
                    "start": item["start"],
                    "end": item["end"],
                    "type": item["type"],
                    "title": item.get("title", ""),
                    "quiet": item["type"] in ("class", "exam"),
                }
            )
        for meal_type, window in schedule["meal_windows"].items():
            if meal_type == "breakfast":
                continue
            segments.append(
                {
                    "start": window["start"],
                    "end": window["end"],
                    "type": "meal",
                    "title": "早餐" if meal_type == "breakfast" else ("午餐" if meal_type == "lunch" else "晚餐"),
                    "quiet": False,
                }
            )
            meal_plan.append(
                {
                    "meal_type": meal_type,
                    "suggestion": (
                        "健身前吃，份量比平时略少"
                        if meal_type == "dinner" and schedule["has_workout"]
                        else "按食堂菜品表搭配一荤一素"
                    ),
                }
            )
        segments.sort(key=lambda s: s["start"])

    return ok(
        {
            "date": date_cls.today().isoformat(),
            "segments": segments,
            "meal_plan": meal_plan,
        }
    )


@app.get(API + "/reminders")
def list_reminders(date: str | None = None, status: str | None = None) -> dict[str, Any]:
    items = STATE["reminders"]
    if status:
        items = [r for r in items if r["status"] == status]
    return ok(
        {
            "items": [
                {
                    "reminder_id": r["reminder_id"],
                    "type": r["type"],
                    "label": r["label"],
                    "due_at": r["due_at"],
                    "status": r["status"],
                    "source": r["source"],
                    "silent": r["silent"],
                }
                for r in items
            ]
        }
    )


def _find_reminder(reminder_id: str) -> dict[str, Any] | None:
    return next((r for r in STATE["reminders"] if r["reminder_id"] == reminder_id), None)


@app.post(API + "/reminders/{reminder_id}/complete")
def complete_reminder(reminder_id: str, payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    reminder = _find_reminder(reminder_id)
    if reminder is None:
        return fail(4004, "找不到该提醒")
    reminder["status"] = "done"
    return ok(
        {
            "reminder_id": reminder_id,
            "status": "done",
            "streak_days": 4,
            "tomorrow_change": "明天的起身提醒间隔不变",
        }
    )


@app.post(API + "/reminders/{reminder_id}/skip")
def skip_reminder(reminder_id: str, payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    reminder = _find_reminder(reminder_id)
    if reminder is None:
        return fail(4004, "找不到该提醒")
    reminder["status"] = "skipped"
    return ok(
        {
            "reminder_id": reminder_id,
            "status": "skipped",
            "tomorrow_change": "明天这条提醒会往后放 10 分钟",
        }
    )


@app.post(API + "/reminders/{reminder_id}/deliver")
def deliver_reminder(reminder_id: str, payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    reminder = _find_reminder(reminder_id)
    if reminder is None:
        return fail(4004, "找不到该提醒")
    delivered_at = payload.get("delivered_at") or now_iso()
    reminder["delivered_at"] = delivered_at
    return ok(
        {
            "reminder_id": reminder_id,
            "delivered_at": delivered_at,
            "delivery_status": "shown",
        }
    )


@app.post(API + "/signals/passive")
def passive_signal(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    signal_type = payload.get("signal_type")
    if signal_type not in ("screen_time_long", "inactivity", "calendar_busy"):
        return fail(4001, "signal_type 取值不合法")
    bucket = payload.get("bucket")
    if bucket not in ("normal", "long", "very_long"):
        return fail(4001, "bucket 取值不合法")

    accepted = bucket != "normal"
    reminders = []
    if accepted:
        STATE["reminder_counter"] += 1
        reminder = {
            "reminder_id": f"r_{STATE['reminder_counter']}",
            "type": "activity",
            "label": "起身活动 3 分钟",
            "due_at": now_iso(1),
            "status": "pending",
            "source": "activity",
            "silent": False,
            "delivered_at": None,
            "related_id": None,
        }
        STATE["reminders"].append(reminder)
        reminders.append(
            {
                "reminder_id": reminder["reminder_id"],
                "type": "activity",
                "label": reminder["label"],
                "due_at": reminder["due_at"],
                "silent": False,
            }
        )

    return ok(
        {
            "accepted": accepted,
            "privacy_note": "只保存是否达标与连续天数",
            "reminders": reminders,
        }
    )


# ---------------------------------------------------------------- 今日总览

@app.get(API + "/today")
def today(date: str | None = None) -> dict[str, Any]:
    day_str = date or date_cls.today().isoformat()
    try:
        day = date_cls.fromisoformat(day_str)
    except ValueError:
        return fail(4001, "date 格式应为 YYYY-MM-DD")

    mood_record = STATE["moods"].get(day_str)
    card = build_card(mood_record["mood"] if mood_record else None, day)

    meals = [m for m in STATE["meals"] if m["date"] == day_str]
    total = sum(m["subtotal_kcal"] for m in meals)
    target = STATE["profile"]["target_kcal"]
    pending = [r for r in STATE["reminders"] if r["status"] == "pending"]

    discomforts = [d for d in STATE["discomforts"] if d["date"] == day_str]

    return ok(
        {
            "date": day_str,
            "headline": f"今天摄入 {total} / {target} kcal，还有 {len(pending)} 件事待完成",
            "daily_card": card,
            "kcal": {
                "total": total,
                "target": target,
                "remaining": max(target - total, 0),
                "exceeded": total > target,
            },
            "discomfort_count": len(discomforts),
            "alert": None,
            "pending_reminders": [
                {
                    "reminder_id": r["reminder_id"],
                    "label": r["label"],
                    "due_at": r["due_at"],
                }
                for r in pending
            ],
            "next_action": {
                "type": "activity",
                "label": "饭后活动 15 分钟",
                "reason": "当日累计摄入接近目标",
            },
            "privacy": {
                "tagline": "记录留在本机，建议只是参考",
                "scope": "个人情况、饮食与不适记录保留在本机；仅菜品确认存疑时使用外部识别，所传内容不含身体信息。",
                "disclaimer": "热量与建议为估算和通用方法，不构成医疗诊断或治疗依据；如有持续不适请及时就医。",
            },
        }
    )


@app.get(API + "/adjustments/tomorrow")
def adjustments_tomorrow() -> dict[str, Any]:
    changes = [
        {
            "field": "meal_plan",
            "text": "明天午餐建议维持一荤一素，晚餐窗口仍按前移后的时间",
        }
    ]

    today_str = date_cls.today().isoformat()
    mood_record = STATE["moods"].get(today_str)
    if mood_record and mood_record["mood"] == "tired":
        changes.append(
            {
                "field": "tone",
                "text": "今天标记了有点累，明天的卡片与建议会用更轻的语气",
            }
        )

    return ok(
        {
            "date": (date_cls.today() + timedelta(days=1)).isoformat(),
            "changes": changes,
            "basis": "依据今日实际摄入、不适记录、情绪状态与提醒完成情况",
        }
    )


# ---------------------------------------------------------------- 运维

@app.get("/health")
def health() -> dict[str, Any]:
    return ok({"status": "ok", "build_time": now_iso()})


@app.get(API + "/version")
def version() -> dict[str, Any]:
    return ok({"status": "ok", "version": "0.1.0", "build_time": now_iso()})
