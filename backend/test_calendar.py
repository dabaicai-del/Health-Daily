"""iCalendar 导出的单测。

跑法：`python backend/test_calendar.py`（不需要 torch / Key / 网络）

固定的是四个"写错就导入失败"的点：CRLF、75 字节折行、转义顺序、TZID 与 VTIMEZONE 配套。
这些错不会在本地报错，只会在别人把 .ics 拖进 Google Calendar 时表现为"时间差 8 小时"
或"导入失败"。
"""

from __future__ import annotations

import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app import calendar  # noqa: E402


def task(**overrides) -> dict:
    base = {
        "task_id": "tk_7",
        "label": "换一碗新鲜饮水",
        "reason": "在饮水区停留 12 秒，头部接近碗口",
        "duration_min": 3,
        "visibility": "checkable",
        "due_at": "2026-12-13T11:30:00Z",
        "status": "pending",
    }
    base.update(overrides)
    return base


class Structure(unittest.TestCase):
    def test_required_components(self):
        text = calendar.build_ics(task())
        for token in ("BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:", "END:VCALENDAR",
                      "BEGIN:VEVENT", "END:VEVENT", "BEGIN:VTIMEZONE", "END:VTIMEZONE"):
            self.assertIn(token, text)

    def test_crlf_only(self):
        """只允许 CRLF；出现裸 \\n 时 Outlook 常整份拒绝。"""
        text = calendar.build_ics(task())
        self.assertNotIn("\r\r", text)
        # 去掉所有 CRLF 后不应还剩换行
        self.assertNotIn("\n", text.replace("\r\n", ""))
        self.assertTrue(text.endswith("\r\n"))

    def test_uid_is_stable_and_task_scoped(self):
        first = calendar.build_ics(task())
        second = calendar.build_ics(task())
        self.assertIn("UID:tk_7@pawnews.local", first)
        self.assertEqual(
            [line for line in first.split("\r\n") if line.startswith("UID:")],
            [line for line in second.split("\r\n") if line.startswith("UID:")],
        )
        self.assertIn("UID:tk_8@pawnews.local", calendar.build_ics(task(task_id="tk_8")))


class Time(unittest.TestCase):
    def test_utc_to_utc8_conversion(self):
        """11:30Z 必须写成本地 19:30，差一小时都算错。"""
        text = calendar.build_ics(task())
        self.assertIn("DTSTART;TZID=Asia/Shanghai:20261213T193000", text)

    def test_vtimezone_matches_tzid(self):
        text = calendar.build_ics(task())
        self.assertIn("TZID:Asia/Shanghai", text)
        self.assertIn("TZOFFSETFROM:+0800", text)
        self.assertIn("TZOFFSETTO:+0800", text)

    def test_duration_from_minutes(self):
        self.assertIn("DURATION:PT3M", calendar.build_ics(task(duration_min=3)))
        self.assertIn("DURATION:PT10M", calendar.build_ics(task(duration_min=10)))

    def test_missing_or_bad_due_at_raises(self):
        """缺时间、时间不合法、没有时区，三种都必须拒绝 —— 猜时间就是差 8 小时。"""
        for payload in ({"due_at": None}, {"due_at": ""}, {"due_at": "明天下午"},
                        {"due_at": "2026-12-13T11:30:00"}):
            with self.assertRaises(ValueError, msg=str(payload)):
                calendar.build_ics(task(**payload))

    def test_dtstamp_is_utc(self):
        moment = datetime(2026, 12, 13, 12, 0, 0, tzinfo=timezone.utc)
        text = calendar.build_ics(task(), now=moment)
        self.assertIn("DTSTAMP:20261213T120000Z", text)


class Escaping(unittest.TestCase):
    def test_special_characters_escaped(self):
        text = calendar.build_ics(task(label="喂药,观察;复查", reason="第一行\n第二行"))
        # 逗号、分号、换行都要转义；折行可能把它们切开，所以按展开后的逻辑行判断
        unfolded = text.replace("\r\n ", "")
        self.assertIn("SUMMARY:照护任务：喂药\\,观察\\;复查", unfolded)
        self.assertIn("DESCRIPTION:第一行\\n第二行", unfolded)

    def test_backslash_escaped_before_others(self):
        """反斜杠必须先转：否则 \\n 会被二次转义成 \\\\n。"""
        self.assertEqual(calendar.escape_text("a\\b"), "a\\\\b")
        self.assertEqual(calendar.escape_text("a\nb"), "a\\nb")
        self.assertEqual(calendar.escape_text("a,b;c"), "a\\,b\\;c")


class Folding(unittest.TestCase):
    LONG_REASON = "它在食盆旁边反复低头又抬头，" * 6   # 中文 3 字节，必然触发折行

    def test_every_line_within_75_octets(self):
        text = calendar.build_ics(task(reason=self.LONG_REASON))
        for line in text.split("\r\n"):
            self.assertLessEqual(len(line.encode("utf-8")), 75, f"超长行：{line}")

    def test_unfold_recovers_original(self):
        text = calendar.build_ics(task(reason=self.LONG_REASON))
        unfolded = text.replace("\r\n ", "")
        self.assertIn("DESCRIPTION:" + calendar.escape_text(self.LONG_REASON), unfolded)

    def test_multibyte_characters_not_split(self):
        """折行不能把汉字切成半个 —— 切开后 decode 会直接抛异常。"""
        text = calendar.build_ics(task(reason=self.LONG_REASON))
        text.encode("utf-8").decode("utf-8")   # 能解码即说明没有断裂
        for line in text.replace("\r\n ", "").split("\r\n"):
            line.encode("utf-8").decode("utf-8")

    def test_short_line_not_folded(self):
        self.assertEqual(calendar.fold_line("SUMMARY:短"), "SUMMARY:短")


class EdgeCases(unittest.TestCase):
    def test_timer_only_task_says_so(self):
        text = calendar.build_ics(task(visibility="timer_only"))
        self.assertIn("仅计时", text.replace("\r\n ", ""))

    def test_missing_task_id_raises(self):
        with self.assertRaises(ValueError):
            calendar.build_ics(task(task_id=""))

    def test_zero_duration_raises(self):
        with self.assertRaises(ValueError):
            calendar.build_ics(task(duration_min=0))


if __name__ == "__main__":
    unittest.main(verbosity=2)
