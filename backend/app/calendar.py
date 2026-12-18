"""iCalendar（.ics）导出：把一条照护任务写成日历事件。

## 为什么值得做

赛题 2 要"跨应用"。把一个照护任务放进用户自己的日历里，是最便宜的跨应用实证：
不需要任何第三方授权，导出的文件能在 Google Calendar / Outlook / Apple 日历里打开。

## 四个容易写错、写错就导入失败的地方

1. **换行必须是 CRLF**。RFC 5545 要求 `\\r\\n`；只写 `\\n` 时 Outlook 常常整份拒绝。
2. **75 字节折行**。注意是**字节**不是字符：一个汉字 3 字节，按字符折会把中文行写成
   200 多字节，Google 会截断或拒绝。折行后续行以单个空格开头。
3. **转义顺序**。反斜杠要先转，再转 `;` `,` 和换行；反过来会把 `\\\\n` 变成 `\\\\\\n`。
4. **DTSTART 带 TZID 就要有 VTIMEZONE**。不熟悉 `Asia/Shanghai` 的客户端会退化成浮动时间，
   导入后差 8 小时。

## 为什么用固定 +08:00 而不是 zoneinfo

中国大陆 1991 年后无夏令时，`Asia/Shanghai` 恒为 +08:00。用固定偏移就**不依赖 tzdata**
—— Windows 上 `zoneinfo` 常常找不到时区库，会让整个导出在答辩现场失败。VTIMEZONE 里也
按固定 +0800 写，与换算逻辑保持一致。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

CN_TZ = timezone(timedelta(hours=8))
TZID = "Asia/Shanghai"
#: 产品时区固定 UTC+8（见 docs/api.md「时间」一节），导出与之一致
PRODID = "-//Pawlogue//宠物远程照护//CN"

MAX_OCTETS = 75


def escape_text(value: str) -> str:
    """按 RFC 5545 3.3.11 转义。反斜杠必须最先处理。"""
    text = str(value or "")
    text = text.replace("\\", "\\\\")
    text = text.replace(";", "\\;").replace(",", "\\,")
    text = text.replace("\r\n", "\\n").replace("\n", "\\n").replace("\r", "\\n")
    return text


def fold_line(line: str) -> str:
    """按 75 字节折行，续行前缀一个空格。绝不在多字节字符中间切断。"""
    encoded = line.encode("utf-8")
    if len(encoded) <= MAX_OCTETS:
        return line
    parts: list[str] = []
    chunk = bytearray()
    limit = MAX_OCTETS
    for char in line:
        piece = char.encode("utf-8")
        if len(chunk) + len(piece) > limit:
            parts.append(chunk.decode("utf-8"))
            chunk = bytearray()
            # 续行前面要加一个空格，所以内容只剩 74 字节
            limit = MAX_OCTETS - 1
        chunk.extend(piece)
    if chunk:
        parts.append(chunk.decode("utf-8"))
    return "\r\n ".join(parts)


def parse_due(task: dict) -> datetime:
    """把任务里的 `due_at`（ISO 8601，UTC，`Z` 结尾）解析成 UTC 时间。"""
    raw = str(task.get("due_at") or "").strip()
    if not raw:
        raise ValueError("任务缺少 due_at，无法写入日历")
    try:
        moment = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"due_at 不是合法 ISO 8601 时间：{raw}") from exc
    if moment.tzinfo is None:
        # 无时区的时间不能猜，猜错就是 8 小时
        raise ValueError(f"due_at 缺少时区：{raw}")
    return moment.astimezone(timezone.utc)


def _stamp(moment: datetime) -> str:
    return moment.strftime("%Y%m%dT%H%M%S")


def build_ics(task: dict, *, now: datetime | None = None) -> str:
    """把任务字典渲染成一份完整的 .ics 文本。

    抛 `ValueError` 表示任务数据不足以生成日历（缺 due_at、时间非法）。
    """
    due = parse_due(task)
    duration_min = int(task.get("duration_min") or 0)
    if duration_min <= 0:
        raise ValueError("任务缺少有效的 duration_min")

    task_id = str(task.get("task_id") or "").strip()
    if not task_id:
        raise ValueError("任务缺少 task_id，无法生成稳定的 UID")

    label = task.get("label") or "照护任务"
    reason = task.get("reason") or ""
    generated_at = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    local_due = due.astimezone(CN_TZ)

    description = reason
    if task.get("visibility") == "timer_only":
        description = f"{reason}\n（此任务仅计时，无法由画面自动判定完成）".strip()

    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:" + escape_text(PRODID),
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "BEGIN:VTIMEZONE",
        f"TZID:{TZID}",
        "BEGIN:STANDARD",
        "DTSTART:19700101T000000",
        "TZOFFSETFROM:+0800",
        "TZOFFSETTO:+0800",
        "TZNAME:CST",
        "END:STANDARD",
        "END:VTIMEZONE",
        "BEGIN:VEVENT",
        # UID 要稳定且唯一：同一个任务重复导出应当视为同一事件
        f"UID:{escape_text(task_id)}@pawnews.local",
        f"DTSTAMP:{_stamp(generated_at)}Z",
        f"DTSTART;TZID={TZID}:{_stamp(local_due)}",
        f"DURATION:PT{duration_min}M",
        f"SUMMARY:{escape_text('照护任务：' + str(label))}",
        f"DESCRIPTION:{escape_text(description)}",
        "STATUS:CONFIRMED",
        "TRANSP:OPAQUE",
        "END:VEVENT",
        "END:VCALENDAR",
    ]

    body = "\r\n".join(fold_line(line) for line in lines)
    return body + "\r\n"
