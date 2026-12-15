"""Edge runner's dependency-free policy checks."""
from __future__ import annotations

import unittest

from edge_runner import (
    event_behavior,
    intersection_over_union,
    product_behavior_if_cat_detected,
    should_submit,
)


class EdgeRunnerPolicy(unittest.TestCase):
    def test_only_product_supported_experimental_labels_are_submitted(self):
        self.assertEqual(event_behavior("active"), "active")
        self.assertEqual(event_behavior("eating"), "eating")
        self.assertIsNone(event_behavior("grooming"))
        self.assertIsNone(event_behavior("resting"))

    def test_event_submission_occurs_once_per_behavior_run(self):
        self.assertTrue(should_submit("eating", None))
        self.assertFalse(should_submit("eating", "eating"))
        self.assertTrue(should_submit("active", "eating"))
        self.assertFalse(should_submit(None, "eating"))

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
