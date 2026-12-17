"""能力表与阈值配置的单测。

跑法：`python backend/test_capabilities.py`（不需要 torch / Key / 相机）

固定三件事：
1. 「能自动判定」的只有 active 与 eating —— 这条一旦被改动，演示就会开始承诺做不到的事；
2. 阈值只有一处定义，`ai._local_vision_min()` 必须真的转发过去（不是各存一份）；
3. 环境变量写错时回落到标准值，而不是静默变成严格模式。
"""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app import ai, capabilities, thresholds  # noqa: E402


class CapabilityTable(unittest.TestCase):
    def test_eight_codes_in_contract_order(self):
        self.assertEqual(capabilities.BEHAVIORS, (
            "drinking", "eating", "active", "low_activity",
            "scratching", "near_hazard", "vomiting", "unknown",
        ))

    def test_only_active_and_eating_are_measured(self):
        # 顺序跟 BEHAVIORS 一致（eating 在 active 之前），不另立排序
        self.assertEqual(capabilities.measured(), ["eating", "active"])

    def test_five_codes_are_manual_only(self):
        self.assertEqual(
            capabilities.manual_only(),
            ["drinking", "low_activity", "scratching", "near_hazard", "vomiting"],
        )

    def test_experimental_grooming_and_resting_are_separate_from_product_codes(self):
        self.assertEqual(capabilities.status_of("grooming"), "manual_only")
        self.assertEqual(capabilities.status_of("resting"), "manual_only")

    def test_unknown_is_abstain_not_a_result(self):
        self.assertEqual(capabilities.abstain(), ["unknown"])

    def test_every_code_has_a_reason(self):
        for code in capabilities.BEHAVIORS:
            self.assertTrue(capabilities.DETAIL[code]["note"].strip(), code)

    def test_table_is_complete_and_consistent(self):
        rows = capabilities.table()
        self.assertEqual([row["code"] for row in rows], list(capabilities.BEHAVIORS))
        for row in rows:
            self.assertIn(row["status"], ("measured", "manual_only", "abstain"))
            self.assertEqual(row["label"], capabilities.LABEL[row["code"]])

    def test_summary_fields(self):
        summary = capabilities.summary()
        for key in ("supported_behaviors", "disabled_behaviors",
                    "abstain_behaviors", "behaviors", "model_version"):
            self.assertIn(key, summary)
        self.assertEqual(summary["supported_behaviors"], ["eating", "active"])


class ModelVersion(unittest.TestCase):
    def setUp(self):
        self.saved = os.environ.get(capabilities.MODEL_VERSION_ENV)

    def tearDown(self):
        os.environ.pop(capabilities.MODEL_VERSION_ENV, None)
        if self.saved is not None:
            os.environ[capabilities.MODEL_VERSION_ENV] = self.saved

    def test_unset_is_not_invented(self):
        os.environ.pop(capabilities.MODEL_VERSION_ENV, None)
        self.assertEqual(capabilities.model_version(), "unset")

    def test_env_override(self):
        os.environ[capabilities.MODEL_VERSION_ENV] = "behavior-prs3-native:224"
        self.assertEqual(capabilities.model_version(), "behavior-prs3-native:224")


class Thresholds(unittest.TestCase):
    KEYS = (thresholds.MODE_ENV, thresholds.MIN_ENV, thresholds.LOCAL_MIN_ENV)

    def setUp(self):
        self.saved = {key: os.environ.get(key) for key in self.KEYS}
        for key in self.KEYS:
            os.environ.pop(key, None)

    def tearDown(self):
        for key in self.KEYS:
            os.environ.pop(key, None)
            if self.saved.get(key) is not None:
                os.environ[key] = self.saved[key]

    def test_standard_defaults(self):
        self.assertEqual(thresholds.mode(), "standard")
        self.assertEqual(thresholds.min_confidence(), 0.5)
        self.assertEqual(thresholds.local_vision_min(), 0.8)

    def test_strict_mode_raises_the_api_gate(self):
        os.environ[thresholds.MODE_ENV] = "strict"
        self.assertEqual(thresholds.min_confidence(), 0.8)

    def test_invalid_mode_falls_back_to_standard(self):
        os.environ[thresholds.MODE_ENV] = "strictt"
        self.assertEqual(thresholds.mode(), "standard")
        self.assertEqual(thresholds.min_confidence(), 0.5)

    def test_explicit_env_wins_over_mode(self):
        os.environ[thresholds.MODE_ENV] = "strict"
        os.environ[thresholds.MIN_ENV] = "0.62"
        self.assertEqual(thresholds.min_confidence(), 0.62)

    def test_invalid_ratio_falls_back(self):
        for raw in ("abc", "0", "1.5", "-0.3"):
            os.environ[thresholds.MIN_ENV] = raw
            self.assertEqual(thresholds.min_confidence(), 0.5, raw)

    def test_local_gate_reads_its_own_env(self):
        os.environ[thresholds.LOCAL_MIN_ENV] = "0.7"
        self.assertEqual(thresholds.local_vision_min(), 0.7)

    def test_describe_exposes_the_operating_point(self):
        described = thresholds.describe()
        self.assertEqual(described["mode"], "standard")
        self.assertIn("min_confidence", described)
        self.assertIn("local_vision_min", described)


