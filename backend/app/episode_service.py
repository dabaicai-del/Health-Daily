"""把观测行组装成行为片段（episode），并给主链路提供重复检测的冷却判断。

## 为什么需要这一层

时序规则（`episodes.py`，34 项测试）原来只在离线脚本里用：产品接口 `/events/detect`
是单帧的，前端看不到任何"片段"。于是"能识别一段行为"这件事只存在于论文和脚本里。

这一层做两件事：
1. **只读组装**：把当天观测行按时间排好喂给 `build_from_series`，产出带绝对时间的片段。
   它不参与主链路判定，也不写库 —— 算错了最多是展示不对，不会影响事件与积分。
2. **重复检测去重**：连续帧会为同一个行为反复建事件。主链路按"同行为 + 未复核 + 90 秒内"
   合并，避免一个人站着不动就给用户攒出十条相同的提醒。

## 为什么冷却只对"未复核"的事件生效

主人复核过（确认/纠正）就说明那一条已经被处理过，此时再来一次检测应该产生**新**事件，
而不是被旧事件吞掉。没有复核的才属于"同一件事还在持续"，该合并。
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Iterable

from app.episodes import EPISODE_RULES, RawPrediction, build_from_series

#: 同一个行为在这么长时间内重复检测，视为同一次事件
DEDUPE_WINDOW_SECONDS = 90.0


def parse_ts(value: str) -> datetime | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    try:
        moment = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def build_episodes(
    observations: Iterable[dict[str, Any]],
    *,
    source: str = "camera",
    rules: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """把已按时间升序的观测行组装成片段。

    输出在 `BehaviorEpisode.as_dict()` 之上补两样东西：
    - `start_at` / `end_at`：绝对时间（UTC ISO），前端要显示"几点到几点"；
    - `label`：行为中文名，前端不再自己维护一份映射。
    `start` / `end` 保留为相对片段起点的秒数，画时间轴时直接用。
    """
    rows: list[tuple[datetime, dict[str, Any]]] = []
    for row in observations:
        if not isinstance(row, dict):
            continue
        moment = parse_ts(row.get("at"))
        if moment is None:
            continue
        rows.append((moment, row))
    if len(rows) < 2:
        return []
    rows.sort(key=lambda item: item[0])

    base = rows[0][0]
    predictions = [
        RawPrediction(
            at=round((moment - base).total_seconds(), 3),
            code=str(row.get("behavior") or "unknown"),
            confidence=float(row.get("confidence") or 0.0),
            frame_ref=str(row.get("at") or ""),
        )
        for moment, row in rows
    ]
    episodes = build_from_series(predictions, rules=rules or EPISODE_RULES, source=source)

    result: list[dict[str, Any]] = []
    for episode in episodes:
        payload = episode.as_dict()
        start_at = base.timestamp() + payload["start"]
        end_at = base.timestamp() + payload["end"]
        payload["start_at"] = datetime.fromtimestamp(start_at, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        payload["end_at"] = datetime.fromtimestamp(end_at, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        payload["label"] = _label(payload["behavior"])
        result.append(payload)
    result.sort(key=lambda item: item["start"])
    return result


def _label(behavior: str) -> str:
    try:
        from app.capabilities import LABEL  # 局部导入：避免与 capabilities 的初始化顺序耦合
        return LABEL.get(behavior, behavior)
    except Exception:  # pragma: no cover - 标签缺失不该影响数据
        return behavior


def should_merge(
    previous_detected_at: str | None,
    now: str | None = None,
    *,
    window: float = DEDUPE_WINDOW_SECONDS,
) -> bool:
    """上一条同行为事件是否还在冷却窗口内（未复核时才调用）。"""
    prev = parse_ts(previous_detected_at or "")
    current = parse_ts(now or "") or datetime.now(timezone.utc)
    if prev is None:
        return False
    return (current - prev).total_seconds() < window


def merge_reason(behavior: str, window: float = DEDUPE_WINDOW_SECONDS) -> str:
    return f"{_label(behavior)}刚刚记录过（{int(window)} 秒内不重复建单）"
