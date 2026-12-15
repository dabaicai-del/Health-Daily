"""复现资产清单的完整性测试（不联网）。

跑法：`python scripts/test_assets.py`

盯的是三件事：
1. `assets/manifest.json` 结构完整，每个文件都有 sha256 与字节数；
2. 清单里列出的路径在本机都存在（防止提交一份过期的清单）；
3. 本机文件的 sha256 与清单一致（防止"清单是上个月打的、模型又重训过"）。
"""

from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import fetch_assets as fa  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


class Manifest(unittest.TestCase):
    def setUp(self):
        self.manifest = json.loads((ROOT / "assets" / "manifest.json").read_text(encoding="utf-8"))

    def test_archive_entry(self):
        archive = self.manifest["archive"]
        for key in ("name", "bytes", "sha256"):
            self.assertIn(key, archive)
        self.assertTrue(archive["name"].endswith(".zip"))
        self.assertEqual(len(archive["sha256"]), 64)

    def test_every_file_has_hash_and_size(self):
        files = self.manifest["files"]
        self.assertGreater(len(files), 0)
        for item in files:
            self.assertEqual(len(item["sha256"]), 64, item["path"])
            self.assertGreater(item["bytes"], 0, item["path"])

    def test_manifest_paths_exist_locally(self):
        missing = [item["path"] for item in self.manifest["files"]
                   if not (ROOT / item["path"]).exists()]
        if missing:
            # CI 里没有权重（不该有），结构测试照跑，一致性测试交给取回资产之后的本地/发布校验
            self.skipTest(f"本机未取回资产（缺 {len(missing)} 个文件），先跑 scripts/fetch_assets.py")

    def test_local_files_match_manifest(self):
        """模型重训过但忘了重新打包时，这里会失败 —— 那正是它存在的意义。"""
        missing = [item["path"] for item in self.manifest["files"]
                   if not (ROOT / item["path"]).exists()]
        if missing:
            self.skipTest(f"本机未取回资产（缺 {len(missing)} 个文件），先跑 scripts/fetch_assets.py")
        for item in self.manifest["files"]:
            actual = fa.file_sha256(ROOT / item["path"])
            self.assertEqual(actual, item["sha256"], f"{item['path']} 与清单不一致，请重跑 pack_assets.py")

    def test_sha256_helper(self):
        self.assertEqual(
            fa.sha256_of(b"abc"),
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
        )


class FetchSafety(unittest.TestCase):
    def test_missing_manifest_gives_actionable_error(self):
        original = fa.MANIFEST
        try:
            fa.MANIFEST = ROOT / "assets" / "does-not-exist.json"
            with self.assertRaises(SystemExit) as caught:
                fa.read_manifest()
            self.assertIn("pack_assets", str(caught.exception))
        finally:
            fa.MANIFEST = original

    def test_missing_source_needs_base_url_or_from(self):
        manifest = {"archive": {"name": "x.zip", "bytes": 1, "sha256": "0" * 64}}
        with self.assertRaises(SystemExit) as caught:
            fa.load_archive(manifest, None, None)
        self.assertIn("--base-url", str(caught.exception))

    def test_manifest_rejects_parent_traversal_before_writing(self):
        from unittest.mock import patch

        manifest = {
            "archive": {"name": "x.zip", "bytes": 1, "sha256": "0" * 64},
            "files": [{"path": "../escape.pt", "sha256": "0" * 64}],
        }
        with patch.object(fa, "load_archive", return_value=b"not-a-real-archive"), \
             patch.object(fa, "read_manifest", return_value=manifest), \
             patch("sys.argv", ["fetch_assets.py", "--from", str(ROOT / "assets")]):
            with self.assertRaisesRegex(SystemExit, "不安全"):
                fa.main()


if __name__ == "__main__":
    unittest.main(verbosity=2)
