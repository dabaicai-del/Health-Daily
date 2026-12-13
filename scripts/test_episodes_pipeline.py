"""负例测试：**静息片段不能产出事件**。

跑法：`python scripts/test_episodes_pipeline.py`

这是误报治理的底线。本机基线只会把 `active` 映射为产品行为码，`resting` 与
`eating_drinking` 一律映射成 `unknown`（拒识），状态机对 `unknown` 永不开段。
这条链路一旦被改坏，产品就会在猫睡觉时报警 —— 而且不会报错，只会安静地误报。

`docs/results.md` 2.6 试过三种误报修法都不成立，所以这条测试守的不是"阈值调对了"，
而是"映射与状态机的底线还在"。
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "backend"))

from app import episodes as ep  # noqa: E402
from build_episodes import UPSTREAM_TO_CODE  # noqa: E402


def series(code: str, confidence: float, frames: int, span: float) -> list[ep.RawPrediction]:
    """按真实时长铺开的一段判定，与 build_episodes 的口径一致。"""
    return [
        ep.RawPrediction(round(span * index / max(frames - 1, 1), 3), code, confidence, f"f{index}")
        for index in range(frames)
    ]


class Mapping(unittest.TestCase):
    def test_resting_maps_to_abstain(self):
        self.assertEqual(UPSTREAM_TO_CODE["resting"], "unknown")

    def test_eating_drinking_maps_to_eating(self):
        # 合并类，不能拆成 drinking —— 拆了就是编造
        self.assertEqual(UPSTREAM_TO_CODE["eating_drinking"], "eating")

    def test_active_maps_to_active(self):
        self.assertEqual(UPSTREAM_TO_CODE["active"], "active")


class NegativeCase(unittest.TestCase):
    def test_resting_clip_produces_no_episode(self):
        """10 秒静息片段：模型每帧都很确定地判「趴卧」，但一条事件都不该出。"""
        predictions = series(UPSTREAM_TO_CODE["resting"], 0.95, frames=12, span=10.0)
        self.assertEqual(ep.build_from_series(predictions), [])

    def test_unknown_confidence_does_not_open(self):
        """证据不足（unknown）也不能开段，哪怕置信度写得很高。"""
        predictions = series("unknown", 0.99, frames=12, span=10.0)
        self.assertEqual(ep.build_from_series(predictions), [])

    def test_active_control_still_fires(self):
        """正对照：同样的构造换成 active 必须出事件，否则上面的负例测试是假通过。"""
        predictions = series(UPSTREAM_TO_CODE["active"], 0.95, frames=12, span=10.0)
        episodes = ep.build_from_series(predictions)
        self.assertEqual(len(episodes), 1)
        self.assertEqual(episodes[0].behavior, "active")

    def test_short_resting_burst_cannot_sneak_through(self):
        """静息片段里偶发几帧高置信 resting/unknown —— 仍然不能出事件。"""
        quiet = series(UPSTREAM_TO_CODE["resting"], 0.95, frames=6, span=5.0)
        burst = series("unknown", 0.99, frames=3, span=1.5)
        self.assertEqual(ep.build_from_series(quiet + burst), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
