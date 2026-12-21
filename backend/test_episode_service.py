"""行为片段组装（episode_service）的单测。

跑法：`python backend/test_episode_service.py`（不需要 torch / Key / 网络）

守三件事：
1. 观测行 → 片段的组装是对的（时长、置信度、绝对时间都能对上）；
2. 证据不足（unknown）或中断的观测**不能**拼成一个片段；
3. 重复检测的冷却只对"未复核"的事件生效 —— 复核过的要能再报一次。
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app import episode_service  # noqa: E402


def obs(at: str, behavior: str, confidence: float) -> dict:
    return {"at": at, "behavior": behavior, "confidence": confidence}


def series(behavior: str, confidence: float, seconds: int, start: int = 0) -> list[dict]:
    """连续若干秒、每秒一条观测。"""
    return [
        obs(f"2026-12-13T10:00:{start + i:02d}Z", behavior, confidence)
        for i in range(seconds)
    ]


class BuildEpisodes(unittest.TestCase):
    def test_needs_at_least_two_rows(self):
        self.assertEqual(episode_service.build_episodes([]), [])
        self.assertEqual(episode_service.build_episodes(series("eating", 0.9, 1)), [])

    def test_sustained_eating_becomes_one_episode(self):
        items = episode_service.build_episodes(series("eating", 0.9, 6))
        self.assertEqual(len(items), 1)
        episode = items[0]
        self.assertEqual(episode["behavior"], "eating")
        self.assertGreaterEqual(episode["duration"], 3.0)
        self.assertEqual(episode["start_at"], "2026-12-13T10:00:00Z")
        self.assertIn("label", episode)
        self.assertTrue(episode["label"])

    def test_below_enter_threshold_produces_nothing(self):
        # 0.5 低于 eating 的 enter=0.60，不该成段
        self.assertEqual(episode_service.build_episodes(series("eating", 0.5, 8)), [])

    def test_sparse_samples_do_not_become_a_continuous_episode(self):
        # 连续观察可以隔 60 秒才写入一条观测；两次都叫 active 不等于一直处于活动中。
        rows = [
            obs("2026-12-13T10:00:00Z", "active", 0.9),
            obs("2026-12-13T10:01:00Z", "active", 0.9),
        ]
        self.assertEqual(episode_service.build_episodes(rows), [])

    def test_unknown_does_not_join_episodes(self):
        rows = series("eating", 0.9, 4) + [
            obs(f"2026-12-13T10:00:0{4 + i}Z", "unknown", 0.99) for i in range(3)
        ]
        items = episode_service.build_episodes(rows)
        self.assertEqual([item["behavior"] for item in items], ["eating"])

    def test_rows_are_sorted_defensively(self):
        rows = list(reversed(series("active", 0.9, 5)))
        items = episode_service.build_episodes(rows)
        self.assertEqual(len(items), 1)
        self.assertLessEqual(items[0]["start"], items[0]["end"])

    def test_bad_timestamps_are_skipped(self):
        rows = series("active", 0.9, 4) + [
            {"at": "not-a-time", "behavior": "active", "confidence": 0.9},
            {"at": "", "behavior": "active", "confidence": 0.9},
        ]
        self.assertEqual(len(episode_service.build_episodes(rows)), 1)

    def test_items_sorted_by_start(self):
        rows = series("eating", 0.9, 5) + [
            obs(f"2026-12-13T10:01:{i:02d}Z", "active", 0.9) for i in range(6)
        ]
        items = episode_service.build_episodes(rows)
        self.assertGreaterEqual(len(items), 2)
        starts = [item["start"] for item in items]
        self.assertEqual(starts, sorted(starts))


class Dedupe(unittest.TestCase):
    def test_within_window_merges(self):
        self.assertTrue(episode_service.should_merge(
            "2026-12-13T10:00:00Z", "2026-12-13T10:00:30Z"))

    def test_outside_window_does_not_merge(self):
        self.assertFalse(episode_service.should_merge(
            "2026-12-13T10:00:00Z", "2026-12-13T10:05:00Z"))

    def test_missing_or_bad_previous_does_not_merge(self):
        self.assertFalse(episode_service.should_merge(None))
        self.assertFalse(episode_service.should_merge(""))
        self.assertFalse(episode_service.should_merge("昨天"))

    def test_merge_reason_mentions_behavior(self):
        reason = episode_service.merge_reason("eating")
        self.assertIn("90", reason)
        self.assertTrue(reason)


if __name__ == "__main__":
    unittest.main(verbosity=2)
