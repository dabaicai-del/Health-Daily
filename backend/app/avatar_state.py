"""形象状态：由「刚完成的照护动作」与「刚发生的事件」驱动。

## 修的是什么

`STATE["avatar"]["state"]` 原来只在种子数据里写过一次 `"idle"`，之后从未被赋值 ——
六态动画（idle / eating / sleeping / playing / alert / abnormal）实际上只有一帧。
`docs/product.md` 写的「形象的任何状态变化都必须能回溯到具体事件、任务」因此是空的：
不是回溯不了，是**根本没有变化**。

## 映射规则

状态只表达"刚刚发生了什么"，不是宠物的真实状态，也不参与任何判定：

| 来源 | 状态 |
|---|---|
| 完成进食/饮水类任务 | `eating` |
| 完成陪伴类任务 | `playing` |
| 完成休息类任务 | `sleeping` |
| 完成梳毛/清洁/安全检查任务 | `idle`（回到安静） |
| 产生 `alert` 档事件（靠近危险区、疑似呕吐） | `alert` |
| 记录异常（程度 ≥2） | `abnormal` |

映射收成纯函数放在这里，路由只负责调用 —— 这样"哪种动作对应哪个状态"可以被单测钉住，
而不是散在几处 if 里。
"""

from __future__ import annotations

STATE_LABEL: dict[str, str] = {
    "idle": "安静",
    "eating": "进食中",
    "sleeping": "休息中",
    "playing": "玩耍中",
    "alert": "需要留意",
    "abnormal": "待观察",
}

#: 照护动作类别 → 形象状态。未知类别回落到 idle，不猜。
ACTION_STATE: dict[str, str] = {
    "feed": "eating",
    "hydrate": "eating",
    "play": "playing",
    "rest": "sleeping",
    "groom": "idle",
    "litter": "idle",
    "safety": "idle",
}

#: 事件分档 → 形象状态。只有 alert 档会改状态；normal/watch 不动。
BUCKET_STATE: dict[str, str] = {
    "alert": "alert",
    "watch": "",
    "normal": "",
}


def state_for_action(category: str | None) -> str:
    return ACTION_STATE.get(str(category or ""), "idle")


def state_for_bucket(bucket: str | None) -> str:
    """返回空串表示不改状态。"""
    return BUCKET_STATE.get(str(bucket or ""), "")


def state_for_level(level: int) -> str:
    """异常记录：程度 2 及以上进入待观察；轻微记录不动形象。"""
    return "abnormal" if int(level or 0) >= 2 else ""


def label(state: str) -> str:
    return STATE_LABEL.get(state, STATE_LABEL["idle"])


def is_known(state: str) -> bool:
    return state in STATE_LABEL
