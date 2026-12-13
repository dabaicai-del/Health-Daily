"""标注工具的纯函数单测（不起服务、不需要视频）。

跑法：`python scripts/test_label_tool.py`

固定的是三件事：片段发现的分组规则、导出前的校验（宁可在导出时报错也不静默少几行）、
以及视频 Range 解析（拖动进度条要靠它）。
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import label_tool as tool  # noqa: E402


class Discovery(unittest.TestCase):
    def test_finds_videos_and_uses_folder_as_group(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "cat_a").mkdir()
            (root / "cat_b").mkdir()
            (root / "cat_a" / "clip01.mp4").write_bytes(b"x")
            (root / "cat_b" / "clip02.webm").write_bytes(b"x")
            (root / "notes.txt").write_text("ignore", encoding="utf-8")
            clips = tool.discover_clips(root, {"species": "cat", "lighting": "day", "camera": "side"})
        self.assertEqual([clip["sample_id"] for clip in clips], ["clip01", "clip02"])
        self.assertEqual(clips[0]["group_id"], "cat_a")
        self.assertEqual(clips[0]["path"], "cat_a/clip01.mp4")
        self.assertEqual(clips[0]["species"], "cat")

    def test_missing_dir_returns_empty(self):
        self.assertEqual(tool.discover_clips(Path("does-not-exist")), [])

    def test_flat_dir_has_no_group(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.mp4").write_bytes(b"x")
            clips = tool.discover_clips(root)
        self.assertEqual(clips[0]["group_id"], "")


class Labels(unittest.TestCase):
    def test_last_line_wins_and_bad_lines_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "labels.jsonl"
            path.write_text(
                '{"sample_id": "a", "behavior": "eating"}\n'
                "not json\n"
                '{"sample_id": "a", "behavior": "drinking"}\n',
                encoding="utf-8",
            )
            labels = tool.load_labels(path)
        self.assertEqual(labels["a"]["behavior"], "drinking")

    def test_missing_file_is_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(tool.load_labels(Path(tmp) / "nope.jsonl"), {})


class Validation(unittest.TestCase):
    def test_valid_record(self):
        self.assertEqual(tool.validate_label(
            {"sample_id": "a", "behavior": "eating", "start": 0.5, "end": 3.0}), [])

    def test_bad_behavior(self):
        problems = tool.validate_label({"sample_id": "a", "behavior": "sleeping", "start": 0, "end": 1})
        self.assertTrue(any("行为码" in problem for problem in problems))

    def test_end_before_start(self):
        problems = tool.validate_label({"sample_id": "a", "behavior": "active", "start": 5.0, "end": 2.0})
        self.assertTrue(any("结束时间" in problem for problem in problems))

    def test_negative_time(self):
        problems = tool.validate_label({"sample_id": "a", "behavior": "active", "start": -1, "end": 2})
        self.assertTrue(any("非负" in problem for problem in problems))

    def test_unknown_should_not_carry_start(self):
        problems = tool.validate_label({"sample_id": "a", "behavior": "unknown", "start": 2.0})
        self.assertTrue(any("unknown" in problem for problem in problems))

    def test_unknown_with_zero_start_is_fine(self):
        self.assertEqual(tool.validate_label({"sample_id": "a", "behavior": "unknown", "start": 0}), [])


class Export(unittest.TestCase):
    def setUp(self):
        self.clips = [
            {"sample_id": "a", "path": "g1/a.mp4", "group_id": "g1", "species": "cat",
             "lighting": "day", "camera": "side"},
            {"sample_id": "b", "path": "g1/b.mp4", "group_id": "g1", "species": "cat",
             "lighting": "day", "camera": "side"},
            {"sample_id": "c", "path": "g1/c.mp4", "group_id": "g1", "species": "cat",
             "lighting": "day", "camera": "side"},
        ]

    def test_unlabeled_is_reported_not_silently_dropped(self):
        rows, problems = tool.merge_export(self.clips, {"a": {"sample_id": "a", "behavior": "eating"}})
        self.assertEqual([row["sample_id"] for row in rows], ["a"])
        self.assertTrue(any("b" in problem and "尚未标注" in problem for problem in problems))

    def test_invalid_label_blocks_the_row(self):
        labels = {"a": {"sample_id": "a", "behavior": "nope", "start": 0, "end": 1}}
        rows, problems = tool.merge_export(self.clips[:1], labels)
        self.assertEqual(rows, [])
        self.assertTrue(any("行为码" in problem for problem in problems))

    def test_row_shape_and_reviewed_flag(self):
        labels = {"a": {"sample_id": "a", "behavior": "eating", "start": 0.5, "end": 3.25}}
        rows, problems = tool.merge_export(self.clips[:1], labels)
        self.assertEqual(problems, [])
        row = rows[0]
        self.assertEqual(row["label"], "eating")
        self.assertEqual(row["path"], "g1/a.mp4")
        self.assertEqual(row["group_id"], "g1")
        self.assertEqual(row["duration_sec"], 2.75)
        # 单人标注永远是 false，工具不替人决定复核状态
        self.assertEqual(row["reviewed"], "false")

    def test_csv_header_is_stable(self):
        rows, _ = tool.merge_export(self.clips[:1], {"a": {"sample_id": "a", "behavior": "eating",
                                                           "start": 0, "end": 1}})
        header = tool.to_csv(rows).splitlines()[0]
        self.assertEqual(header, ",".join(tool.EXPORT_FIELDS))


class Range(unittest.TestCase):
    def test_no_header_means_full_body(self):
        self.assertIsNone(tool.parse_range(None, 1000))

    def test_open_ended(self):
        self.assertEqual(tool.parse_range("bytes=100-", 1000), (100, 999))

    def test_bounded(self):
        self.assertEqual(tool.parse_range("bytes=100-199", 1000), (100, 199))

    def test_suffix(self):
        self.assertEqual(tool.parse_range("bytes=-500", 1000), (500, 999))

    def test_end_beyond_size_is_clamped(self):
        self.assertEqual(tool.parse_range("bytes=900-9999", 1000), (900, 999))

    def test_invalid_forms(self):
        for header in ("bytes=", "items=0-1", "bytes=abc", "bytes=1000-1200"):
            self.assertIsNone(tool.parse_range(header, 1000), header)


class Confinement(unittest.TestCase):
    def test_inside_is_ok(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.mp4").write_bytes(b"x")
            self.assertEqual(tool.resolve_inside(root, "a.mp4"), (root / "a.mp4").resolve())

    def test_traversal_is_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "clips"
            root.mkdir()
            (Path(tmp) / "secret.txt").write_text("x", encoding="utf-8")
            self.assertIsNone(tool.resolve_inside(root, "../secret.txt"))

    def test_missing_file_is_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(tool.resolve_inside(Path(tmp), "nope.mp4"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
