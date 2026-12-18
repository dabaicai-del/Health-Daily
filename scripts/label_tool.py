"""最小标注工具：本地网页播放片段、选行为码、标起止、导出评测清单。

## 为什么要有它

`docs/eval-protocol.md` 里的八类覆盖表有五类写着「未覆盖」。要让那五类有数字，
第一步是有人能**低成本地把片段标出来**。市面上的标注工具要么要装环境、要么要建数据库，
对一个两天要采 80 段的学生队来说都是负担。所以这里只做三件事：

1. 列出片段、播放、标起止与类别、保存；
2. 存成 append-only 的 `labels.jsonl`（不建库、不锁、坏了一行不影响其它行）；
3. 一键导出 `prepare_behavior_frames.py` 直接能吃的清单 CSV。

## 三条纪律

- **只读 `--clips` 目录内的文件**：媒体路由会解析成绝对路径并检查前缀，挡掉 `../` 穿越；
- **导出前校验**：行为码不在八类之内、起止时间非法、片段没标，一律在导出时列出而不是静默丢弃；
- **不编造 `reviewed`**：单人标注导出为 `false`。`reviewed=true` 只表示走完了双人复核，
  这件事工具不该替人决定。

## 跑法

  python scripts/label_tool.py --clips data/domain/clips --out data/domain --port 8020

浏览器打开 <http://127.0.0.1:8020>，标完后点「导出清单」，
或者直接访问 `/export.csv`。导出的清单里 `path` 相对 `--clips` 目录。
"""

from __future__ import annotations

import argparse
import csv
import json
import mimetypes
import re
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

#: 产品契约的八类行为码（与 backend/app/episodes.py 一致）
BEHAVIORS: tuple[str, ...] = (
    "drinking", "eating", "active", "low_activity",
    "scratching", "near_hazard", "vomiting", "unknown",
)

BEHAVIOR_LABEL = {
    "drinking": "饮水",
    "eating": "进食",
    "active": "活动中",
    "low_activity": "活动减少",
    "scratching": "频繁挠抓",
    "near_hazard": "靠近危险区",
    "vomiting": "疑似呕吐",
    "unknown": "未确认",
}

VIDEO_SUFFIXES = {".mp4", ".webm", ".mov", ".mkv", ".m4v"}
EXPORT_FIELDS = [
    "sample_id", "path", "label", "group_id", "species",
    "lighting", "camera", "start_sec", "duration_sec", "reviewed", "source_url", "license",
]


# ---------------------------------------------------------------- 片段发现


def discover_clips(root: Path, defaults: dict | None = None) -> list[dict]:
    """扫描目录里的视频。

    子目录名当作 `group_id`（同一只宠物 / 同一场采集必须同组，切分要按组隔离）。
    `lighting` / `camera` / `species` 由命令行默认值兜底 —— 它们是一次采集的常量，
    逐段编辑没有意义。
    """
    defaults = defaults or {}
    clips: list[dict] = []
    if not root.is_dir():
        return clips
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in VIDEO_SUFFIXES:
            continue
        relative = path.relative_to(root).as_posix()
        group = path.parent.name if path.parent != root else ""
        clips.append({
            "sample_id": path.stem,
            "path": relative,
            "group_id": group,
            "species": defaults.get("species", ""),
            "lighting": defaults.get("lighting", ""),
            "camera": defaults.get("camera", ""),
        })
    return clips


def load_labels(path: Path) -> dict[str, dict]:
    """读 append-only 的 jsonl，后写的覆盖先写的。坏行跳过并计数，不让一行脏数据堵死工具。"""
    labels: dict[str, dict] = {}
    if not path.exists():
        return labels
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        sample = record.get("sample_id")
        if sample:
            labels[sample] = record
    return labels


def validate_label(record: dict) -> list[str]:
    """返回问题列表；空列表表示合法。导出与保存共用同一套校验。"""
    problems: list[str] = []
    if not record.get("sample_id"):
        problems.append("缺少 sample_id")
    behavior = record.get("behavior")
    if behavior not in BEHAVIORS:
        problems.append(f"行为码不合法：{behavior!r}")
    if behavior == "unknown" and record.get("start") not in (None, 0, 0.0):
        problems.append("unknown 不应带起始时间")
    start = record.get("start")
    end = record.get("end")
    for name, value in (("start", start), ("end", end)):
        if value is None:
            continue
        if not isinstance(value, (int, float)) or value < 0:
            problems.append(f"{name} 必须是非负数字")
    if isinstance(start, (int, float)) and isinstance(end, (int, float)) and end < start:
        problems.append("结束时间早于起始时间")
    return problems


