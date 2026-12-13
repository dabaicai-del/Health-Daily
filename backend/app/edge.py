"""端云协同的判定层：什么时候信端侧、什么时候上云、什么时候弃权。

## 先说清它解决什么

产品原来的视觉链路是「用户点一次 → 抓一帧 → 送云端 VLM」，连续观察是「60 秒一轮、一轮 3 帧」。
这等于**抽样看**：每分钟只存在 0.05 秒的画面被看过。端侧常驻要解决的就是这个——

> 端侧以 2 fps 一直看，只有**触发帧**才可能上云；云端调用量维持在同一个量级，
> 而端侧覆盖时长从每天 30 分钟变成 24 小时。

## 三条不可协商的口径

1. **端侧常驻 ≠ 端侧上报。** 端侧每帧都算，但只有触发帧才进云端队列。把 2 fps 的每一帧都
   送去云端，那不是端云协同，那是把账单放大 1440 倍。
2. **上云预算是硬约束。** 触发多了必须按优先级丢。没有预算这条，运动会把云端调用打满，
   "端侧常驻"就变成了成本灾难 —— 实测数据见 `docs/edge-cloud.md`。
3. **弃权是合法输出。** 两边都拿不准时返回 4100，绝不退回到低置信结论。这一条与
   `scripts/eval_core.py` 的 `fuse()` 是同一套语义，两边由同一张测试表钉住。

## 为什么危险区可以越过预算

预算用来压住"运动导致的频繁触发"，但 `near_hazard` 是安全事件。漏一次阳台边沿的越界，
比多发六次心跳严重得多。所以 `zone` 触发**不受预算限制**，并在计数里单列，
让"预算被安全事件突破了几次"是可查的，而不是悄悄发生。
"""

from __future__ import annotations

from collections import Counter, deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from statistics import mean

# ---------------------------------------------------------------- 触发策略


@dataclass(frozen=True)
class TriggerPolicy:
    """触发阈值。默认值对应「家里的固定机位、2 fps 采样」，不是普适最优。"""

    frame_diff: float = 6.0          # 灰度帧差均值（0–255），低于它认为画面没变
    low_confidence: float = 0.55     # 端侧置信低于它就要云端看一眼
    heartbeat: float = 30.0          # 秒；再安静也要这么久试一次上云
    heartbeat_grace: float = 45.0    # 秒；静默超过它，心跳**越过预算**强制上云
    max_per_minute: int = 6          # 上云预算（每 60 秒最多几次）
    zone_overlap: float = 0.05       # 危险区重叠比阈值


@dataclass(frozen=True)
class FrameObservation:
    """端侧对一帧的判定。`frame_diff` 与 `zone_overlap` 由端侧自己算，不上云。"""

    at: float
    code: str
    confidence: float
    frame_diff: float = 0.0
    zone_overlap: float | None = None
    frame_ref: str = ""


@dataclass(frozen=True)
class TriggerDecision:
    send: bool
    reason: str = ""
    """触发原因：zone / low_confidence / state_switch / motion / heartbeat / 空"""
    suppressed: str = ""
    """若因预算被压掉，这里记原本的原因；没被压掉为空"""
    forced: bool = False
    """因静默超过 heartbeat_grace 而越过预算。原因保真，不伪造成 heartbeat"""


