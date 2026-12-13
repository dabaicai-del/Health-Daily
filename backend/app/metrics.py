"""产品漏斗：六个事件，只报计数不报比例。

## 为什么只报计数

演示环境是单用户。单用户下"确认率 100%"和"确认率 0%"都只由一件事决定，
报百分比不是信息，是误导。所以接口给的是 `counts`，另外附上每个事件的**口径**，
让读到的人自己判断这个数字能说明什么。

## 六个事件的口径（也是这一版的全部埋点）

| 事件 | 什么时候记 | 口径说明 |
|---|---|---|
| `app_open` | 登录成功（演示登录或账号登录） | 一次登录算一次打开；刷新页面不重复计 |
| `event_shown` | 事件第一次进入"今日"视图 | 同一条事件同一天只记一次，轮询不叠加 |
| `event_confirmed` | 主人确认一条识别记录 | 重复确认（双击/重试）不重复计 |
| `event_corrected` | 确认时纠正了行为判定 | 与 `event_confirmed` 互斥，二选一 |
| `task_accepted` | 采纳一条建议并**新建**任务 | 复用已有任务不算 |
| `task_completed` | 完成一条任务 | 略过不算完成 |

这些是**产品行为**，不是模型指标。模型的准确率、误报率在 `docs/results.md` 与
`/metrics/edge`，两套数字不要混着讲。
"""

from __future__ import annotations

APP_OPEN = "app_open"
EVENT_SHOWN = "event_shown"
EVENT_CONFIRMED = "event_confirmed"
EVENT_CORRECTED = "event_corrected"
TASK_ACCEPTED = "task_accepted"
TASK_COMPLETED = "task_completed"

NAMES: tuple[str, ...] = (
    APP_OPEN,
    EVENT_SHOWN,
    EVENT_CONFIRMED,
    EVENT_CORRECTED,
    TASK_ACCEPTED,
    TASK_COMPLETED,
)

LABEL: dict[str, str] = {
    APP_OPEN: "打开应用",
    EVENT_SHOWN: "看到事件",
    EVENT_CONFIRMED: "确认事件",
    EVENT_CORRECTED: "纠正判定",
    TASK_ACCEPTED: "采纳建议",
    TASK_COMPLETED: "完成任务",
}

DEFINITION: dict[str, str] = {
    APP_OPEN: "登录成功一次计一次；刷新页面不重复计",
    EVENT_SHOWN: "同一条事件同一天只计一次，轮询不叠加",
    EVENT_CONFIRMED: "重复确认（双击、重试）只计一次",
    EVENT_CORRECTED: "确认时纠正了行为判定，与「确认事件」互斥",
    TASK_ACCEPTED: "采纳建议且新建了任务；复用已有任务不计",
    TASK_COMPLETED: "完成一条任务；略过不计",
}


def summary(counts: dict[str, int], *, date: str) -> dict[str, object]:
    """把计数包成接口返回。缺的补 0，不补别的。"""
    return {
        "date": date,
        "unit": "次",
        "counts": {name: int(counts.get(name, 0)) for name in NAMES},
        "labels": dict(LABEL),
        "definitions": dict(DEFINITION),
        "notes": [
            "单用户演示，只报计数不报转化率：1/1 也是 100%，会误导。",
            "这是产品行为口径，不是模型指标；模型数字见 /metrics/edge 与 docs/results.md。",
        ],
    }
