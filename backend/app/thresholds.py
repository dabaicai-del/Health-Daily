"""识别置信度阈值：一处定义，三处引用。

原来的问题是「同一个数写三遍」：`0.5` 在 `main.py` 里硬编码了三处
（`/ai/recognize` 的 4100 判定、活动趋势的 active 计数、质检的 reliable 过滤），
本机基线的 `0.8` 又独自躺在 `ai.py` 里。改一处忘一处，就会出现
「接口按 0.5 放行、统计按 0.5 算、本机基线按 0.8 拒」这种自相矛盾的状态。

## 为什么是两个数，不是一个

- `min_confidence()`（默认 **0.5**）——**接口闸门**：低于它不生成事件，返回 4100。
- `local_vision_min()`（默认 **0.8**）——**本机基线闸门**：三分类粗判只映射 `active`，
  且要有更高的把握。

这不是配置漂移，是两条链路的能力不同：本机基线只有三分类，`resting` 与 `active`
在单帧上极易混，映射到八类码本身就是有损的，所以它的闸门必须比云端 VLM 严。

## 严格模式

`PAWNEWS_CONFIDENCE_MODE=strict` 把接口闸门从 0.5 提到 0.8。代价在
`docs/results.md` 2.2 有实测：弃答 5.6% → 72.2%，端到端正确率 0.722 → 0.278。
**只在需要压误报的场合开，演示不要开。**
"""

from __future__ import annotations

import os

MODE_ENV = "PAWNEWS_CONFIDENCE_MODE"
MIN_ENV = "PAWNEWS_MIN_CONFIDENCE"
#: 保留原名作为别名：既有部署与测试都在用它，改名会静默失效
LOCAL_MIN_ENV = "PAWNEWS_LOCAL_VISION_MIN"

STANDARD_MIN = 0.5
STRICT_MIN = 0.8
LOCAL_DEFAULT = 0.8

VALID_MODES = ("standard", "strict")


def mode() -> str:
    """当前模式。非法值回落 standard —— 拼错一个环境变量不该把闸门静默改成 strict。"""
    value = (os.getenv(MODE_ENV) or "").strip().lower()
    return value if value in VALID_MODES else "standard"


def _ratio(raw: str | None, fallback: float) -> float:
    """解析 0–1 的开区间数值；非法输入回落默认值，不抛异常（状态接口要用它）。"""
    if not raw:
        return fallback
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return fallback
    return value if 0.0 < value <= 1.0 else fallback


def min_confidence() -> float:
    """接口闸门。显式配置优先于模式。"""
    return _ratio(os.getenv(MIN_ENV), STRICT_MIN if mode() == "strict" else STANDARD_MIN)


def local_vision_min() -> float:
    """本机基线闸门。`PAWNEWS_LOCAL_VISION_MIN` 显式配置优先。"""
    return _ratio(os.getenv(LOCAL_MIN_ENV), LOCAL_DEFAULT)


def describe() -> dict:
    """给 `/ai/status` 用：把当前工作点摆出来，而不是让人去翻环境变量。"""
    return {
        "mode": mode(),
        "min_confidence": min_confidence(),
        "local_vision_min": local_vision_min(),
        "standard_min_confidence": STANDARD_MIN,
        "strict_min_confidence": STRICT_MIN,
    }
