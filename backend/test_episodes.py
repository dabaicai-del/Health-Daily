"""episode 状态机与 IoU 跟踪器的单测。

跑法：`python backend/test_episodes.py`（不需要 torch / 相机 / 数据集）

这些测试固定的是**时序语义**：迟滞、断档容忍、最短持续、冷却、短时事件上限。
它们比指标更重要 —— 指标随数据变，语义一旦写错，产品会在真实场景里静默错报。
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app import episodes as ep  # noqa: E402


def series(code: str, confidence: float, start: float, end: float, step: float = 0.5,
           prefix: str = "f") -> list[ep.RawPrediction]:
    """按固定步长造一串同码判定（含首尾）。"""
    out = []
    index = 0
    at = start
    while at <= end + 1e-9:
        out.append(ep.RawPrediction(round(at, 3), code, confidence, f"{prefix}{index}"))
        index += 1
        at += step
    return out


def run(predictions, *, rules=None, overlaps=None):
    return ep.build_from_series(predictions, rules=rules, overlaps=overlaps)


class RuleValidation(unittest.TestCase):
    def test_exit_above_enter_rejected(self):
        with self.assertRaises(ValueError):
            ep.Rule(enter=0.5, exit=0.7, min_duration=1, cooldown=0, max_gap=1)

    def test_negative_parameters_rejected(self):
        with self.assertRaises(ValueError):
            ep.Rule(enter=0.6, exit=0.4, min_duration=-1, cooldown=0, max_gap=1)

    def test_unknown_kind_rejected(self):
        with self.assertRaises(ValueError):
            ep.Rule(enter=0.6, exit=0.4, min_duration=1, cooldown=0, max_gap=1, kind="weird")

    def test_all_eight_codes_have_rules(self):
        for code in ("drinking", "eating", "active", "low_activity",
                     "scratching", "near_hazard", "vomiting", "unknown"):
            self.assertIn(code, ep.EPISODE_RULES)


class Sustained(unittest.TestCase):
    def test_short_behavior_produces_nothing(self):
        self.assertEqual(run(series("eating", 0.8, 0.0, 2.0)), [])

    def test_long_enough_behavior_produces_one_episode(self):
        result = run(series("eating", 0.8, 0.0, 4.0))
        self.assertEqual(len(result), 1)
        episode = result[0]
        self.assertEqual(episode.behavior, "eating")
        self.assertAlmostEqual(episode.start, 0.0)
        self.assertAlmostEqual(episode.end, 4.0)
        self.assertAlmostEqual(episode.confidence, 0.8, places=4)
        self.assertIn("持续", episode.trigger)

    def test_hysteresis_keeps_one_episode_across_dip(self):
        """置信度掉到退出阈值以上、进入阈值以下，不该把一段行为切碎。"""
        predictions = series("eating", 0.8, 0.0, 2.0) + series("eating", 0.45, 2.5, 4.0, prefix="d")
        result = run(predictions)
        self.assertEqual(len(result), 1)
        self.assertAlmostEqual(result[0].end, 4.0)

    def test_confidence_below_exit_does_not_extend(self):
        predictions = series("eating", 0.8, 0.0, 3.0) + series("eating", 0.30, 3.5, 3.5, prefix="d")
        result = run(predictions)
        # 0.30 低于退出阈值，不刷新 last_seen；flush 按最后见到的时间收尾
        self.assertEqual(len(result), 1)
        self.assertAlmostEqual(result[0].end, 3.0)

    def test_gap_within_tolerance_merges(self):
        predictions = series("eating", 0.8, 0.0, 2.0) + series("eating", 0.8, 3.5, 5.0, prefix="g")
        result = run(predictions)
        self.assertEqual(len(result), 1)
        self.assertAlmostEqual(result[0].end, 5.0)

    def test_gap_beyond_tolerance_does_not_bridge_same_behavior(self):
        rules = {"eating": ep.Rule(enter=0.6, exit=0.4, min_duration=0.5, cooldown=0.0, max_gap=1.0)}
        predictions = [
            ep.RawPrediction(0.0, "eating", 0.9, "old"),
            ep.RawPrediction(2.0, "eating", 0.9, "new-1"),
            ep.RawPrediction(2.6, "eating", 0.9, "new-2"),
        ]
        result = run(predictions, rules=rules)
        # 0→2 秒已断档，不能把空白时间算成持续进食；第二段从 2 秒重新开。
        self.assertEqual(len(result), 1)
        self.assertAlmostEqual(result[0].start, 2.0)
        self.assertAlmostEqual(result[0].end, 2.6)

    def test_unknown_frames_never_open(self):
        self.assertEqual(run(series("unknown", 0.99, 0.0, 10.0)), [])

    def test_flush_emits_open_episode(self):
        builder = ep.EpisodeBuilder()
        for prediction in series("active", 0.9, 0.0, 3.0):
            builder.feed(prediction)
        self.assertEqual(builder.episodes, [])
        closed = builder.flush()
        self.assertEqual(len(closed), 1)
        self.assertEqual(closed[0].behavior, "active")

    def test_evidence_frames_are_capped(self):
        predictions = series("eating", 0.9, 0.0, 20.0, step=1.0)
        builder = ep.EpisodeBuilder(max_evidence_frames=8)
        for prediction in predictions:
            builder.feed(prediction)
        builder.flush()
        self.assertEqual(len(builder.episodes), 1)
        self.assertEqual(len(builder.episodes[0].evidence_frames), 8)


class Cooldown(unittest.TestCase):
    def test_reopen_blocked_inside_cooldown(self):
        rules = {"eating": ep.Rule(enter=0.6, exit=0.4, min_duration=0.5, cooldown=5.0, max_gap=0.5)}
        predictions = (series("eating", 0.9, 0.0, 1.0)
                       + series("unknown", 0.1, 1.6, 1.6, prefix="n")
                       + series("eating", 0.9, 2.0, 4.0, prefix="r"))
        result = run(predictions, rules=rules)
        # 第二段落在冷却期（1.0 + 5.0）内，不能开新段
        self.assertEqual(len(result), 1)

    def test_reopen_allowed_after_cooldown(self):
        rules = {"eating": ep.Rule(enter=0.6, exit=0.4, min_duration=0.5, cooldown=0.5, max_gap=0.5)}
        predictions = (series("eating", 0.9, 0.0, 1.0)
                       + series("unknown", 0.1, 1.6, 2.6, prefix="n")
                       + series("eating", 0.9, 3.0, 4.0, prefix="r"))
        result = run(predictions, rules=rules)
        self.assertEqual(len(result), 2)

    def test_failed_min_duration_does_not_consume_cooldown(self):
        """一段没达到最短持续的噪声不该把冷却时间占掉，否则紧接着的真事件会被吞。"""
        rules = {"eating": ep.Rule(enter=0.6, exit=0.4, min_duration=1.0, cooldown=100.0, max_gap=0.5)}
        predictions = (series("eating", 0.9, 0.0, 0.5)
                       + series("unknown", 0.1, 1.5, 1.5, prefix="n")
                       + series("eating", 0.9, 2.0, 3.0, prefix="r"))
        result = run(predictions, rules=rules)
        self.assertEqual(len(result), 1)
        self.assertAlmostEqual(result[0].start, 2.0)


class Burst(unittest.TestCase):
    def test_single_frame_burst_emits(self):
        predictions = [ep.RawPrediction(0.0, "vomiting", 0.9, "f0")]
        result = run(predictions)
        self.assertEqual(len(result), 1)
        self.assertAlmostEqual(result[0].duration, 0.0)
        self.assertIn("短时", result[0].trigger)

    def test_too_long_is_discarded_and_cooled(self):
        predictions = series("vomiting", 0.9, 0.0, 10.0, step=1.0)
        builder = ep.EpisodeBuilder()
        for prediction in predictions:
            builder.feed(prediction)
        builder.flush()
        self.assertEqual(builder.episodes, [])
        # 冷却已生效：紧接着的一帧高置信也不该开新段
        builder.feed(ep.RawPrediction(10.5, "vomiting", 0.95, "late"))
        self.assertEqual(builder.episodes, [])

    def test_low_confidence_never_opens(self):
        predictions = [ep.RawPrediction(0.0, "vomiting", 0.5, "f0")]
        self.assertEqual(run(predictions), [])


class Zone(unittest.TestCase):
    def test_zone_without_overlap_never_opens(self):
        predictions = series("near_hazard", 0.9, 0.0, 5.0)
        self.assertEqual(run(predictions), [])

    def test_zone_with_overlap_opens(self):
        predictions = series("near_hazard", 0.9, 0.0, 3.0)
        overlaps = [0.2] * len(predictions)
        result = run(predictions, overlaps=overlaps)
        self.assertEqual(len(result), 1)
        self.assertIn("区域重叠", result[0].trigger)

    def test_zero_overlap_blocks(self):
        predictions = series("near_hazard", 0.9, 0.0, 3.0)
        overlaps = [0.0] * len(predictions)
        self.assertEqual(run(predictions, overlaps=overlaps), [])


class EpisodeShape(unittest.TestCase):
    def test_as_dict_has_all_contract_fields(self):
        episode = run(series("eating", 0.8, 0.0, 4.0))[0]
        payload = episode.as_dict()
        for key in ("behavior", "start", "end", "duration", "confidence",
                    "evidence_frames", "trigger", "source"):
            self.assertIn(key, payload)
        self.assertEqual(payload["source"], "camera")
        self.assertIsInstance(payload["evidence_frames"], list)

    def test_episodes_are_ordered_and_positive(self):
        predictions = series("eating", 0.9, 0.0, 4.0) + series("active", 0.9, 10.0, 14.0, prefix="a")
        result = run(predictions)
        self.assertGreaterEqual(len(result), 1)
        for episode in result:
            self.assertLessEqual(episode.start, episode.end)


class Geometry(unittest.TestCase):
    def test_iou_identity_and_disjoint(self):
        a = ep.Box(0.1, 0.1, 0.3, 0.3)
        self.assertAlmostEqual(ep.iou(a, a), 1.0)
        self.assertAlmostEqual(ep.iou(a, ep.Box(0.9, 0.9, 1.0, 1.0)), 0.0)

    def test_iou_half_overlap(self):
        left = ep.Box(0.0, 0.0, 0.2, 0.2)
        right = ep.Box(0.1, 0.0, 0.3, 0.2)
        # 交集 0.1*0.2=0.02，并集 0.04+0.04-0.02=0.06
        self.assertAlmostEqual(ep.iou(left, right), 0.02 / 0.06, places=6)

    def test_degenerate_boxes_do_not_divide_by_zero(self):
        self.assertEqual(ep.iou(ep.Box(0.5, 0.5, 0.5, 0.5), ep.Box(0.5, 0.5, 0.5, 0.5)), 0.0)

    def test_zone_overlap_uses_box_area(self):
        zone = ep.Box(0.0, 0.0, 0.5, 0.5)
        inside = ep.Box(0.1, 0.1, 0.4, 0.4)
        self.assertAlmostEqual(ep.overlap_with_zone(inside, zone), 1.0)


class Tracker(unittest.TestCase):
    BOX = ep.Box(0.2, 0.2, 0.4, 0.4)

    def test_stable_id_across_frames(self):
        tracker = ep.IouTracker()
        for index in range(3):
            tracks = tracker.update([self.BOX], at=float(index))
        self.assertEqual(len(tracks), 1)
        self.assertEqual(tracks[0].track_id, 1)
        self.assertEqual(tracks[0].hits, 3)

    def test_new_box_gets_new_id(self):
        tracker = ep.IouTracker()
        tracker.update([self.BOX], at=0.0)
        tracks = tracker.update([ep.Box(0.8, 0.8, 0.95, 0.95)], at=0.5)
        self.assertEqual(len({track.track_id for track in tracks}), 2)

    def test_dropout_within_age_keeps_id(self):
        tracker = ep.IouTracker(max_age=2.0)
        tracker.update([self.BOX], at=0.0)
        tracker.update([], at=0.5)
        tracks = tracker.update([self.BOX], at=1.0)
        self.assertEqual(tracks[0].track_id, 1)

    def test_dropout_beyond_age_forgets(self):
        tracker = ep.IouTracker(max_age=1.0)
        tracker.update([self.BOX], at=0.0)
        tracker.update([], at=5.0)
        tracks = tracker.update([self.BOX], at=5.5)
        self.assertNotEqual(tracks[0].track_id, 1)

    def test_zero_boxes_are_tolerated(self):
        tracker = ep.IouTracker()
        self.assertEqual(tracker.update([], at=0.0), [])

    def test_zone_seconds_reports_presence(self):
        tracker = ep.IouTracker()
        tracker.update([self.BOX], at=0.0)
        zone = ep.Box(0.0, 0.0, 0.5, 0.5)
        self.assertAlmostEqual(tracker.zone_seconds(zone, dt=0.5), 0.5)
        self.assertAlmostEqual(tracker.zone_seconds(ep.Box(0.9, 0.9, 1.0, 1.0), dt=0.5), 0.0)

    def test_threshold_must_be_a_fraction(self):
        with self.assertRaises(ValueError):
            ep.IouTracker(threshold=0.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
