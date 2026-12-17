"""Tests for public-video manifest validation and license provenance."""
from __future__ import annotations

import csv
import importlib.util
import tempfile
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().with_name("prepare_public_pet_eval.py")
SPEC = importlib.util.spec_from_file_location("prepare_public_pet_eval", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


class ManifestPreparation(unittest.TestCase):
    def test_manifest_records_license_and_unreviewed_state_without_downloading(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source.csv"
            output = root / "prepared"
            with source.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=MODULE.FIELDS[:-1])
                writer.writeheader()
                writer.writerow({
                    "sample_id": "cat-walk-1", "path": "", "label": "active",
                    "group_id": "pexels-123", "species": "cat",
                    "source_url": "https://example.invalid/video/123",
                    "license": "Pexels License", "license_url": "https://www.pexels.com/license/",
                    "reviewed": "false",
                })
            original_argv = __import__("sys").argv
            try:
                __import__("sys").argv = [str(MODULE_PATH), str(source), "--out", str(output)]
                self.assertEqual(MODULE.main(), 0)
            finally:
                __import__("sys").argv = original_argv
            with (output / "manifest.csv").open(encoding="utf-8-sig", newline="") as handle:
                prepared = next(csv.DictReader(handle))
            self.assertEqual(prepared["license_url"], "https://www.pexels.com/license/")
            self.assertEqual(prepared["reviewed"], "false")
            self.assertEqual(prepared["sha256"], "")

    def test_same_video_group_cannot_have_conflicting_clip_labels(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source.csv"
            with source.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=MODULE.FIELDS[:-1])
                writer.writeheader()
                for sample, label in (("clip-a", "active"), ("clip-b", "resting")):
                    writer.writerow({
                        "sample_id": sample, "path": "", "label": label,
                        "group_id": "same-video", "species": "cat",
                        "source_url": f"https://example.invalid/{sample}",
                        "license": "Pexels License", "license_url": "https://www.pexels.com/license/",
                        "reviewed": "false",
                    })
            original_argv = __import__("sys").argv
            try:
                __import__("sys").argv = [str(MODULE_PATH), str(source), "--out", str(root / "out")]
                with self.assertRaises(SystemExit) as result:
                    MODULE.main()
                self.assertEqual(result.exception.code, 2)
            finally:
                __import__("sys").argv = original_argv


if __name__ == "__main__":
    unittest.main(verbosity=2)