class EdgeGate:
    """有状态的触发闸门。一路画面一个实例。

    优先级：危险区 > 低置信 > 状态切换 > 画面变化 > 心跳。
    低置信排在状态切换之前，是因为置信度低意味着"端侧自己都不确定"，那种帧最需要云端。
    """

    def __init__(self, policy: TriggerPolicy | None = None) -> None:
        self.policy = policy or TriggerPolicy()
        self._last_code = ""
        self._last_send_at: float | None = None
        self._send_times: deque[float] = deque(maxlen=256)
        self.zone_overrides = 0
        self.silence_overrides = 0

    def _budget_left(self, at: float) -> int:
        window_start = at - 60.0
        while self._send_times and self._send_times[0] < window_start:
            self._send_times.popleft()
        return self.policy.max_per_minute - len(self._send_times)

    def consider(self, observation: FrameObservation) -> TriggerDecision:
        policy = self.policy
        reason = ""
        if observation.zone_overlap is not None and observation.zone_overlap >= policy.zone_overlap:
            reason = "zone"
        elif observation.confidence < policy.low_confidence:
            reason = "low_confidence"
        elif self._last_code and observation.code != self._last_code:
            reason = "state_switch"
        elif observation.frame_diff >= policy.frame_diff:
            reason = "motion"
        else:
            since = None if self._last_send_at is None else observation.at - self._last_send_at
            if since is None or since >= policy.heartbeat:
                reason = "heartbeat"

        self._last_code = observation.code
        if not reason:
            return TriggerDecision(False)

        budget_left = self._budget_left(observation.at)
        forced = False
        if budget_left <= 0 and reason != "zone":
            # 静默硬保证：距上次上云超过 heartbeat_grace 就必须真的发出去，**不看原因**。
            # 只看 heartbeat 是不够的 —— 实测中静默末尾那一帧往往正好是 motion，
            # 它抢在心跳前面被判为「预算满，压掉」，于是 45 秒的保证失效（实测 47.7 秒）。
            silent = (
                self._last_send_at is not None
                and observation.at - self._last_send_at >= self.policy.heartbeat_grace
            )
            if not silent:
                return TriggerDecision(False, suppressed=reason)
            forced = True
            self.silence_overrides += 1

        if reason == "zone" and budget_left <= 0:
            # 安全事件越过预算：记账而不是悄悄发生
            self.zone_overrides += 1

        self._send_times.append(observation.at)
        self._last_send_at = observation.at
        return TriggerDecision(True, reason=reason, forced=forced)


# ---------------------------------------------------------------- 融合判定


@dataclass(frozen=True)
class Decision:
    """一次判定结果。`code is None` 表示弃权（对应产品侧 4100）。"""

    code: str | None
    source: str            # edge / cloud / abstain
    conflict: bool = False
    reason: str = ""

    @property
    def abstained(self) -> bool:
        return self.code is None


def fuse_decision(
    edge_code: str,
    edge_confidence: float,
    cloud_code: str | None,
    cloud_confidence: float | None,
    *,
    high: float = 0.8,
) -> Decision:
    """端云融合：端侧高置信直接采信；否则云端；两边都不作答就弃权。

    与 `scripts/eval_core.py` 的 `fuse()` 是同一套语义 —— 那边逐片段做评测，
    这边逐帧做在线判定。**改一边必须改另一边，两边各有一张相同的测试表。**
    """
    edge_ok = edge_code not in ("", "unknown")
    cloud_ok = cloud_code not in (None, "", "unknown")

    if edge_ok and edge_confidence >= high:
        return Decision(edge_code, "edge", reason="端侧高置信")
    if not cloud_ok:
        return Decision(None, "abstain", reason="端侧置信不足且云端未作答")
    if not edge_ok:
        return Decision(cloud_code, "cloud", reason="端侧无结论，云端作答")
    conflict = edge_code != cloud_code
    return Decision(
        cloud_code,
        "cloud",
        conflict=conflict,
        reason="与端侧冲突，云端优先" if conflict else "与端侧一致",
    )


# ---------------------------------------------------------------- 指标


def _percentile(values: list[float], q: float) -> float:
    """线性插值分位数。样本为空返回 0，不返回 NaN —— 前端要渲染它。"""
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return round(ordered[0], 1)
    position = (len(ordered) - 1) * q
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    weight = position - low
    return round(ordered[low] * (1 - weight) + ordered[high] * weight, 1)


