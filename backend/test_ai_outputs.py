"""AI 任务编排与今日小结的结构化输出测试。

跑法：`python backend/test_ai_outputs.py`（不联网、不需要 Key、不需要相机）
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app import ai  # noqa: E402


class PlanOutputTests(unittest.TestCase):
    def context(self) -> dict:
        return {
            "pet": {"name": "团子", "species": "cat", "age_years": 3},
            "now": "21:10",
            "coverage": "自动识别只覆盖：进食、活动中；未覆盖的行为没有记录不代表没有发生。",
            "events": [{
                "event_id": "ev_1",
                "when": "14:20",
                "behavior_code": "eating",
                "behavior_label": "进食",
                "bucket": "watch",
                "source_label": "本机或手机摄像头",
                "confidence": 0.86,
                "simulated": False,
                "reason": "食盆边低头进食",
                "suggested_action_ids": ["care_feed"],
            }],
            "anomalies": [],
            "pending": 0,
            "done": 0,
            "skipped": 0,
            "done_actions": [],
            "skipped_actions": [],
            "unavailable_actions": [],
            "recent_feedback": ["按量喂食：完成 1 次，略过 0 次"],
            "recent_behaviors": "最近 7 天识别记录：进食 2 条、活动中 1 条",
            "library": [{
                "action_id": "care_feed",
                "title": "按量喂食",
                "duration_min": 3,
                "tags": ["进食"],
                "steps": ["按平时份量取粮", "确认食盆干净", "记录本次喂食时间"],
            }],
        }

    def test_returns_detail_and_evidence_and_sends_specific_context(self):
        response = {
            "tasks": [{
                "action_id": "care_feed",
                "reason": "14:20 有进食记录，今天这餐需要核对",
                "detail": "先确认食盆余量，再按平时份量喂食",
                "window": "soon",
                "priority": 1,
                "evidence_event_ids": ["ev_1"],
            }]
        }
        with patch.object(ai, "_detect_provider", return_value="deepseek"), \
                patch.object(ai, "_chat", return_value=json.dumps(response)) as chat:
            result = ai.plan_tasks(self.context())

        self.assertEqual(result[0]["detail"], "先确认食盆余量，再按平时份量喂食")
        self.assertEqual(result[0]["window"], "soon")
        self.assertEqual(result[0]["evidence_event_ids"], ["ev_1"])
        self.assertGreaterEqual(chat.call_args.kwargs["max_tokens"], 1000)
        user = chat.call_args.args[0][1]["content"]
        for fact in ("21:10", "14:20", "食盆边低头进食", "步骤：", "按量喂食：完成 1 次", "30 分钟内", "最近 7 天识别记录"):
            self.assertIn(fact, user)

    def test_drops_unknown_evidence_and_already_handled_actions(self):
        response = {
            "tasks": [
                {
                    "action_id": "care_feed",
                    "reason": "今天进食了",
                    "detail": "先确认食盆余量",
                    "priority": 1,
                    "evidence_event_ids": ["ev_missing"],
                },
                {
                    "action_id": "care_play",
                    "reason": "今天活动了",
                    "detail": "陪玩十分钟",
                    "priority": 2,
                    "evidence_event_ids": ["ev_1"],
                },
            ]
        }
        context = self.context()
        context["library"].append({
            "action_id": "care_play",
            "title": "陪玩十分钟",
            "duration_min": 10,
            "tags": ["陪伴"],
            "steps": ["取出玩具", "互动十分钟"],
        })
        context["unavailable_actions"] = ["care_play"]
        with patch.object(ai, "_detect_provider", return_value="deepseek"), \
                patch.object(ai, "_chat", return_value=json.dumps(response)):
            result = ai.plan_tasks(context)

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["action_id"], "care_feed")
        self.assertEqual(result[0]["evidence_event_ids"], [])

    def test_forbidden_medical_wording_rejects_the_batch(self):
        response = {
            "tasks": [{
                "action_id": "care_feed",
                "reason": "今天进食了",
                "detail": "需要服用药物",
                "priority": 1,
                "evidence_event_ids": [],
            }]
        }
        with patch.object(ai, "_detect_provider", return_value="deepseek"), \
                patch.object(ai, "_chat", return_value=json.dumps(response)):
            self.assertIsNone(ai.plan_tasks(self.context()))


class CareAdviceOutputTests(unittest.TestCase):
    def context(self) -> dict:
        return {
            "pet": {"name": "团子", "species": "cat", "breed": "中华田园猫", "age_years": 3},
            "now": "21:10",
            "coverage": "自动识别只覆盖：进食、活动中；未覆盖的行为没有记录不代表没有发生。",
            "events": [{
                "event_id": "ev_1",
                "when": "14:20",
                "behavior_code": "eating",
                "behavior_label": "进食",
                "bucket": "watch",
                "source_label": "本机或手机摄像头",
                "confidence": 0.86,
                "simulated": False,
                "reason": "食盆边低头进食",
                "suggested_action_ids": ["care_feed"],
            }],
            "anomalies": [],
            "pending": 0,
            "done": 1,
            "skipped": 0,
            "done_actions": ["按量喂食"],
            "skipped_actions": [],
            "recent_feedback": [],
            "recent_behaviors": "最近 7 天识别记录：进食 2 条、活动中 1 条",
            "actions": ["换一碗新鲜水", "按量喂食", "陪玩十分钟"],
        }

    def test_returns_evidence_and_missing_sections(self):
        response = {
            "headline": "今天有 1 条可确认记录",
            "observations": ["14:20 在食盆边进食，来自本机摄像头"],
            "missing": ["饮水等行为尚未自动覆盖"],
            "advice": "先确认食盆余量，再把水碗换成新鲜水",
            "note": "今天能确认进食，但还不能判断饮水；按一次只调整一处的节奏继续观察。",
        }
        with patch.object(ai, "_detect_provider", return_value="deepseek"), \
                patch.object(ai, "_chat", return_value=json.dumps(response)) as chat:
            result = ai.care_advice(self.context())

        self.assertEqual(result["observations"], ["14:20 在食盆边进食，来自本机摄像头"])
        self.assertEqual(result["missing"], ["饮水等行为尚未自动覆盖"])
        self.assertGreaterEqual(chat.call_args.kwargs["max_tokens"], 800)
        user = chat.call_args.args[0][1]["content"]
        for fact in ("14:20", "食盆边低头进食", "完成动作：", "自动识别只覆盖", "最近 7 天识别记录"):
            self.assertIn(fact, user)

    def test_empty_observations_without_events_gets_a_truthful_placeholder(self):
        response = {
            "headline": "今天还没有可确认的记录",
            "observations": [],
            "missing": ["饮水等行为尚未自动覆盖"],
            "advice": "先做一次观察并记录",
            "note": "今天缺记录，先补一次观察。",
        }
        context = self.context()
        context["events"] = []
        with patch.object(ai, "_detect_provider", return_value="deepseek"), \
                patch.object(ai, "_chat", return_value=json.dumps(response)):
            result = ai.care_advice(context)

        self.assertEqual(result["observations"], ["今天还没有可确认的行为记录"])

    def test_system_style_observations_are_not_shown_to_the_owner(self):
        response = {
            "headline": "今天还没有可确认的记录",
            "observations": ["22:57 生成小结时事件列表为空，没有进食或活动记录（系统记录）"],
            "missing": ["饮水等行为尚未自动覆盖"],
            "advice": "先做一次观察并记录",
            "note": "今天缺记录，先补一次观察。",
        }
        context = self.context()
        context["events"] = []
        with patch.object(ai, "_detect_provider", return_value="deepseek"), \
                patch.object(ai, "_chat", return_value=json.dumps(response)):
            result = ai.care_advice(context)

        self.assertEqual(result["observations"], ["今天还没有可确认的行为记录"])

    def test_rejects_output_without_observations_or_with_diagnosis(self):
        no_observations = {
            "headline": "今天", "advice": "继续观察", "note": "记录还少。", "missing": [],
        }
        with patch.object(ai, "_detect_provider", return_value="deepseek"), \
                patch.object(ai, "_chat", return_value=json.dumps(no_observations)):
            self.assertIsNone(ai.care_advice(self.context()))

        forbidden = {
            "headline": "今天",
            "observations": ["14:20 进食"],
            "missing": [],
            "advice": "需要服用药物",
            "note": "继续观察。",
        }
        with patch.object(ai, "_detect_provider", return_value="deepseek"), \
                patch.object(ai, "_chat", return_value=json.dumps(forbidden)):
            self.assertIsNone(ai.care_advice(self.context()))


if __name__ == "__main__":
    unittest.main(verbosity=2)