class Delegation(unittest.TestCase):
    def test_local_vision_gate_is_not_a_second_copy(self):
        """ai 里的闸门必须真的转发到 thresholds，否则又变成两处定义。"""
        saved = thresholds.local_vision_min
        try:
            thresholds.local_vision_min = lambda: 0.42
            self.assertEqual(ai._local_vision_min(), 0.42)
        finally:
            thresholds.local_vision_min = saved

    def test_provider_status_carries_capability_and_confidence(self):
        status = ai.provider_status()
        self.assertEqual(status["supported_behaviors"], ["eating", "active"])
        self.assertEqual(len(status["disabled_behaviors"]), 5)
        self.assertIn("confidence", status)
        self.assertIn("model_version", status)
        # 旧的 capabilities 字符串数组必须还在，前端在用它
        self.assertIsInstance(status["capabilities"], list)

    def test_provider_status_explains_no_visual_channel(self):
        saved = {key: os.environ.get(key) for key in ("ARK_API_KEY", "DASHSCOPE_API_KEY", "DEEPSEEK_API_KEY", "AI_PROVIDER", ai.LOCAL_VISION_ENV, "PAWNEWS_LOCAL_VISION_URL")}
        try:
            for key in saved:
                os.environ.pop(key, None)
            status = ai.provider_status()
            self.assertFalse(status["vision"])
            self.assertIn("不会分析上传画面", status["recognition_notice"])
        finally:
            for key, value in saved.items():
                os.environ.pop(key, None)
                if value is not None:
                    os.environ[key] = value

    def test_provider_status_warns_about_limited_visual_coverage(self):
        saved = {key: os.environ.get(key) for key in ("ARK_API_KEY", "DASHSCOPE_API_KEY", "DEEPSEEK_API_KEY", "AI_PROVIDER", ai.LOCAL_VISION_ENV, "PAWNEWS_LOCAL_VISION_URL")}
        try:
            for key in saved:
                os.environ.pop(key, None)
            os.environ["ARK_API_KEY"] = "test-key"
            os.environ["AI_PROVIDER"] = "ark"
            status = ai.provider_status()
            self.assertTrue(status["vision"])
            self.assertIn("有限跨域样本", status["recognition_notice"])
        finally:
            for key, value in saved.items():
                os.environ.pop(key, None)
                if value is not None:
                    os.environ[key] = value

    def test_text_provider_without_vision_model_is_not_reported_as_visual(self):
        saved = {key: os.environ.get(key) for key in ("ARK_API_KEY", "DASHSCOPE_API_KEY", "DEEPSEEK_API_KEY", "DEEPSEEK_VLM_MODEL", "AI_PROVIDER", ai.LOCAL_VISION_ENV, "PAWNEWS_LOCAL_VISION_URL")}
        try:
            for key in saved:
                os.environ.pop(key, None)
            os.environ["DEEPSEEK_API_KEY"] = "test-key"
            os.environ["AI_PROVIDER"] = "deepseek"
            status = ai.provider_status()
            self.assertFalse(status["vision"])
            self.assertEqual(status["vision_kind"], "none")
            self.assertIn("不会分析上传画面", status["recognition_notice"])
        finally:
            for key, value in saved.items():
                os.environ.pop(key, None)
                if value is not None:
                    os.environ[key] = value

    def test_demo_provider_does_not_claim_vision_from_an_unselected_provider_key(self):
        saved = {key: os.environ.get(key) for key in ("ARK_API_KEY", "DASHSCOPE_API_KEY", "DEEPSEEK_API_KEY", "AI_PROVIDER", ai.LOCAL_VISION_ENV, "PAWNEWS_LOCAL_VISION_URL")}
        try:
            for key in saved:
                os.environ.pop(key, None)
            os.environ["AI_PROVIDER"] = "demo"
            os.environ["ARK_API_KEY"] = "configured-but-unselected"
            status = ai.provider_status()
            self.assertFalse(status["vision"])
            self.assertEqual(status["vision_kind"], "none")
        finally:
            for key, value in saved.items():
                os.environ.pop(key, None)
                if value is not None:
                    os.environ[key] = value

    def test_cat_model_labels_are_documented_as_a_separate_experimental_scope(self):
        note = capabilities.DETAIL["eating"]["note"]
        self.assertIn("实验边车仅支持猫", note)
        self.assertIn("历史 PRS 狗样本", note)
        self.assertIn("grooming", note)
        self.assertIn("尚无跨域验证", note)


if __name__ == "__main__":
    unittest.main(verbosity=2)