@dataclass
class EdgeMetrics:
    """端侧循环的一组可核对计数。

    只记事实：进来多少帧、送出去多少帧、推理多久、两次上云之间最长隔了多久。
    **不记"节省了多少百分比"** —— 那个数字取决于拿什么当基线，应该由报告显式写出基线，
    而不是在这里算好。
    """

    model_version: str = "unknown"
    frames_in: int = 0
    frames_sent_cloud: int = 0
    cloud_calls: int = 0
    suppressed: int = 0
    triggers: Counter = field(default_factory=Counter)
    infer_ms: deque = field(default_factory=lambda: deque(maxlen=4000))
    send_times: list[float] = field(default_factory=list)
    started_at: float | None = None
    last_at: float | None = None

    def observe(self, observation: FrameObservation, decision: TriggerDecision, infer_ms: float) -> None:
        self.frames_in += 1
        if self.started_at is None:
            self.started_at = observation.at
        self.last_at = observation.at
        if infer_ms >= 0:
            self.infer_ms.append(float(infer_ms))
        if decision.send:
            self.frames_sent_cloud += 1
            self.cloud_calls += 1
            self.triggers[decision.reason] += 1
            self.send_times.append(observation.at)
        elif decision.suppressed:
            self.suppressed += 1
            self.triggers[f"suppressed:{decision.suppressed}"] += 1

    def gaps(self) -> list[float]:
        """相邻两次上云之间的间隔（秒）。首帧到第一次上云的间隔也算一段。"""
        if not self.send_times:
            return []
        gaps = [self.send_times[i] - self.send_times[i - 1] for i in range(1, len(self.send_times))]
        if self.started_at is not None:
            gaps.insert(0, self.send_times[0] - self.started_at)
        return [round(gap, 2) for gap in gaps]

    def snapshot(self) -> dict:
        samples = list(self.infer_ms)
        seconds = 0.0
        if self.started_at is not None and self.last_at is not None:
            seconds = max(0.0, self.last_at - self.started_at)
        cloud_per_minute = (self.frames_sent_cloud / seconds * 60.0) if seconds > 0 else 0.0
        gaps = self.gaps()
        return {
            "model_version": self.model_version,
            "frames_in": self.frames_in,
            "frames_sent_cloud": self.frames_sent_cloud,
            "cloud_calls": self.cloud_calls,
            "suppressed": self.suppressed,
            "triggers": dict(sorted(self.triggers.items())),
            "p50_infer_ms": _percentile(samples, 0.5),
            "p95_infer_ms": _percentile(samples, 0.95),
            "mean_infer_ms": round(mean(samples), 1) if samples else 0.0,
            "edge_fps": round(self.frames_in / seconds, 3) if seconds > 0 else 0.0,
            "window_seconds": round(seconds, 1),
            "cloud_frames_per_minute": round(cloud_per_minute, 2),
            # 「云端多久没听到我们」比「上云多少次」更能说明链路是否还活着
            "max_send_gap_seconds": max(gaps) if gaps else 0.0,
            "send_gaps": gaps,
            "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        }


#: 端侧进程最近一次上报。后端 GET /metrics/edge 读它，POST /metrics/edge 写它。
LATEST: dict = {}


def ingest(snapshot: dict) -> dict:
    """接收端侧上报。只做形状校验，不编造缺的字段。"""
    required = ("frames_in", "frames_sent_cloud", "p50_infer_ms", "p95_infer_ms", "edge_fps", "model_version")
    missing = [key for key in required if key not in snapshot]
    if missing:
        raise ValueError(f"缺少字段：{', '.join(missing)}")
    payload = {
        "available": True,
        "received_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        **{key: snapshot[key] for key in required},
        "cloud_calls": snapshot.get("cloud_calls", snapshot.get("frames_sent_cloud", 0)),
        "suppressed": snapshot.get("suppressed", 0),
        "triggers": snapshot.get("triggers", {}),
        "window_seconds": snapshot.get("window_seconds", 0),
        "cloud_frames_per_minute": snapshot.get("cloud_frames_per_minute", 0),
        # 「云端最长静默」是这一层最该被看见的数字，漏掉它前端就只剩一个 ———
        "max_send_gap_seconds": snapshot.get("max_send_gap_seconds", 0),
    }
    LATEST.clear()
    LATEST.update(payload)
    return payload


def latest() -> dict:
    """没收到上报时如实说没有，不返回一堆 0 冒充"跑得很好"。"""
    if not LATEST:
        return {
            "available": False,
            "notice": "端侧循环还没有上报。启动 scripts/run_edge_loop.py 后这里才会有数字。",
        }
    return dict(LATEST)


def reset() -> None:
    """清空端侧上报。演示重置时要调 —— 否则上一场的数字会挂在新一场的首页上。"""
    LATEST.clear()
