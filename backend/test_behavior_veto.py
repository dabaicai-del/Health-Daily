"""降级规则的单测。跑法：python backend/test_behavior_veto.py"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app import behavior_veto  # noqa: E402


class Downgrade(unittest.TestCase):
    def test_low_confidence_eating_without_container_is_downgraded(self):
        self.assertEqual(
            behavior_veto.downgrade("eating", 0.52, has_container=False),
            "none",
        )

    def test_container_keeps_eating(self):
        self.assertEqual(
            behavior_veto.downgrade("eating", 0.52, has_container=True),
            "eating",
        )

    def test_high_confidence_keeps_eating(self):
        self.assertEqual(
            behavior_veto.downgrade("eating", 0.93, has_container=False),
            "eating",
        )

    def test_boundary_is_inclusive_on_keep(self):
        threshold = behavior_veto.DOWNGRADE_BELOW
        self.assertEqual(
            behavior_veto.downgrade("eating", threshold, has_container=False), "eating")
        self.assertEqual(
            behavior_veto.downgrade("eating", threshold - 1e-6, has_container=False), "none")

    def test_other_behaviors_untouched(self):
        for behavior in ("active", "resting", "grooming", "none", "unknown"):
            self.assertEqual(
                behavior_veto.downgrade(behavior, 0.1, has_container=False), behavior)

    def test_custom_threshold(self):
        self.assertEqual(
            behavior_veto.downgrade("eating", 0.75, has_container=False, threshold=0.8), "none")
        self.assertEqual(
            behavior_veto.downgrade("eating", 0.75, has_container=False, threshold=0.6), "eating")


class Describe(unittest.TestCase):
    def test_describe_carries_evidence_and_fallback(self):
        payload = behavior_veto.describe()
        text = str(payload)
        self.assertIn("0.7", text)
        self.assertIn("试验 F", text)
        self.assertIn("has_container=True", text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
