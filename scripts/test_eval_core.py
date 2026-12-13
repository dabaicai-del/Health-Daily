"""eval_core 的单测。不需要 torch / ffmpeg / 数据集 —— 指标口径必须能被独立验证。

跑法：`python scripts/test_eval_core.py`
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import eval_core as core  # noqa: E402


class RecordShape(unittest.TestCase):
    def test_abstain_detection(self):
        self.assertTrue(core.Record("c", "active", core.ABSTAIN).abstained)
        self.assertTrue(core.Record("c", "active", "").abstained)
        # unknown 是产品契约里的合法行为码，不能被当成弃权
        self.assertFalse(core.Record("c", "active", "unknown").abstained)

    def test_clip_of(self):
        self.assertEqual(core.clip_of("d001_v01_c001_03"), "d001_v01_c001")
        self.assertEqual(core.clip_of("d001_v01_c001"), "d001_v01_c001")


class Threshold(unittest.TestCase):
    def test_low_confidence_becomes_abstain(self):
        records = [
            core.Record("a", "active", "active", 0.9),
            core.Record("b", "active", "active", 0.3),
        ]
        out = core.apply_threshold(records, 0.5)
        self.assertEqual(out[0].predicted, "active")
        self.assertEqual(out[1].predicted, core.ABSTAIN)

    def test_threshold_none_is_noop(self):
        records = [core.Record("a", "active", "active", 0.1)]
        self.assertIs(core.apply_threshold(records, None), records)

    def test_missing_confidence_is_not_punished(self):
        records = [core.Record("a", "active", "active", None)]
        self.assertEqual(core.apply_threshold(records, 0.9)[0].predicted, "active")


class Metrics(unittest.TestCase):
    def setUp(self):
        # 4 段：3 个真 active，1 个真 resting；其中一段 active 被弃权
        self.records = [
            core.Record("a", "active", "active", 0.9),
            core.Record("b", "active", "active", 0.8),
            core.Record("c", "active", core.ABSTAIN, 0.2),
            core.Record("d", "resting", "resting", 0.9),
        ]
        self.labels = ("active", "resting")

    def test_abstain_hurts_recall_not_precision(self):
        summary = core.summarize(self.records, self.labels, resamples=10)
        row = {r["label"]: r for r in summary["per_class"]}
        # 弃权算漏：active 召回 2/3，而不是 2/2
        self.assertAlmostEqual(row["active"]["recall"], 2 / 3, places=3)
        self.assertAlmostEqual(row["active"]["precision"], 1.0, places=3)
        self.assertAlmostEqual(row["resting"]["recall"], 1.0, places=3)

    def test_reject_rate_and_two_accuracies(self):
        summary = core.summarize(self.records, self.labels, resamples=10)
        self.assertEqual(summary["n_total"], 4)
        self.assertEqual(summary["n_rejected"], 1)
        self.assertAlmostEqual(summary["reject_rate"], 0.25, places=4)
        # 作答准确率 3/3，端到端 3/4 —— 两个都要有，单独汇报前者会藏起拒识
        self.assertAlmostEqual(summary["accuracy_answered"], 1.0, places=4)
        self.assertAlmostEqual(summary["accuracy_end_to_end"], 0.75, places=4)

    def test_macro_f1_skips_classes_without_support(self):
        records = [core.Record("a", "active", "active", 0.9)]
        summary = core.summarize(records, ("active", "eating", "resting"), resamples=10)
        self.assertEqual(summary["macro_f1_classes"], 1)
        self.assertAlmostEqual(summary["macro_f1"], 1.0, places=4)
        eating = {r["label"]: r for r in summary["per_class"]}["eating"]
        self.assertEqual(eating["support"], 0)
        self.assertEqual(eating["f1"], 0.0)

    def test_confusion_is_over_answered_only(self):
        matrix = core.confusion(self.records, self.labels)
        self.assertEqual(sum(sum(row) for row in matrix), 3)

    def test_unknown_label_raises(self):
        with self.assertRaises(KeyError):
            core.confusion([core.Record("a", "active", "drinking")], ("active", "resting"))

    def test_bootstrap_ci_brackets_point_estimate(self):
        summary = core.summarize(self.records, self.labels, resamples=300, seed=7)
        low, high = summary["macro_f1_ci95"]
        self.assertLessEqual(low, high)
        self.assertGreaterEqual(summary["macro_f1"], low - 0.001)
        self.assertLessEqual(summary["macro_f1"], high + 0.001)

    def test_perfect_predictions_have_degenerate_interval(self):
        records = [core.Record(str(i), "active", "active", 0.9) for i in range(5)]
        summary = core.summarize(records, ("active",), resamples=50)
        self.assertEqual(summary["macro_f1_ci95"], [1.0, 1.0])

    def test_by_truth_exposure(self):
        summary = core.summarize(self.records, self.labels, resamples=10)
        self.assertEqual(summary["by_truth"]["active"]["rejected"], 1)
        self.assertAlmostEqual(summary["by_truth"]["active"]["exposed_rate"], round(1 / 3, 4), places=4)


class Grouping(unittest.TestCase):
    def test_groups_are_split(self):
        records = [
            core.Record("a", "active", "active", 0.9, group="day"),
            core.Record("b", "active", "resting", 0.9, group="night"),
        ]
        grouped = core.group_summaries(records, ("active", "resting"))
        self.assertEqual(set(grouped), {"day", "night"})
        self.assertEqual(grouped["day"]["accuracy_answered"], 1.0)
        self.assertEqual(grouped["night"]["accuracy_answered"], 0.0)

    def test_no_group_info_returns_empty(self):
        records = [core.Record("a", "active", "active", 0.9)]
        self.assertEqual(core.group_summaries(records, ("active",)), {})


class Negatives(unittest.TestCase):
    def setUp(self):
        self.records = [
            core.Record("a", "active", "active", 0.9),
            core.Record("b", "resting_candidate", "resting_candidate", 0.9),
            core.Record("n1", "unknown_negative", "active", 0.9),      # 误报
            core.Record("n2", "unknown_negative", core.ABSTAIN, None),  # 弃权不算误报
        ]
        self.labels = ("active", "resting_candidate", "unknown_negative")

    def test_negatives_do_not_join_macro_f1(self):
        summary = core.summarize(self.records, self.labels, negatives=("unknown_negative",), resamples=10)
        self.assertEqual(summary["macro_f1_classes"], 2)
        # 负例本身不进宏平均；但它的误报会作为 active 的假阳性压低 active 的精确率（1/2）
        # → active F1 = 0.667，与 resting 的 1.0 平均得 0.833。这是对的，不是虚高。
        self.assertAlmostEqual(summary["macro_f1"], 0.8334, places=3)

    def test_false_alarm_rate(self):
        summary = core.summarize(self.records, self.labels, negatives=("unknown_negative",), resamples=10)
        row = summary["negative_metrics"][0]
        self.assertEqual(row["support"], 2)
        self.assertEqual(row["answered"], 1)
        self.assertAlmostEqual(row["false_alarm_rate"], 0.5, places=4)

    def test_negative_flag_on_per_class(self):
        summary = core.summarize(self.records, self.labels, negatives=("unknown_negative",), resamples=10)
        rows = {row["label"]: row for row in summary["per_class"]}
        self.assertTrue(rows["unknown_negative"]["negative"])
        self.assertFalse(rows["active"]["negative"])


class Fusion(unittest.TestCase):
    def test_high_confidence_edge_wins(self):
        edge = [core.Record("a", "active", "active", 0.95)]
        cloud = [core.Record("a", "active", "resting_candidate", 0.9)]
        fused, conflicts = core.fuse(edge, cloud, high=0.8)
        self.assertEqual(fused[0].predicted, "active")
        self.assertEqual(fused[0].note, "edge_high_conf")
        self.assertEqual(conflicts, [])

    def test_conflict_falls_back_to_cloud(self):
        edge = [core.Record("a", "active", "resting_candidate", 0.55)]
        cloud = [core.Record("a", "active", "active", 0.9)]
        fused, conflicts = core.fuse(edge, cloud, high=0.8)
        self.assertEqual(fused[0].predicted, "active")
        self.assertEqual(conflicts, ["a"])

    def test_low_confidence_edge_with_abstaining_cloud_must_abstain(self):
        """这条是回归测试：早期版本在这里回退到端侧低置信结论，融合因此"永不弃权"、指标虚高。"""
        edge = [core.Record("a", "active", "active", 0.42)]
        cloud = [core.Record("a", "active", core.ABSTAIN, None)]
        fused, _ = core.fuse(edge, cloud, high=0.8)
        self.assertTrue(fused[0].abstained)
        self.assertEqual(fused[0].note, "edge_low_and_cloud_abstain")

    def test_abstaining_edge_uses_cloud(self):
        edge = [core.Record("a", "active", core.ABSTAIN, None)]
        cloud = [core.Record("a", "active", "active", 0.9)]
        fused, _ = core.fuse(edge, cloud, high=0.8)
        self.assertEqual(fused[0].predicted, "active")
        self.assertEqual(fused[0].note, "edge_abstain_cloud")

    def test_both_abstain_stays_abstain(self):
        edge = [core.Record("a", "active", core.ABSTAIN, 0.2)]
        cloud = [core.Record("a", "active", core.ABSTAIN, None)]
        fused, _ = core.fuse(edge, cloud, high=0.8)
        self.assertTrue(fused[0].abstained)

    def test_missing_cloud_degrades_to_abstain(self):
        edge = [core.Record("a", "active", "active", 0.4)]
        fused, _ = core.fuse(edge, [], high=0.8)
        self.assertTrue(fused[0].abstained)
        self.assertEqual(fused[0].note, "no_cloud")


class Coverage(unittest.TestCase):
    def test_unmeasured_codes_are_not_reported_as_zero_accuracy(self):
        records = [core.Record("a", "active", "active", 0.9)]
        rows = {r["code"]: r for r in core.coverage(records)}
        self.assertEqual(len(rows), 8)
        self.assertEqual(rows["active"]["status"], "measured")
        self.assertEqual(rows["scratching"]["status"], "unmeasured")
        self.assertEqual(rows["scratching"]["n_labeled"], 0)

    def test_merged_eating_is_declared(self):
        self.assertIn("merged_with", core.CODE_CAPABILITY["eating"])
        self.assertEqual(core.LABEL_TO_CODE["eating_drinking"], "eating")

    def test_resting_has_no_product_code(self):
        self.assertIsNone(core.LABEL_TO_CODE["lying_sleeping"])
        self.assertIsNone(core.LABEL_TO_CODE["resting"])


class RoundTrip(unittest.TestCase):
    def test_predictions_survive_csv(self):
        records = [
            core.Record("a", "active", "active", 0.875, group="dog_07", note="edge"),
            core.Record("b", "active", core.ABSTAIN, None, group="", note=""),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.csv"
            core.write_predictions(path, records)
            back = core.read_predictions(path)
        self.assertEqual(len(back), 2)
        self.assertEqual(back[0].confidence, 0.875)
        self.assertEqual(back[0].group, "dog_07")
        self.assertTrue(back[1].abstained)
        self.assertIsNone(back[1].confidence)


class Rendering(unittest.TestCase):
    def test_markdown_has_tables(self):
        summary = core.summarize([core.Record("a", "active", "active", 0.9)], ("active", "resting"), resamples=5)
        text = core.render_series("端侧", summary)
        self.assertIn("| 类别 | 真值 | 作答 | P | R | F1 |", text)
        self.assertIn("无样本", text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
