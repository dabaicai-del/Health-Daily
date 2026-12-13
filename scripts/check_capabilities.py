"""能力契约检查：后端能力表与前端按钮清单必须是同一份。

跑法：`python scripts/check_capabilities.py`（不需要 torch、不需要网络）

## 为什么需要它

「能自动判定几类」这一个事实现在有两份拷贝：`backend/app/capabilities.py` 是权威，
`frontend/src/behaviors.ts` 是渲染按钮用的镜像。两份对不上时不会有任何报错 ——
页面会继续给一个系统其实判不出来的行为亮绿灯，而这正是审计里点名的"演示时承诺做不到的事"。

类型系统管不到跨语言，所以用脚本 + CI 管。
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app import capabilities  # noqa: E402

BEHAVIORS_TS = ROOT / "frontend" / "src" / "behaviors.ts"


def parse_frontend_list(source: str, name: str) -> list[str]:
    """从 behaviors.ts 里抠出某个导出的字符串数组。

    刻意按"声明 + 方括号字面量"解析，而不是 eval/执行 TS：这个脚本要在没有 node 的
    CI python job 里跑。解析失败时**报错而不是返回空**，否则契约检查会静默通过。
    """
    pattern = re.compile(
        rf"(?:export\s+)?const\s+{name}\s*(?::\s*[^=]+)?=\s*\[(.*?)\]",
        re.S,
    )
    matched = pattern.search(source)
    if not matched:
        raise SystemExit(f"在 {BEHAVIORS_TS.name} 里找不到 {name} 的数组声明，契约检查无法进行")
    values = re.findall(r"['\"]([a-z_]+)['\"]", matched.group(1))
    if not values:
        raise SystemExit(f"{BEHAVIORS_TS.name} 的 {name} 解析出 0 个值，检查格式是否变了")
    return values


def compare(label: str, backend: list[str], frontend: list[str]) -> list[str]:
    problems = []
    if sorted(backend) != sorted(frontend):
        only_backend = sorted(set(backend) - set(frontend))
        only_frontend = sorted(set(frontend) - set(backend))
        problems.append(
            f"{label} 不一致：后端独有 {only_backend or '无'}，前端独有 {only_frontend or '无'}\n"
            f"    后端 {sorted(backend)}\n    前端 {sorted(frontend)}"
        )
    elif backend != frontend:
        # 顺序不同不影响契约，但会让两处按钮排序不一致，提示一下
        print(f"[提示] {label} 顺序不同（不影响契约）：后端 {backend}，前端 {frontend}")
    return problems


def main() -> int:
    if not BEHAVIORS_TS.exists():
        raise SystemExit(f"找不到 {BEHAVIORS_TS}")
    source = BEHAVIORS_TS.read_text(encoding="utf-8")

    problems: list[str] = []
    measured_backend = capabilities.measured()
    manual_backend = capabilities.manual_only()

    problems += compare("能自动判定的行为",
                        measured_backend,
                        parse_frontend_list(source, "MEASURED_BEHAVIORS"))
    problems += compare("仅人工录入的行为",
                        manual_backend,
                        parse_frontend_list(source, "MANUAL_ONLY_BEHAVIORS"))

    # 兜底：两组合起来必须正好是八类去掉 unknown，不重不漏
    union = set(measured_backend) | set(manual_backend)
    expected = set(capabilities.BEHAVIORS) - {"unknown"}
    if union != expected:
        problems.append(f"能力表本身不自洽：并集 {sorted(union)} ≠ 八类去掉 unknown {sorted(expected)}")
    if union & {"unknown"}:
        problems.append("unknown 不能出现在判定或人工录入列表里（它是拒识出口）")

    if problems:
        print("能力契约不一致：")
        for item in problems:
            print(f"  - {item}")
        print("\n修法：改 backend/app/capabilities.py 后，同步 frontend/src/behaviors.ts 的两个数组。")
        return 1

    print(f"能力契约一致：能自动判定 {measured_backend}，仅人工录入 {manual_backend}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
