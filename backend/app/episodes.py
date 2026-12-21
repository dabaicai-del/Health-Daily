"""行为 episode：把逐帧判定收敛成有起止时间的「一段行为」。

## 为什么要有这一层

单帧判定回答不了这几组问题，而它们恰恰是产品最在意的：

- 「抓挠」和「舔毛」：单帧姿态几乎一样，区别在**重复周期**；
- 「进食十秒」和「路过食盆」：单帧都有口鼻靠近容器，区别在**持续时长**；
- 「靠近危险区两秒」和「路过」：单帧都在框里，区别在**区域占用时长**；
- 「呕吐」和「低头干呕」：单帧都是低姿态，区别在**短时高置信 + 之后的状态**。

所以事件不能以帧为单位上报。本模块把「逐帧置信度」变成 `BehaviorEpisode`：
有起止时间、有峰值置信度、有证据帧、有触发原因。八类行为各配一套进入/退出阈值、
最短持续、冷却时间与断档容忍 —— 同一套参数套到八类上必然错判。

## 三条设计纪律

1. **迟滞（hysteresis）**：进入阈值高于退出阈值。只有高于退出才算中断，避免置信度在阈值
   附近抖动把一段行为切碎。
2. **断档容忍（max_gap）**：短于 `max_gap` 的漏检不算中断（遮挡、转身、短暂出画都很常见），
   超过才关闭这一段。
3. **冷却（cooldown）**：一段关闭后，同类行为在 `cooldown` 秒内不再开新段。否则一次真实的
   持续行为会被上报成十几次，主人在通知栏里看到的就是刷屏。

## 只依赖标准库

后端可以直接 import，脚本也可以单独跑。`test_episodes.py` 覆盖状态机的每一条规则。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

# ---------------------------------------------------------------- 数据结构


@dataclass(frozen=True)
class RawPrediction:
    """一帧的判定结果。`at` 为秒（相对片段起点或绝对时间，同一批次内必须统一）。"""

    at: float
    code: str
    confidence: float
    frame_ref: str = ""

    @property
    def usable(self) -> bool:
        """证据不足（unknown）不参与任何行为的状态推进。"""
        return self.code != "unknown"


@dataclass(frozen=True)
class BehaviorEpisode:
    """一段行为。字段与 `docs/behavior-episode.md` 的表一一对应。"""

    behavior: str
    start: float
    end: float
    confidence: float
    evidence_frames: tuple[str, ...]
    trigger: str
    source: str = "camera"

    @property
    def duration(self) -> float:
        return round(self.end - self.start, 3)

    def as_dict(self) -> dict:
        return {
            "behavior": self.behavior,
            "start": round(self.start, 3),
            "end": round(self.end, 3),
            "duration": self.duration,
            "confidence": round(self.confidence, 4),
            "evidence_frames": list(self.evidence_frames),
            "trigger": self.trigger,
            "source": self.source,
        }


@dataclass(frozen=True)
class Rule:
    """一类行为的时序规则。

    `enter` / `exit` 是迟滞对；`min_duration` 是开段下限；`max_duration` 只对短时事件生效
    （呕吐不该持续五分钟）；`max_gap` 是断档容忍；`cooldown` 是同类冷却。
    `kind` 决定触发原因的措辞，也决定要不要区域重叠。
    """

    enter: float
    exit: float
    min_duration: float
    cooldown: float
    max_gap: float
    kind: str = "sustained"          # sustained | burst | zone
    max_duration: float | None = None
    min_overlap: float = 0.0         # kind == 'zone' 时要求的最小重叠比

    def __post_init__(self) -> None:
        if self.exit > self.enter:
            raise ValueError(f"退出阈值不能高于进入阈值：exit={self.exit} enter={self.enter}")
        if self.min_duration < 0 or self.max_gap < 0 or self.cooldown < 0:
            raise ValueError("min_duration / max_gap / cooldown 不能为负")
        if self.kind not in ("sustained", "burst", "zone"):
            raise ValueError(f"未知的 kind：{self.kind}")


#: 八类行为各自的时序规则。数值是**起始默认值**，不是调优结果；
#: 域内集到位后按 `docs/behavior-episode.md` 的方法重标定，改这里要同步改文档。
EPISODE_RULES: dict[str, Rule] = {
    # 进食/饮水：口鼻对着容器持续几秒才算，路过不算
    "eating": Rule(enter=0.60, exit=0.40, min_duration=3.0, cooldown=30.0, max_gap=2.0),
    "drinking": Rule(enter=0.60, exit=0.40, min_duration=3.0, cooldown=30.0, max_gap=2.0),
    # 活动中：位移类，两秒足够，冷却放长避免一天几十条
    "active": Rule(enter=0.55, exit=0.35, min_duration=2.0, cooldown=60.0, max_gap=3.0),
    # 活动减少：十分钟起步、半小时冷却。这是**时长事件**，不是一次判定
    "low_activity": Rule(enter=0.70, exit=0.50, min_duration=600.0, cooldown=1800.0, max_gap=60.0),
    # 挠抓：重复动作，两秒起，五分钟冷却（挠抓是持续性的，不该每分钟报一次）
    "scratching": Rule(enter=0.60, exit=0.40, min_duration=2.0, cooldown=300.0, max_gap=1.5),
    # 靠近危险区：必须同时有区域重叠，且持续两秒
    "near_hazard": Rule(enter=0.70, exit=0.45, min_duration=2.0, cooldown=120.0, max_gap=1.0,
                        kind="zone", min_overlap=0.05),
    # 呕吐：短时高置信事件，不要求持续，但超过四秒就不是呕吐了
    "vomiting": Rule(enter=0.75, exit=0.50, min_duration=0.0, cooldown=600.0, max_gap=1.0,
                     kind="burst", max_duration=4.0),
    # unknown 永不开段：证据不足不是一种行为
    "unknown": Rule(enter=1.01, exit=0.51, min_duration=0.0, cooldown=0.0, max_gap=0.0),
}


# ---------------------------------------------------------------- 状态机


@dataclass
class _Open:
    start: float
    last_seen: float
    peak: float
    frames: list[str] = field(default_factory=list)


class EpisodeBuilder:
    """逐帧喂入，输出 BehaviorEpisode 列表。线程不安全，一个实例对应一路画面。"""

    def __init__(
        self,
        rules: dict[str, Rule] | None = None,
        source: str = "camera",
        *,
        max_evidence_frames: int = 8,
    ) -> None:
        self.rules = dict(rules or EPISODE_RULES)
        self.source = source
        self.max_evidence_frames = max_evidence_frames
        self._open: dict[str, _Open] = {}
        self._cool: dict[str, float] = {}
        self.episodes: list[BehaviorEpisode] = []

    # -- 内部 ---------------------------------------------------------

    def _close(self, code: str, end: float) -> BehaviorEpisode | None:
        rule = self.rules[code]
        state = self._open.pop(code, None)
        if state is None:
            return None
        duration = end - state.start
        # 没达到最短持续：这不是一次上报，不进入冷却 —— 否则行为刚开始就被
        # 一段噪声"占掉"冷却时间，接下来几秒的真事件会被整段吞掉。
        if duration + 1e-9 < rule.min_duration:
            return None
        if rule.max_duration is not None and duration > rule.max_duration:
            # 超过上限说明这一段里混了别的东西。宁可漏报一次，也不要把「长时间低姿态」
            # 当成一次呕吐上报；但要进冷却，避免同一段反复触发。
            self._cool[code] = end + rule.cooldown
            return None
        self._cool[code] = end + rule.cooldown
        trigger = {
            "sustained": f"持续 {duration:.1f} 秒高于进入阈值",
            "burst": f"短时高置信（{duration:.1f} 秒）",
            "zone": f"区域重叠且持续 {duration:.1f} 秒",
        }.get(rule.kind, "sustained")
        episode = BehaviorEpisode(
            behavior=code,
            start=state.start,
            end=end,
            confidence=state.peak,
            evidence_frames=tuple(state.frames[-self.max_evidence_frames:]),
            trigger=trigger,
            source=self.source,
        )
        self.episodes.append(episode)
        return episode

    # -- 对外 ---------------------------------------------------------

    def feed(self, prediction: RawPrediction, overlap: float | None = None) -> list[BehaviorEpisode]:
        """喂一帧。返回本次**新闭合**的 episode（可能为空）。"""
        closed: list[BehaviorEpisode] = []
        code = prediction.code if prediction.usable else ""
        rule = self.rules.get(code) if code else None

        # 1) 先处理所有已开段：先看是否已断档超时，再看本帧是否支持它。
        # 断档检查必须先于 supports：否则两次相隔一分钟的 active 会被当成
        # 同一段持续 active，把两次采样之间的空白时间也算进持续时间。
        for open_code in list(self._open):
            open_rule = self.rules[open_code]
            state = self._open[open_code]
            if prediction.at - state.last_seen > open_rule.max_gap + 1e-9:
                done = self._close(open_code, state.last_seen)
                if done:
                    closed.append(done)
                continue
            supports = (
                open_code == code
                and prediction.confidence >= open_rule.exit
                and (open_rule.kind != "zone" or (overlap is not None and overlap >= open_rule.min_overlap))
            )
            if supports:
                state.last_seen = prediction.at
                state.peak = max(state.peak, prediction.confidence)
                if prediction.frame_ref:
                    state.frames.append(prediction.frame_ref)
                continue

        # 2) 再看能不能开新段
        if rule is None or not code or rule.kind == "burst" and code in self._open:
            return closed
        if prediction.confidence < rule.enter:
            return closed
        if rule.kind == "zone" and (overlap is None or overlap < rule.min_overlap):
            return closed
        if prediction.at < self._cool.get(code, float("-inf")):
            return closed
        if code in self._open:
            return closed

        self._open[code] = _Open(
            start=prediction.at,
            last_seen=prediction.at,
            peak=prediction.confidence,
            frames=[prediction.frame_ref] if prediction.frame_ref else [],
        )
        return closed

    def flush(self) -> list[BehaviorEpisode]:
        """收尾：把还开着的段闭合。流结束时必须调用。

        段尾一律取**最后一次真正见到该行为的时间**，不取流结束时间 —— 否则
        「最后半秒置信度掉到退出阈值以下」也会被算进持续时长，把短事件撑长。
        """
        closed: list[BehaviorEpisode] = []
        for code in list(self._open):
            done = self._close(code, self._open[code].last_seen)
            if done:
                closed.append(done)
        return closed


def build_from_series(
    predictions: Iterable[RawPrediction],
    *,
    rules: dict[str, Rule] | None = None,
    source: str = "camera",
    overlaps: Iterable[float | None] | None = None,
) -> list[BehaviorEpisode]:
    """把一串逐帧判定跑成 episode 列表。`predictions` 需按时间升序。"""
    builder = EpisodeBuilder(rules, source)
    overlap_list = list(overlaps) if overlaps is not None else None
    for index, prediction in enumerate(predictions):
        builder.feed(prediction, overlap_list[index] if overlap_list else None)
    builder.flush()
    return builder.episodes


# ---------------------------------------------------------------- IoU 跟踪


@dataclass(frozen=True)
class Box:
    """归一化坐标 [0,1]，左上右下。归一化是为了不同分辨率共用一个跟踪器。"""

    x1: float
    y1: float
    x2: float
    y2: float

    @property
    def area(self) -> float:
        return max(0.0, self.x2 - self.x1) * max(0.0, self.y2 - self.y1)


def iou(a: Box, b: Box) -> float:
    """交并比。两个框都退化（面积为 0）时返回 0，不做除零。"""
    inter_w = max(0.0, min(a.x2, b.x2) - max(a.x1, b.x1))
    inter_h = max(0.0, min(a.y2, b.y2) - max(a.y1, b.y1))
    inter = inter_w * inter_h
    union = a.area + b.area - inter
    return inter / union if union > 0 else 0.0


def overlap_with_zone(box: Box, zone: Box) -> float:
    """框与危险区域的重叠比：交集 / 框面积。用框面积做分母（不是并集），
    因为"宠物有多少身体进了危险区"是主人关心的问题。"""
    inter_w = max(0.0, min(box.x2, zone.x2) - max(box.x1, zone.x1))
    inter_h = max(0.0, min(box.y2, zone.y2) - max(box.y1, zone.y1))
    inter = inter_w * inter_h
    return inter / box.area if box.area > 0 else 0.0


@dataclass
class Track:
    track_id: int
    box: Box
    first_seen: float
    last_seen: float
    hits: int = 1


class IouTracker:
    """最小 IoU 跟踪器：单宠物场景够用。

    没有检测器就没有框，`evaluate_behaviors` 也不会凭空造框 —— 这个跟踪器的输入
    只能来自真实检测（P3 接 YOLOv8n）或人工标定。它的单测用合成序列把匹配与断档
    逻辑固定住，避免以后接上检测器时才发现重匹配是坏的。
    """

    def __init__(self, threshold: float = 0.3, max_age: float = 2.0) -> None:
        if not 0 < threshold <= 1:
            raise ValueError("threshold 必须在 (0,1] 内")
        self.threshold = threshold
        self.max_age = max_age
        self._tracks: dict[int, Track] = {}
        self._next_id = 1

    @property
    def tracks(self) -> list[Track]:
        return sorted(self._tracks.values(), key=lambda track: track.track_id)

    def update(self, boxes: list[Box], at: float) -> list[Track]:
        """喂一帧的检测框，返回本帧激活的轨迹。贪心匹配：IoU 最高的一对先配。"""
        unmatched_existing = dict(self._tracks)
        matched: dict[int, Track] = {}
        pairs: list[tuple[float, int, int]] = []
        for track_id, track in unmatched_existing.items():
            for index, box in enumerate(boxes):
                score = iou(track.box, box)
                if score >= self.threshold:
                    pairs.append((score, track_id, index))
        pairs.sort(reverse=True)
        used_boxes: set[int] = set()
        for score, track_id, index in pairs:
            if track_id in matched or index in used_boxes:
                continue
            track = unmatched_existing[track_id]
            track.box = boxes[index]
            track.last_seen = at
            track.hits += 1
            matched[track_id] = track
            used_boxes.add(index)

        for track_id, track in unmatched_existing.items():
            if track_id in matched:
                continue
            if at - track.last_seen > self.max_age:
                self._tracks.pop(track_id, None)
            else:
                matched[track_id] = track

        for index, box in enumerate(boxes):
            if index in used_boxes:
                continue
            track = Track(track_id=self._next_id, box=box, first_seen=at, last_seen=at)
            self._next_id += 1
            matched[track.track_id] = track

        self._tracks = matched
        return self.tracks

    def zone_seconds(self, zone: Box, dt: float, min_overlap: float = 0.05) -> float:
        """本帧有没有轨迹落在危险区里；有就返回这一帧可计入的时长（秒），否则 0。"""
        for track in self._tracks.values():
            if overlap_with_zone(track.box, zone) >= min_overlap:
                return max(0.0, dt)
        return 0.0
