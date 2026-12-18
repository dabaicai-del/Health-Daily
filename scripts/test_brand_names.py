"""Guard the visible brand name against copy drift.

Run: python scripts/test_brand_names.py

The repository keeps its existing engineering identifiers (pawnews, cn.pawnews,
API paths, Android keystore DN) per docs/naming.md. This test only protects the
display name and the user-facing surfaces that are expected to follow it.
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FRONTEND = ROOT / "frontend"
OLD_DISPLAY_NAMES = ("爪讯", "PawNews", "Pawnews")


def read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


class BrandNames(unittest.TestCase):
    def test_web_surfaces_use_the_brand(self):
        html = read("frontend/index.html")
        self.assertIn("<title>Pawlogue｜微光·独白</title>", html)
        self.assertIn('name="apple-mobile-web-app-title" content="微光·独白"', html)

        manifest = json.loads(read("frontend/public/manifest.webmanifest"))
        self.assertEqual(manifest["name"], "Pawlogue｜微光·独白")
        self.assertEqual(manifest["short_name"], "微光·独白")

    def test_desktop_and_android_display_names(self):
        package = json.loads(read("desktop/package.json"))
        self.assertEqual(package["build"]["productName"], "Pawlogue｜微光·独白")
        main = read("desktop/main.js")
        self.assertIn("title: 'Pawlogue｜微光·独白'", main)
        self.assertIn("tray.setToolTip('Pawlogue｜微光·独白')", main)
        self.assertIn("label: '打开微光·独白'", main)

        strings = read("frontend/android/app/src/main/res/values/strings.xml")
        self.assertIn('<string name="app_name">微光·独白</string>', strings)
        self.assertIn('<string name="title_activity_main">微光·独白</string>', strings)
        capacitor = read("frontend/capacitor.config.ts")
        self.assertIn("appName: '微光·独白'", capacitor)

    def test_visible_copy_has_no_legacy_display_name(self):
        files = [
            "frontend/index.html",
            "frontend/public/manifest.webmanifest",
            "frontend/src/App.tsx",
            "frontend/src/pages/Tasks.tsx",
            "frontend/src/components/ContinuousObservation.tsx",
            "frontend/src/components/ErrorBoundary.tsx",
            "frontend/src/api/mock.ts",
            "desktop/main.js",
            "desktop/package.json",
            "backend/app/main.py",
            "backend/app/calendar.py",
            "backend/pack_entry.py",
            "README.md",
            "docs/design-system.md",
            "docs/desktop.md",
            "docs/mobile.md",
            "docs/behavior-experiment-plan.md",
            "frontend/src/assets/brand/README.md",
        ]
        for relative in files:
            text = read(relative)
            for old in OLD_DISPLAY_NAMES:
                self.assertNotIn(old, text, f"{relative} still contains {old!r}")

    def test_naming_doc_records_display_and_engineering_names(self):
        naming = read("docs/naming.md")
        self.assertIn("Pawlogue｜微光·独白", naming)
        self.assertIn("微光·独白", naming)
        self.assertIn("`pawnews`", naming)
        self.assertIn("Android 既有 keystore DN", naming)


if __name__ == "__main__":
    unittest.main(verbosity=2)
