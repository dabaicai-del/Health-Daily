"""端云协同判定层的单测。

跑法：`python backend/test_edge.py`（不需要 torch / 相机 / 云端 Key）

固定的是三件事：触发优先级、上云预算（含危险区越权）、以及融合判定与评测口径的一致性。
预算那条尤其重要：没有它，一个运动画面就能把云端调用打满，端侧常驻变成成本灾难。
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app import edge as eg  # noqa: E402


def observation(at, code="active", confidence=0.9, frame_diff=0.0, zone=None):
    return eg.FrameObservation(at=at, code=code, confidence=confidence,
                               frame_diff=frame_diff, zone_overlap=zone)


class TriggerPriority(unittest.TestCase):
    policy = eg.TriggerPolicy(frame_diff=5.0, low_confidence=0.55, heartbeat=30.0, max_per_minute=60)

    def gate(self):
        return eg.EdgeGate(self.policy)

    def test_motion_triggers(self):
        decision = self.gate().consider(observation(0.0, frame_diff=10.0))
        self.assertTrue(decision.send)
        self.assertEqual(decision.reason, "motion")

    def test_still_frame_does_not_trigger_before_heartbeat(self):
        gate = self.gate()
        gate.consider(observation(0.0))
        decision = gate.consider(observation(1.0, frame_diff=0.5))
        self.assertFalse(decision.send)

    def test_low_confidence_triggers(self):
        decision = self.gate().consider(observation(0.0, confidence=0.4))
        self.assertTrue(decision.send)
        self.assertEqual(decision.reason, "low_confidence")

    def test_state_switch_triggers(self):
        gate = self.gate()
        gate.consider(observation(0.0, code="active"))
        decision = gate.consider(observation(1.0, code="resting"))
        self.assertTrue(decision.send)
        self.assertEqual(decision.reason, "state_switch")

    def test_zone_beats_low_confidence(self):
        decision = self.gate().consider(observation(0.0, confidence=0.2, zone=0.3))
        self.assertEqual(decision.reason, "zone")

    def test_heartbeat_fires_after_interval(self):
        gate = self.gate()
        first = gate.consider(observation(0.0))
        self.assertEqual(first.reason, "heartbeat")
        self.assertFalse(gate.consider(observation(10.0)).send)
        self.assertEqual(gate.consider(observation(31.0)).reason, "heartbeat")

    def test_no_trigger_at_all_when_nothing_changes(self):
        gate = self.gate()
        gate.consider(observation(0.0))
        decisions = [gate.consider(observation(float(t))) for t in range(1, 29)]
        self.assertFalse(any(d.send for d in decisions))


class Budget(unittest.TestCase):
    policy = eg.TriggerPolicy(frame_diff=5.0, low_confidence=0.0, heartbeat=1000.0, max_per_minute=3)

    def test_budget_suppresses_extra_triggers(self):
        gate = eg.EdgeGate(self.policy)
        decisions = [gate.consider(observation(float(t), frame_diff=50.0)) for t in range(6)]
        self.assertEqual(sum(1 for d in decisions if d.send), 3)
        self.assertEqual(decisions[3].suppressed, "motion")
        self.assertEqual(gate.zone_overrides, 0)

    def test_zone_overrides_budget(self):
        gate = eg.EdgeGate(self.policy)
        for t in range(3):
            gate.consider(observation(float(t), frame_diff=50.0))
        decision = gate.consider(observation(3.0, zone=0.4))
        self.assertTrue(decision.send, "危险区事件不能被预算压掉")
        self.assertEqual(decision.reason, "zone")
        self.assertEqual(gate.zone_overrides, 1)

    def test_budget_window_slides(self):
        gate = eg.EdgeGate(self.policy)
        for t in range(3):
            gate.consider(observation(float(t), frame_diff=50.0))
        # 60 秒前的记录应该已经滑出窗口
        self.assertTrue(gate.consider(observation(61.0, frame_diff=50.0)).send)

    def test_zone_override_is_counted_not_hidden(self):
        gate = eg.EdgeGate(self.policy)
        for t in range(3):
            gate.consider(observation(float(t), frame_diff=50.0))
        gate.consider(observation(3.0, zone=0.4))
        gate.consider(observation(4.0, zone=0.4))
        self.assertEqual(gate.zone_overrides, 2)


class Fusion(unittest.TestCase):
    """与 scripts/eval_core.py 的 fuse() 同一张表。改语义要两边一起改。"""

    def test_high_confidence_edge_wins(self):
        decision = eg.fuse_decision("active", 0.95, "resting", 0.9)
        self.assertEqual((decision.code, decision.source), ("active", "edge"))

    def test_conflict_falls_back_to_cloud(self):
        decision = eg.fuse_decision("resting", 0.5, "active", 0.9)
        self.assertEqual(decision.code, "active")
        self.assertEqual(decision.source, "cloud")
        self.assertTrue(decision.conflict)

    def test_low_edge_and_abstaining_cloud_abstains(self):
        decision = eg.fuse_decision("active", 0.4, None, None)
        self.assertTrue(decision.abstained)
        self.assertEqual(decision.source, "abstain")

    def test_abstaining_edge_uses_cloud(self):
        decision = eg.fuse_decision("unknown", 0.0, "eating", 0.9)
        self.assertEqual((decision.code, decision.source), ("eating", "cloud"))

    def test_both_abstain(self):
        decision = eg.fuse_decision("unknown", 0.0, "unknown", 0.0)
        self.assertTrue(decision.abstained)

    def test_agreement_is_not_a_conflict(self):
        decision = eg.fuse_decision("active", 0.5, "active", 0.8)
        self.assertFalse(decision.conflict)
        self.assertEqual(decision.code, "active")


class Metrics(unittest.TestCase):
    def test_percentiles(self):
        self.assertEqual(eg._percentile([10, 20, 30, 40, 50], 0.5), 30.0)
        self.assertEqual(eg._percentile([10, 20, 30, 40, 50], 0.95), 48.0)
        self.assertEqual(eg._percentile([], 0.5), 0.0)
        self.assertEqual(eg._percentile([7.5], 0.95), 7.5)

    def test_snapshot_counts_only_sends(self):
        metrics = eg.EdgeMetrics(model_version="test-v1")
        gate = eg.EdgeGate(eg.TriggerPolicy(frame_diff=1.0, low_confidence=0.0,
                                            heartbeat=1000.0, max_per_minute=2))
        for at in range(4):
            obs = observation(float(at), frame_diff=9.0)
            metrics.observe(obs, gate.consider(obs), infer_ms=12.0)
        snapshot = metrics.snapshot()
        self.assertEqual(snapshot["frames_in"], 4)
        self.assertEqual(snapshot["frames_sent_cloud"], 2)
        self.assertEqual(snapshot["suppressed"], 2)
        self.assertEqual(snapshot["triggers"]["motion"], 2)
        self.assertEqual(snapshot["triggers"]["suppressed:motion"], 2)

    def test_fps_and_cloud_rate(self):
        metrics = eg.EdgeMetrics(model_version="test-v1")
        gate = eg.EdgeGate(eg.TriggerPolicy(frame_diff=1.0, low_confidence=0.0,
                                            heartbeat=1000.0, max_per_minute=100))
        for at in range(10):          # 0..9 秒，每帧都触发
            obs = observation(float(at), frame_diff=9.0)
            metrics.observe(obs, gate.consider(obs), infer_ms=20.0)
        snapshot = metrics.snapshot()
        self.assertAlmostEqual(snapshot["edge_fps"], 10 / 9, places=3)
        self.assertAlmostEqual(snapshot["cloud_frames_per_minute"], 10 / 9 * 60, places=1)

    def test_snapshot_has_required_keys(self):
        snapshot = eg.EdgeMetrics(model_version="v").snapshot()
        for key in ("frames_in", "frames_sent_cloud", "cloud_calls", "p50_infer_ms",
                    "p95_infer_ms", "edge_fps", "model_version", "triggers"):
            self.assertIn(key, snapshot)


class Ingest(unittest.TestCase):
    def tearDown(self):
        eg.LATEST.clear()

    def test_missing_fields_rejected(self):
        with self.assertRaises(ValueError):
            eg.ingest({"frames_in": 1})

    def test_ingest_then_read(self):
        eg.LATEST.clear()
        payload = eg.ingest({
            "frames_in": 100, "frames_sent_cloud": 7, "p50_infer_ms": 18.0,
            "p95_infer_ms": 31.0, "edge_fps": 2.0, "model_version": "m1",
        })
        self.assertTrue(payload["available"])
        self.assertEqual(eg.latest()["frames_sent_cloud"], 7)

    def test_latest_without_data_is_honest(self):
        eg.LATEST.clear()
        state = eg.latest()
        self.assertFalse(state["available"])
        self.assertIn("还没有上报", state["notice"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