def merge_export(clips: list[dict], labels: dict[str, dict]) -> tuple[list[dict], list[str]]:
    """把片段与标注合成导出清单。返回 (行, 问题列表)。

    没标的片段**不出现在清单里**，但要写进问题列表 —— 静默少几行是最难查的错。
    """
    rows: list[dict] = []
    problems: list[str] = []
    for clip in clips:
        sample = clip["sample_id"]
        label = labels.get(sample)
        if not label:
            problems.append(f"{sample}：尚未标注，不会进入清单")
            continue
        issues = validate_label(label)
        if issues:
            problems.extend(f"{sample}：{issue}" for issue in issues)
            continue
        start = label.get("start")
        end = label.get("end")
        duration = round(float(end) - float(start), 3) if start is not None and isinstance(end, (int, float)) else ""
        rows.append({
            "sample_id": sample,
            "path": clip["path"],
            "label": label["behavior"],
            "group_id": clip.get("group_id", "") or sample,
            "species": clip.get("species", ""),
            "lighting": clip.get("lighting", ""),
            "camera": clip.get("camera", ""),
            "start_sec": start if start is not None else "",
            "duration_sec": duration,
            "reviewed": "false",     # 单人标注永远是 false；双人复核后由人改
            "source_url": clip.get("source_url", ""),
            "license": clip.get("license", "self-collected"),
        })
    return rows, problems


def to_csv(rows: list[dict]) -> str:
    import io

    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=EXPORT_FIELDS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue()


# ---------------------------------------------------------------- Range


def parse_range(header: str | None, size: int) -> tuple[int, int] | None:
    """解析 `Range: bytes=start-end`。

    视频要能拖动就必须支持它：Chrome 对 mp4 的 seek 依赖 206 分段响应，
    不给 Range 就会出现「进度条拖了但画面不动」—— 标注工具最忌讳这个。
    返回 None 表示按整段 200 返回。
    """
    if not header:
        return None
    matched = re.match(r"bytes=(\d*)-(\d*)$", header.strip())
    if not matched:
        return None
    head, tail = matched.groups()
    if head == "" and tail == "":
        return None
    if head == "":
        length = int(tail)
        if length <= 0:
            return None
        return max(0, size - length), size - 1
    start = int(head)
    end = int(tail) if tail else size - 1
    end = min(end, size - 1)
    if start > end or start >= size:
        return None
    return start, end


def resolve_inside(root: Path, relative: str) -> Path | None:
    """把 URL 路径解析成 root 内的真实文件；越界返回 None。"""
    root = root.resolve()
    target = (root / relative).resolve()
    if target == root or root not in target.parents:
        return None
    return target if target.is_file() else None


# ---------------------------------------------------------------- 服务


