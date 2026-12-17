"""Edge runner's dependency-free policy checks."""
from __future__ import annotations

import unittest
from unittest.mock import patch

import edge_runner
from edge_runner import (
    EpisodeGate,
    event_behavior,
    intersection_over_union,
    product_behavior_if_cat_detected,
    should_submit,
)


class EdgeRunnerPolicy(unittest.TestCase):
    def test_runner_retries_once_when_container_evidence_appears(self):
        responses = iter([
            {"code": 4100, "data": {"reason": "no_container"}},
            {"code": 0, "data": {}},
        ])
        submissions = []

        def call(_base, path, token=None, body=None):
            if path == "/media/sources":
                return {"data": {"items": [{"source": "video"}]}}
            if path == "/ai/status":
                return {"data": {}}
            submissions.append(body["has_container"])
            return next(responses)

        frames = [("eating", 0.8, True, bowl) for bowl in (False, False, True, True)]
        with (
            patch("sys.argv", ["edge_runner.py", "--source", "sample.mp4",
                               "--model", __file__, "--post", "--min-episode-frames", "1"]),
            patch.object(edge_runner, "resolve_ffmpeg", return_value="ffmpeg"),
            patch.object(edge_runner, "load_models", return_value=lambda frame: frame),
            patch.object(edge_runner, "ffmpeg_frames", return_value=iter(frames)),
            patch.object(edge_runner, "acquire_token", return_value="test-token"),
            patch.object(edge_runner, "api_call", side_effect=call),
            patch("builtins.print"),
        ):
            self.assertEqual(edge_runner.main(), 0)
        self.assertEqual(submissions, [False, True])

    def test_only_product_supported_experimental_labels_are_submitted(self):
        self.assertEqual(event_behavior("active"), "active")
        self.assertEqual(event_behavior("eating"), "eating")
        self.assertIsNone(event_behavior("grooming"))
        self.assertIsNone(event_behavior("resting"))

    def test_event_submission_occurs_once_per_behavior_run(self):
        self.assertTrue(should_submit("eating", None))
        self.assertFalse(should_submit("eating", "eating"))
        self.assertTrue(should_submit("eating", "eating", rearm=True))
        self.assertFalse(should_submit(None, "eating"))

    def test_episode_gate_requires_three_stable_frames(self):
        gate = EpisodeGate(min_frames=3, gap_frames=1)
        self.assertIsNone(gate.observe("active"))
        self.assertIsNone(gate.observe("active"))
        self.assertEqual(gate.observe("active"), "active")

    def test_episode_gate_ignores_one_frame_class_flicker(self):
        gate = EpisodeGate(min_frames=3, gap_frames=1)
        for _ in range(3):
            result = gate.observe("active")
        self.assertEqual(result, "active")
        self.assertIsNone(gate.observe("eating"))
        self.assertIsNone(gate.observe("active"))
        for _ in range(2):
            self.assertIsNone(gate.observe("active"))

    def test_episode_gate_rearms_same_behavior_after_confirmed_gap(self):
        gate = EpisodeGate(min_frames=2, gap_frames=1)
        self.assertIsNone(gate.observe("eating"))
        self.assertEqual(gate.observe("eating"), "eating")
        gate.observe(None)
        gate.observe(None)
        gate.observe(None)
        self.assertIsNone(gate.observe("eating"))
        self.assertEqual(gate.observe("eating"), "eating")

    def test_rejected_episode_can_retry_after_bowl_evidence(self):
        gate = EpisodeGate(min_frames=1)
        self.assertEqual(gate.observe("eating"), "eating")
        gate.rearm_after_rejection("eating")
        self.assertEqual(gate.observe("eating"), "eating")

    def test_active_and_eating_are_suppressed_when_no_cat_is_detected(self):
        self.assertIsNone(product_behavior_if_cat_detected("active", False))
        self.assertIsNone(product_behavior_if_cat_detected("eating", False))
        self.assertEqual(product_behavior_if_cat_detected("active", True), "active")

    def test_container_requires_animal_box_overlap(self):
        animal = [0, 0, 100, 100]
        overlapping_bowl = [80, 80, 120, 120]
        separate_bowl = [105, 105, 125, 125]
        self.assertGreater(intersection_over_union(animal, overlapping_bowl), 0)
        self.assertEqual(intersection_over_union(animal, separate_bowl), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
