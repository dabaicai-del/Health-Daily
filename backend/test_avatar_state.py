"""形象状态映射的单测。

跑法：`python backend/test_avatar_state.py`（不需要 torch / Key / 相机）

守的是一条产品承诺：**形象的每次状态变化都能回溯到具体事件或任务**。
在修这个 bug 之前，`state` 只在种子数据里写过一次 `"idle"`，六态动画永远停在第一帧 ——
承诺不是没实现，是根本没有变化可回溯。
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app import avatar_state  # noqa: E402


class Labels(unittest.TestCase):
    def test_every_state_has_a_label(self):
        for state in ("idle", "eating", "sleeping", "playing", "alert", "abnormal"):
            self.assertTrue(avatar_state.is_known(state), state)
            self.assertTrue(avatar_state.label(state))

    def test_unknown_state_falls_back_to_idle_label(self):
        self.assertEqual(avatar_state.label("dancing"), avatar_state.STATE_LABEL["idle"])

    def test_labels_are_distinct(self):
        labels = [avatar_state.label(state) for state in avatar_state.STATE_LABEL]
        self.assertEqual(len(labels), len(set(labels)))


class ActionMapping(unittest.TestCase):
    def test_feeding_actions_show_eating(self):
        self.assertEqual(avatar_state.state_for_action("feed"), "eating")
        self.assertEqual(avatar_state.state_for_action("hydrate"), "eating")

    def test_play_shows_playing(self):
        self.assertEqual(avatar_state.state_for_action("play"), "playing")

    def test_rest_shows_sleeping(self):
        self.assertEqual(avatar_state.state_for_action("rest"), "sleeping")

    def test_housekeeping_returns_to_idle(self):
        for category in ("groom", "litter", "safety"):
            self.assertEqual(avatar_state.state_for_action(category), "idle", category)

    def test_unknown_category_does_not_guess(self):
        for category in ("", None, "dance"):
            self.assertEqual(avatar_state.state_for_action(category), "idle", category)


class EventMapping(unittest.TestCase):
    def test_only_alert_bucket_changes_state(self):
        self.assertEqual(avatar_state.state_for_bucket("alert"), "alert")
        self.assertEqual(avatar_state.state_for_bucket("watch"), "")
        self.assertEqual(avatar_state.state_for_bucket("normal"), "")
        self.assertEqual(avatar_state.state_for_bucket(None), "")

    def test_anomaly_level_threshold(self):
        self.assertEqual(avatar_state.state_for_level(3), "abnormal")
        self.assertEqual(avatar_state.state_for_level(2), "abnormal")
        self.assertEqual(avatar_state.state_for_level(1), "")
        self.assertEqual(avatar_state.state_for_level(0), "")

    def test_every_mapped_target_is_a_known_state(self):
        for state in list(avatar_state.ACTION_STATE.values()) + list(avatar_state.BUCKET_STATE.values()):
            if state:
                self.assertTrue(avatar_state.is_known(state), state)


if __name__ == "__main__":
    unittest.main(verbosity=2)
