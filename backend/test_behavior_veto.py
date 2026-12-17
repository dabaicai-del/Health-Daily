"""降级规则的单测。跑法：python backend/test_behavior_veto.py"""

from __future__ import annotations

import sys
import unittest
from copy import deepcopy
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app import behavior_veto, main  # noqa: E402


class Downgrade(unittest.TestCase):
    def test_edge_origin_cannot_create_unsupported_behavior_events(self):
        original = deepcopy(main.STATE)
        try:
            for behavior in ("grooming", "resting"):
                response = main.detect_event({
                    "origin": "edge", "source": "video", "hint": behavior,
                    "confidence": 0.99, "has_cat": True, "has_container": True,
                })
                self.assertEqual(response["code"], 4100)
                self.assertEqual(response["data"]["reason"], "behavior_not_supported")
            for behavior in ("vomiting", "drinking"):
                response = main.detect_event({
                    "origin": "edge", "source": "video", "hint": behavior,
                    "confidence": 0.99, "has_cat": True, "has_container": True,
                    "experimental": True,
                })
                self.assertEqual(response["code"], 4100)
                self.assertEqual(response["data"]["reason"], "behavior_not_supported")
            self.assertEqual(main.STATE["events"], original["events"])
        finally:
            main.STATE.clear()
            main.STATE.update(original)

    def test_manual_demo_can_still_walk_through_experimental_behavior(self):
        original = deepcopy(main.STATE)
        try:
            response = main.detect_event({"hint": "active"})
            self.assertEqual(response["code"], 0)
            self.assertEqual(response["data"]["behavior_code"], "active")
        finally:
            main.STATE.clear()
            main.STATE.update(original)

    def test_experimental_edge_result_is_acknowledged_without_formal_event(self):
        original = deepcopy(main.STATE)
        try:
            for behavior in ("grooming", "resting"):
                response = main.detect_event({
                    "origin": "edge", "source": "video", "hint": behavior,
                    "confidence": 0.8, "has_cat": True, "has_container": False,
                    "experimental": True,
                })
                self.assertEqual(response["code"], 0)
                self.assertTrue(response["data"]["experimental"])
                self.assertFalse(response["data"]["accepted"])
                self.assertFalse(response["data"]["recorded"])
                self.assertIn("未写入", response["message"])
            self.assertEqual(main.STATE["events"], original["events"])
            self.assertEqual(main.STATE.get("observations"), original.get("observations"))
        finally:
            main.STATE.clear()
            main.STATE.update(original)

    def test_low_confidence_edge_active_is_rejected_without_event(self):
        original = deepcopy(main.STATE)
        try:
            response = main.detect_event({
                "origin": "edge", "source": "video", "hint": "active",
                "confidence": 0.2, "has_cat": True, "has_container": False,
            })
            self.assertEqual(response["code"], 4100)
            self.assertEqual(response["data"]["reason"], "low_confidence")
            self.assertEqual(main.STATE["events"], original["events"])
        finally:
            main.STATE.clear()
            main.STATE.update(original)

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

    def test_environment_threshold_is_validated_and_reported(self):
        for raw, expected in (("0.8", 0.8), ("nan", 0.7), ("1.2", 0.7), ("bad", 0.7)):
            with patch.dict("os.environ", {behavior_veto.THRESHOLD_ENV: raw}):
                self.assertEqual(behavior_veto.configured_threshold(), expected)
                self.assertEqual(behavior_veto.describe()["threshold"], expected)


class EdgeEventContract(unittest.TestCase):
    def setUp(self):
        self.original = deepcopy(main.STATE)

    def tearDown(self):
        main.STATE.clear()
        main.STATE.update(self.original)

    def test_edge_detection_preserves_source_confidence_and_ai_provenance(self):
        response = main.detect_event({
            "origin": "edge", "source": "video", "hint": "eating",
            "confidence": 0.82, "has_cat": True, "has_container": True,
        })
        self.assertEqual(response["code"], 0)
        event = response["data"]
        self.assertEqual(event["source"], "video")
        self.assertEqual(event["confidence"], 0.82)
        self.assertTrue(event["ai_generated"])
        self.assertFalse(event["simulated"])

    def test_edge_low_confidence_without_container_returns_no_container(self):
        response = main.detect_event({
            "origin": "edge", "source": "video", "hint": "eating",
            "confidence": 0.52, "has_cat": True, "has_container": False,
        })
        self.assertEqual(response["code"], 4100)
        self.assertEqual(response["data"]["reason"], "no_container")

    def test_edge_request_requires_complete_origin_metadata(self):
        response = main.detect_event({"origin": "edge", "source": "video", "hint": "eating"})
        self.assertEqual(response["code"], 4001)

    def test_edge_without_detected_cat_is_rejected_without_creating_event(self):
        before = len(main.STATE["events"])
        response = main.detect_event({
            "origin": "edge", "source": "video", "hint": "active",
            "confidence": 0.95, "has_cat": False, "has_container": False,
        })
        self.assertEqual(response["code"], 4100)
        self.assertEqual(response["data"]["reason"], "no_animal")
        self.assertEqual(len(main.STATE["events"]), before)


if __name__ == "__main__":
    unittest.main(verbosity=2)
