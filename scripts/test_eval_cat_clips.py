"""批量评估脚本的单测。跑法：python scripts/test_eval_cat_clips.py

用假数据验两件事：
1. `classify` 与后端门控同口径（无猫 / 无容器 / 实验类别 / 可提交）；
2. `simulate_submits` 真的复现边车状态机（同行为不重复提交、被拒后容器出现才重试）——
   帧级 post 计数是上界，不能拿来当"会建事件"。
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from eval_cat_clips import classify, simulate_submits  # noqa: E402

THRESHOLD = 0.7


class Classify(unittest.TestCase):
    def test_no_cat_is_no_animal(self):
        self.assertEqual(classify("eating", 0.9, False, True, THRESHOLD), "no_animal")

    def test_eating_low_confidence_without_container(self):
        self.assertEqual(classify("eating", 0.6, True, False, THRESHOLD), "no_container")

    def test_eating_high_confidence_without_container_passes(self):
        self.assertEqual(classify("eating", 0.8, True, False, THRESHOLD), "post")

    def test_eating_with_container_passes(self):
        self.assertEqual(classify("eating", 0.5, True, True, THRESHOLD), "post")

    def test_active_always_passes(self):
        self.assertEqual(classify("active", 0.1, True, False, THRESHOLD), "post")

    def test_grooming_is_experimental_only(self):
        self.assertEqual(classify("grooming", 0.95, True, False, THRESHOLD), "experimental")


class StateMachine(unittest.TestCase):
    def test_same_behavior_does_not_resubmit(self):
        frames = [
            ("eating", 0.9, True, True),
            ("eating", 0.9, True, True),
            ("eating", 0.9, True, True),
        ]
        self.assertEqual(simulate_submits(frames, THRESHOLD), 1)

    def test_rejected_then_container_retries_once(self):
        frames = [
            ("eating", 0.6, True, False),   # 被拒（no_container）
            ("eating", 0.6, True, False),   # 仍无容器，不重试
            ("eating", 0.6, True, True),    # 出现容器 → 重试一次
            ("eating", 0.6, True, True),    # 已提交过，不再重复
        ]
        self.assertEqual(simulate_submits(frames, THRESHOLD), 1)

    def test_grooming_sequence_never_posts(self):
        # 与验收时舔毛片同构：低置信被拒，后面一帧高置信但同行为持续 → 不提交
        frames = [
            ("eating", 0.61, True, False),
            ("eating", 0.69, True, False),
            ("eating", 0.72, True, False),
        ]
        self.assertEqual(simulate_submits(frames, THRESHOLD), 0)

    def test_no_cat_never_posts(self):
        frames = [("active", 0.9, False, True), ("eating", 0.9, False, True)]
        self.assertEqual(simulate_submits(frames, THRESHOLD), 0)

    def test_no_cat_does_not_hide_following_real_cat_behavior(self):
        frames = [
            ("active", 0.9, False, False),
            ("active", 0.9, True, False),
            ("active", 0.9, True, False),
        ]
        self.assertEqual(simulate_submits(frames, THRESHOLD), 1)

    def test_eating_example_with_bowl_is_documented_as_verified(self):
        documentation = (Path(__file__).resolve().parent.parent / "docs" / "cat-retrain.md").read_text(encoding="utf-8")
        self.assertIn("coverr-a-cat-eats-food-from-the-bowl-695", documentation)
        self.assertIn("ev_5003", documentation)
        self.assertIn("恰好 2 条", documentation)

    def test_behavior_switch_allows_new_submit(self):
        frames = [
            ("active", 0.9, True, False),
            ("active", 0.9, True, False),
            ("eating", 0.9, True, True),
            ("active", 0.9, True, False),
        ]
        self.assertEqual(simulate_submits(frames, THRESHOLD), 3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
