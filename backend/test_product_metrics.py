"""产品漏斗口径的单测。

跑法：`python backend/test_product_metrics.py`（不需要 torch / Key / 网络）

守两件事：
1. 六个事件一个都不能漏 —— 少一个，报表就会静默地少一列；
2. 接口里**不能出现百分比**。单用户下 1/1 也是 100%，报了就是误导。
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app import metrics  # noqa: E402


def _all_keys(node):
    """递归收集所有字典键，用来断言"没有 rate/ratio 这类字段"。"""
    if isinstance(node, dict):
        for key, value in node.items():
            yield str(key)
            yield from _all_keys(value)
    elif isinstance(node, list):
        for item in node:
            yield from _all_keys(item)


class Names(unittest.TestCase):
    def test_six_events_defined(self):
        self.assertEqual(len(metrics.NAMES), 6)
        self.assertEqual(len(set(metrics.NAMES)), 6)

    def test_every_event_has_label_and_definition(self):
        for name in metrics.NAMES:
            self.assertTrue(metrics.LABEL.get(name), name)
            self.assertTrue(metrics.DEFINITION.get(name), name)

    def test_names_are_snake_case(self):
        for name in metrics.NAMES:
            self.assertEqual(name, name.lower())
            self.assertNotIn(" ", name)


class Summary(unittest.TestCase):
    def test_missing_counts_are_zero_not_missing(self):
        payload = metrics.summary({"app_open": 3}, date="2026-12-13")
        counts = payload["counts"]
        self.assertEqual(set(counts), set(metrics.NAMES))
        self.assertEqual(counts["app_open"], 3)
        for name in metrics.NAMES:
            if name != "app_open":
                self.assertEqual(counts[name], 0, name)

    def test_no_percentage_fields(self):
        """禁令针对的是字段与数值，不是说明文字里的"100%"三个字。"""
        payload = metrics.summary({name: 1 for name in metrics.NAMES}, date="2026-12-13")
        for key in _all_keys(payload):
            for banned in ("rate", "ratio", "percent", "conversion"):
                self.assertNotIn(banned, key.lower(), key)
        for name, value in payload["counts"].items():
            self.assertIsInstance(value, int, name)

    def test_notes_explain_the_choice(self):
        payload = metrics.summary({}, date="2026-12-13")
        joined = " ".join(payload["notes"])
        self.assertIn("单用户", joined)
        self.assertIn("计数", joined)

    def test_definitions_copied_not_aliased(self):
        payload = metrics.summary({}, date="2026-12-13")
        payload["definitions"]["app_open"] = "被改过"
        self.assertNotEqual(metrics.DEFINITION["app_open"], "被改过")


if __name__ == "__main__":
    unittest.main(verbosity=2)
