"""把"置信度 + 容器检测"折成一条可测试的降级规则。

## 它解决什么

单帧分类器会把猫的**舔毛**判成 `eating`（`docs/video-check.md`、`docs/cat-retrain.md`）。
模型层面加猫数据也没治好，所以退一步做**规则层缓解**：
进食必然有容器，舔毛必然没有。

## 规则（来自 744 帧的阈值扫描，见 docs/cat-retrain.md 试验 F）

    预测是 eating 且「没有容器」且「置信度 < 0.7」→ 降级为 none（不打扰）

为什么要有置信度条件：总是否决会把真进食砍掉 66%（试验 E）；
加上置信度门控后，留出片段上舔毛误判 13→2（−85%），62 段上真进食只掉 12%（偏乐观）。

## 为什么放在这里而不是模型里

容器检测需要 torch/COCO 检测器，而 backend 是**纯标准库**。所以这里只做纯函数：
未来具备检测器的端侧调用方把 `has_container` 算好传进来。当前桌面端与离线回放
尚未接入产品事件提交，此处只提供纯函数与后端门控契约。
"""

from __future__ import annotations

import math
import os

#: 低于这个置信度才允许降级；0.7 是从 744 帧扫出来的工作点，不是普适常数
DOWNGRADE_BELOW = 0.7
THRESHOLD_ENV = "PAWNEWS_CAT_VETO_THRESHOLD"


def configured_threshold() -> float:
    """读可选工作点配置；非法值安全回退到实验默认值。"""
    raw = os.getenv(THRESHOLD_ENV, "").strip()
    if not raw:
        return DOWNGRADE_BELOW
    try:
        value = float(raw)
    except ValueError:
        return DOWNGRADE_BELOW
    return value if math.isfinite(value) and 0 <= value <= 1 else DOWNGRADE_BELOW

#: 只有这一类预测会被降级
WATCHED = "eating"

#: 降级目标：表示"没在吃"，不是"没看到猫"
DOWNGRADE_TO = "none"


def downgrade(
    behavior: str,
    confidence: float,
    *,
    has_container: bool,
    threshold: float | None = None,
) -> str:
    """返回应当采用的类别。不满足条件时原样返回。

    `has_container`：调用方用检测器算出的"画面里有没有碗/盘/食盆"。
    没有检测能力时传 `True`（= 不降级），保持旧行为 —— 这比误降级安全。
    """
    if behavior != WATCHED:
        return behavior
    if has_container:
        return behavior
    working_threshold = configured_threshold() if threshold is None else threshold
    if float(confidence) >= working_threshold:
        return behavior
    return DOWNGRADE_TO


def describe(threshold: float | None = None) -> dict[str, object]:
    """给接口/日志用的口径说明，避免"为什么我的 eating 没了"变成玄学。"""
    working_threshold = configured_threshold() if threshold is None else threshold
    return {
        "rule": f"{WATCHED} 且无容器 且置信度 < {working_threshold} → {DOWNGRADE_TO}",
        "threshold": working_threshold,
        "source": "docs/cat-retrain.md 试验 F（744 帧阈值扫描）",
        "cost": "留出片段舔毛误判 −85%；62 段真进食保留 88%（成本估计偏乐观）",
        "fallback": "没有容器检测能力时传 has_container=True，不降级",
    }
