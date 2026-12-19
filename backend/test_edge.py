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


class HeartbeatGuarantee(unittest.TestCase):
    """预算不能把云端静默掉。实测出现过 53 秒静默（心跳 30 秒的承诺被打破）。"""

    policy = eg.TriggerPolicy(frame_diff=5.0, low_confidence=0.0, heartbeat=30.0,
                              heartbeat_grace=45.0, max_per_minute=2)

    def test_heartbeat_suppressed_before_grace(self):
        gate = eg.EdgeGate(self.policy)
        gate.consider(observation(0.0, frame_diff=50.0))
        gate.consider(observation(10.0, frame_diff=50.0))
        # 预算已满（2 次/分钟）；t=40 距上次上云 30 秒，心跳该尝试但被压掉
        decision = gate.consider(observation(40.0))
        self.assertFalse(decision.send)
        self.assertEqual(decision.suppressed, "heartbeat")

    def test_heartbeat_forces_through_after_grace(self):
        gate = eg.EdgeGate(self.policy)
        gate.consider(observation(0.0, frame_diff=50.0))
        gate.consider(observation(10.0, frame_diff=50.0))
        # t=56 距上次上云 46 秒，超过 grace，必须真的发出去
        decision = gate.consider(observation(56.0))
        self.assertTrue(decision.send, "静默 46 秒必须真的发出去")
        self.assertEqual(decision.reason, "heartbeat")
        self.assertTrue(decision.forced)
        self.assertEqual(gate.silence_overrides, 1)

    def test_motion_frame_also_breaks_silence(self):
        """静默末尾那一帧常常正好是 motion —— 它不能把静默保证顶掉。"""
        gate = eg.EdgeGate(self.policy)
        gate.consider(observation(0.0, frame_diff=50.0))
        gate.consider(observation(10.0, frame_diff=50.0))
        decision = gate.consider(observation(56.0, frame_diff=50.0))
        self.assertTrue(decision.send)
        self.assertEqual(decision.reason, "motion")
        self.assertTrue(decision.forced)
        self.assertEqual(gate.silence_overrides, 1)

    def test_grace_does_not_override_for_non_heartbeat_before_grace(self):
        gate = eg.EdgeGate(self.policy)
        gate.consider(observation(0.0, frame_diff=50.0))
        gate.consider(observation(10.0, frame_diff=50.0))
        # 预算满且还没静默够久：运动触发照样被压掉，越权只留给静默与危险区
        decision = gate.consider(observation(20.0, frame_diff=50.0))
        self.assertFalse(decision.send)
        self.assertEqual(decision.suppressed, "motion")
        self.assertEqual(gate.silence_overrides, 0)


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
                    "p95_infer_ms", "edge_fps", "model_version", "triggers",
                    "max_send_gap_seconds"):
            self.assertIn(key, snapshot)

    def test_send_gaps_record_silent_stretches(self):
        """「云端多久没听到我们」比「上云多少次」更能说明链路是否还活着。"""
        metrics = eg.EdgeMetrics(model_version="v")
        gate = eg.EdgeGate(eg.TriggerPolicy(frame_diff=1.0, low_confidence=0.0,
                                            heartbeat=1000.0, max_per_minute=100))
        # 0、1 秒各送一次，然后安静到 40 秒再送一次
        for at, difference in ((0.0, 9.0), (1.0, 9.0), (40.0, 9.0)):
            obs = observation(at, frame_diff=difference)
            metrics.observe(obs, gate.consider(obs), infer_ms=5.0)
        snapshot = metrics.snapshot()
        self.assertEqual(snapshot["send_gaps"], [0.0, 1.0, 39.0])
        self.assertAlmostEqual(snapshot["max_send_gap_seconds"], 39.0)

    def test_send_gaps_empty_when_nothing_sent(self):
        # 没有任何观测时不该编造间隔。注意首帧本身会走心跳发一次（建立云端基线），
        # 所以"一帧都没送"只可能发生在还没开始跑的时候。
        self.assertEqual(eg.EdgeMetrics().gaps(), [])
        self.assertEqual(eg.EdgeMetrics().snapshot()["max_send_gap_seconds"], 0.0)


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

    def test_ingest_keeps_the_silence_metric(self):
        """「云端最长静默」必须透传。漏掉它前端只会显示一个 ———，等于白测。"""
        eg.LATEST.clear()
        eg.ingest({
            "frames_in": 10, "frames_sent_cloud": 2, "p50_infer_ms": 18.0,
            "p95_infer_ms": 31.0, "edge_fps": 2.0, "model_version": "m1",
            "max_send_gap_seconds": 45.2,
        })
        self.assertEqual(eg.latest()["max_send_gap_seconds"], 45.2)

    def test_latest_without_data_is_honest(self):
        eg.LATEST.clear()
        state = eg.latest()
        self.assertFalse(state["available"])
        self.assertIn("画面分析", state["notice"])
        self.assertNotIn("scripts", state["notice"])

    def test_reset_clears_previous_run(self):
        """演示重置后不能还挂着上一场的数字。"""
        eg.LATEST.clear()
        eg.ingest({
            "frames_in": 10, "frames_sent_cloud": 2, "p50_infer_ms": 18.0,
            "p95_infer_ms": 31.0, "edge_fps": 2.0, "model_version": "m1",
        })
        self.assertTrue(eg.latest()["available"])
        eg.reset()
        self.assertFalse(eg.latest()["available"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
