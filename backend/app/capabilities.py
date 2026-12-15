"""八类行为码的产出能力：谁是模型真判出来的，谁只能人工录入。

产品的行为码枚举有八类，但**能自动判定的只有两类**（`active`、`eating`，历史 PRS 基准的进食标签含饮水）。
这两件事一旦混在一起，就会出现最难看的一种演示：评委点一下「靠近危险源」，系统给出一条
我们自己都在 `docs/results.md` 里承认测不了的行为。

所以这里把「协议支持什么」和「系统能产出什么」拆开：

| 状态 | 含义 |
|---|---|
| `measured` | 模型能自动判出来，且有实测数字 |
| `manual_only` | 只能人工/演示录入，系统不会自动判定（原因逐条写明） |
| `abstain` | 不是识别结果，是「证据不足」的出口（4100） |

前端据此给新建事件打状态标；**历史事件仍按八类渲染** —— 枚举不删，删了旧数据没法显示。
"""

from __future__ import annotations

import os

#: 产品契约的八类行为码，顺序与 docs/api.md 3.5 一致
BEHAVIORS: tuple[str, ...] = (
    "drinking", "eating", "active", "low_activity",
    "scratching", "near_hazard", "vomiting", "unknown",
)

LABEL: dict[str, str] = {
    "drinking": "饮水",
    "eating": "进食",
    "active": "活动中",
    "low_activity": "活动减少",
    "scratching": "频繁挠抓",
    "near_hazard": "靠近危险区",
    "vomiting": "疑似呕吐",
    "unknown": "未确认",
}

#: 逐类的状态与原因。原因必须和 results.md 的覆盖表一致，改这里要同步改那张表。
DETAIL: dict[str, dict[str, str]] = {
    "active": {"status": "measured", "note": "历史 PRS 狗样本验证过活动；实验边车仅支持猫"},
    "eating": {"status": "measured", "note": "历史 PRS 狗样本将进食与饮水合并；实验边车仅支持猫，grooming 尚无跨域验证"},
    "drinking": {"status": "manual_only", "note": "并入 eating，没有能拆分进食/饮水的链路"},
    "low_activity": {"status": "manual_only", "note": "需要多日个人基线与时间窗聚合，单帧分类器给不出"},
    "scratching": {"status": "manual_only", "note": "需要重复动作的周期特征，尚未建模"},
    "near_hazard": {"status": "manual_only", "note": "没有检测器，危险区触发从未在实测中触发过"},
    "vomiting": {"status": "manual_only", "note": "需要时序模型 + 人工复核，尚未建模"},
    "unknown": {"status": "abstain", "note": "证据不足的兜底输出（4100），不是识别结果"},
}

#: 模型标识。后端不知道端侧加载了哪个 .pt，所以只认显式配置；
#: 真正的模型版本由端侧循环上报到 `/metrics/edge`。宁可显示未设置，也不编一个。
MODEL_VERSION_ENV = "PAWNEWS_MODEL_VERSION"


def status_of(code: str) -> str:
    return DETAIL.get(code, {}).get("status", "manual_only")


def measured() -> list[str]:
    """能自动判定的行为码。"""
    return [code for code in BEHAVIORS if status_of(code) == "measured"]


def manual_only() -> list[str]:
    """不能自动判定、只能人工录入的行为码。

    字段名叫 `disabled_behaviors` 是这个意思：**不自动产出**，不是"界面上不准出现"。
    演示流程仍然可以让主人手动选它，但必须带上「仅人工录入」的标记。
    """
    return [code for code in BEHAVIORS if status_of(code) == "manual_only"]


def abstain() -> list[str]:
    return [code for code in BEHAVIORS if status_of(code) == "abstain"]


def table() -> list[dict]:
    """完整能力表，供 `/ai/status` 与前端渲染。"""
    return [
        {"code": code, "label": LABEL[code], **DETAIL[code]}
        for code in BEHAVIORS
    ]


def model_version() -> str:
    return (os.getenv(MODEL_VERSION_ENV) or "").strip() or "unset"


def summary() -> dict:
    """`/ai/status` 直接展开这四个字段。"""
    return {
        "supported_behaviors": measured(),
        "disabled_behaviors": manual_only(),
        "abstain_behaviors": abstain(),
        "behaviors": table(),
        "model_version": model_version(),
    }
