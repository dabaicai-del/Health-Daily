"""Regression checks for preview isolation, observation history and VLM failures."""
import unittest
from copy import deepcopy
from unittest.mock import patch

from app import ai, main


class VisionObservationTests(unittest.TestCase):
    def setUp(self):
        self.original = deepcopy(main.STATE)
        main.STATE["observations"] = []

    def tearDown(self):
        main.STATE.clear()
        main.STATE.update(self.original)

    def test_real_frame_failure_does_not_create_demo_event(self):
        before = len(main.STATE["events"])
        with patch.object(ai, "recognize_frames", return_value=None):
            response = main.ai_recognize({"frame": "data:image/jpeg;base64,YQ=="})
        self.assertEqual(response["code"], 4101)
        self.assertEqual(len(main.STATE["events"]), before)

    def test_observation_is_separate_from_events(self):
        before = len(main.STATE["events"])
        result = {"behavior_code": "active", "confidence": 0.9, "reason": "moving"}
        with patch.object(ai, "recognize_frames", return_value=result):
            response = main.ai_recognize({"frames": ["test"] * 3, "persist": False, "observe": True, "source": "camera"})
        self.assertEqual(response["code"], 0)
        self.assertEqual(response["data"]["event"]["source"], "camera")
        self.assertEqual(len(main.STATE["events"]), before)
        self.assertEqual(main.activity_insights()["data"]["hours"][0]["active"], 1)

    def test_unknown_observation_is_counted_separately(self):
        with patch.object(ai, "recognize_frames", return_value={"behavior_code": "unknown", "confidence": 0.8, "reason": "resting"}):
            response = main.ai_recognize({"frames": ["test"], "persist": False, "observe": True})
        self.assertEqual(response["code"], 4100)
        hour = main.activity_insights()["data"]["hours"][0]
        self.assertEqual(hour["uncertain"], 1)
        self.assertEqual(hour["active"], 0)

    def test_invalid_observation_and_frame_count(self):
        for payload in ({"frames": []}, {"frames": ["test"] * 4}, {"observe": True}, {"persist": "false"}, {"source": "invalid"}):
            self.assertEqual(main.ai_recognize(payload)["code"], 4001)

    def test_deleting_records_removes_observations(self):
        main.STATE["observations"] = [{"at": main.now_iso(), "behavior": "active", "confidence": 0.8}]
        main.clear_records()
        self.assertEqual(main.STATE["observations"], [])

    def test_disabled_media_source_message_names_the_available_recovery_action(self):
        main.STATE["disabled_sources"] = ["video"]
        response = main.set_media_source({"source": "video"})
        self.assertEqual(response["code"], 4001)
        self.assertIn("重置演示数据", response["message"])

    def test_demo_reset_restores_disabled_media_sources(self):
        main.STATE["disabled_sources"] = ["video"]
        with patch.object(main.BINDER, "reset", side_effect=lambda: main.STATE.update(deepcopy(main.INITIAL_STATE))), \
             patch.object(main.edge, "reset"):
            response = main.demo_reset(user={"user_id": "test"})
        self.assertEqual(response["code"], 0)
        self.assertNotIn("video", main.STATE["disabled_sources"])

    def test_hourly_history_uses_seven_day_window(self):
        from datetime import datetime, timedelta, timezone
        now = datetime.now(timezone.utc)
        main.STATE["observations"] = [
            {"at": (now - timedelta(days=offset)).isoformat(), "behavior": "active", "confidence": 0.8}
            for offset in (0, 2, 4, 9)
        ]
        hours = main.activity_insights()["data"]["hours"]
        self.assertEqual(sum(row["samples"] for row in hours), 3)
        self.assertEqual(hours, sorted(hours, key=lambda row: row["hour"]))

    def test_non_finite_model_confidence_is_rejected(self):
        with patch.object(ai, "_detect_provider", return_value="deepseek"), patch.object(ai, "_endpoint", return_value=("", "", "test", "test")), patch.object(ai, "_chat", return_value='{"behavior_code":"active","confidence":NaN,"reason":"moving"}'):
            self.assertIsNone(ai.recognize_frames(["data:image/jpeg;base64,YQ=="], "dog"))

    def test_short_clip_cannot_become_low_activity_alert(self):
        with patch.object(ai, "_detect_provider", return_value="deepseek"), patch.object(ai, "_endpoint", return_value=("", "", "test", "test")), patch.object(ai, "_chat", return_value='{"behavior_code":"low_activity","confidence":0.9,"reason":"lying"}'):
            result = ai.recognize_frames(["data:image/jpeg;base64,YQ=="], "dog")
        self.assertEqual(result["behavior_code"], "unknown")


if __name__ == "__main__":
    unittest.main()