class Handler(BaseHTTPRequestHandler):
    server_version = "PawlogueLabel/1.0"

    # 由 serve() 注入
    clips_root: Path
    output_dir: Path
    clips: list[dict]
    page: Path
    reviewer: str

    def log_message(self, fmt: str, *args) -> None:  # noqa: A003
        print(f"[label] {self.address_string()} {fmt % args}")

    # -- 工具 ---------------------------------------------------------

    def _json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _labels_path(self) -> Path:
        return self.output_dir / "labels.jsonl"

    def _clip_state(self) -> dict:
        labels = load_labels(self._labels_path())
        return {
            "clips": [
                {**clip, "labeled": clip["sample_id"] in labels,
                 "behavior": labels.get(clip["sample_id"], {}).get("behavior", "")}
                for clip in self.clips
            ],
            "behaviors": [{"code": code, "label": BEHAVIOR_LABEL[code]} for code in BEHAVIORS],
            "reviewer": self.reviewer,
        }

    # -- 路由 ---------------------------------------------------------

    def do_GET(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            return self._page()
        if path == "/api/state":
            return self._json(self._clip_state())
        if path == "/export.csv":
            return self._export()
        if path.startswith("/media/"):
            return self._media(unquote(path[len("/media/"):]))
        return self._json({"error": "没有这个路径"}, HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:  # noqa: N802
        if urlparse(self.path).path != "/api/labels":
            return self._json({"error": "没有这个路径"}, HTTPStatus.NOT_FOUND)
        try:
            length = int(self.headers.get("Content-Length") or 0)
            payload = json.loads(self.rfile.read(length) or b"{}")
        except (ValueError, json.JSONDecodeError):
            return self._json({"error": "请求体不是合法 JSON"}, HTTPStatus.BAD_REQUEST)

        record = {
            "sample_id": payload.get("sample_id"),
            "behavior": payload.get("behavior"),
            "start": payload.get("start"),
            "end": payload.get("end"),
            "notes": payload.get("notes", ""),
            "reviewer": payload.get("reviewer") or self.reviewer,
            "saved_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        }
        issues = validate_label(record)
        if issues:
            return self._json({"error": "；".join(issues)}, HTTPStatus.BAD_REQUEST)

        self.output_dir.mkdir(parents=True, exist_ok=True)
        with self._labels_path().open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        return self._json({"ok": True, "saved": record["sample_id"]})

    # -- 具体响应 -----------------------------------------------------

    def _page(self) -> None:
        if not self.page.exists():
            return self._json({"error": f"缺少页面文件 {self.page}"}, HTTPStatus.INTERNAL_SERVER_ERROR)
        body = self.page.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _export(self) -> None:
        rows, problems = merge_export(self.clips, load_labels(self._labels_path()))
        body = to_csv(rows).encode("utf-8-sig")
        self.send_response(200)
        self.send_header("Content-Type", "text/csv; charset=utf-8")
        self.send_header("Content-Disposition", 'attachment; filename="manifest.csv"')
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        for problem in problems:
            print(f"[label] 导出提示：{problem}")

    def _media(self, relative: str) -> None:
        target = resolve_inside(self.clips_root, relative)
        if target is None:
            return self._json({"error": "片段不存在或超出片段目录"}, HTTPStatus.NOT_FOUND)

        size = target.stat().st_size
        content_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        window = parse_range(self.headers.get("Range"), size)
        if window is None:
            start, end = 0, size - 1
            status = HTTPStatus.OK
        else:
            start, end = window
            status = HTTPStatus.PARTIAL_CONTENT

        length = end - start + 1
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        if status == HTTPStatus.PARTIAL_CONTENT:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        with target.open("rb") as handle:
            handle.seek(start)
            remaining = length
            while remaining > 0:
                chunk = handle.read(min(65536, remaining))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    return
                remaining -= len(chunk)


def serve(clips_root: Path, output_dir: Path, *, port: int, host: str, reviewer: str,
          defaults: dict, page: Path) -> int:
    clips = discover_clips(clips_root, defaults)
    if not clips:
        print(f"在 {clips_root} 里没找到视频（{', '.join(sorted(VIDEO_SUFFIXES))}）")
        return 1
    output_dir.mkdir(parents=True, exist_ok=True)

    Handler.clips_root = clips_root
    Handler.output_dir = output_dir
    Handler.clips = clips
    Handler.page = page
    Handler.reviewer = reviewer

    server = ThreadingHTTPServer((host, port), Handler)
    print(f"已加载 {len(clips)} 段 · 标注写到 {output_dir / 'labels.jsonl'}")
    print(f"打开 http://{host}:{port}/  （Ctrl+C 停止）")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")
    finally:
        server.server_close()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="最小行为标注工具")
    parser.add_argument("--clips", required=True, help="片段目录；子目录名会作为 group_id")
    parser.add_argument("--out", default="data/domain", help="标注与清单输出目录")
    parser.add_argument("--port", type=int, default=8020)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--reviewer", default="anno-1", help="标注者标识，写进 labels.jsonl")
    parser.add_argument("--species", default="", choices=["", "cat", "dog"])
    parser.add_argument("--lighting", default="", help="day / dusk / night_ir")
    parser.add_argument("--camera", default="", help="overhead / side")
    parser.add_argument("--page", default="", help="页面文件，默认 tools/label/index.html")
    args = parser.parse_args()

    page = Path(args.page) if args.page else Path(__file__).resolve().parent.parent / "tools" / "label" / "index.html"
    return serve(
        Path(args.clips), Path(args.out), port=args.port, host=args.host,
        reviewer=args.reviewer,
        defaults={"species": args.species, "lighting": args.lighting, "camera": args.camera},
        page=page,
    )


if __name__ == "__main__":
    raise SystemExit(main())
