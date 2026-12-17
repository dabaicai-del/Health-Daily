"""应用图标资产自测：每个平台的文件和尺寸必须对得上。

跑法：python scripts/test_app_icons.py
"""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
FRONTEND = ROOT / "frontend"
PUBLIC = FRONTEND / "public"
RES = FRONTEND / "android" / "app" / "src" / "main" / "res"
DESKTOP = ROOT / "desktop"


def image_size(path: Path) -> tuple[int, int]:
    with Image.open(path) as image:
        return image.size


class AppIcons(unittest.TestCase):
    def test_web_icons_have_exact_sizes(self):
        expected = {
            "pwa-192.png": (192, 192),
            "pwa-512.png": (512, 512),
            "pwa-maskable-512.png": (512, 512),
            "apple-touch-icon.png": (180, 180),
            "favicon-16.png": (16, 16),
            "favicon-32.png": (32, 32),
            "favicon-48.png": (48, 48),
        }
        for name, size in expected.items():
            self.assertEqual(image_size(PUBLIC / name), size, name)
        with Image.open(PUBLIC / "favicon.ico") as ico:
            self.assertEqual(ico.size, (48, 48))
            self.assertTrue({(16, 16), (32, 32), (48, 48)}.issubset(ico.ico.sizes()))

    def test_browser_tab_uses_the_icon(self):
        html = (FRONTEND / "index.html").read_text(encoding="utf-8")
        for href in (
            "/favicon.ico",
            "/favicon-16.png",
            "/favicon-32.png",
            "/favicon-48.png",
            "/apple-touch-icon.png",
        ):
            self.assertIn(f'href="{href}"', html)
        self.assertNotIn('id="app-icon"', html)

    def test_manifest_icons_resolve(self):
        manifest = json.loads((PUBLIC / "manifest.webmanifest").read_text(encoding="utf-8"))
        for entry in manifest["icons"]:
            path = PUBLIC / entry["src"].lstrip("/")
            self.assertTrue(path.is_file(), entry["src"])
            width, height = map(int, entry["sizes"].split("x"))
            self.assertEqual(image_size(path), (width, height), entry["src"])

    def test_android_icons_cover_every_density(self):
        densities = {"mdpi": 1, "hdpi": 1.5, "xhdpi": 2, "xxhdpi": 3, "xxxhdpi": 4}
        for name, scale in densities.items():
            folder = RES / f"mipmap-{name}"
            legacy = (round(48 * scale), round(48 * scale))
            adaptive = (round(108 * scale), round(108 * scale))
            self.assertEqual(image_size(folder / "ic_launcher.png"), legacy, name)
            self.assertEqual(image_size(folder / "ic_launcher_round.png"), legacy, name)
            self.assertEqual(image_size(folder / "ic_launcher_foreground.png"), adaptive, name)
        background = (RES / "values" / "ic_launcher_background.xml").read_text(encoding="utf-8").upper()
        self.assertIn("#1C332B", background)
        adaptive = (RES / "mipmap-anydpi-v26" / "ic_launcher.xml").read_text(encoding="utf-8")
        self.assertIn("@color/ic_launcher_background", adaptive)
        self.assertIn("@mipmap/ic_launcher_foreground", adaptive)

    def test_desktop_shortcut_configuration(self):
        self.assertEqual(image_size(DESKTOP / "assets" / "icon.png"), (512, 512))
        self.assertEqual(image_size(DESKTOP / "assets" / "tray.png"), (32, 32))
        with Image.open(DESKTOP / "assets" / "icon.ico") as ico:
            self.assertIn((256, 256), ico.ico.sizes())
        package = json.loads((DESKTOP / "package.json").read_text(encoding="utf-8"))
        self.assertEqual(package["build"]["win"]["icon"], "assets/icon.ico")
        main = (DESKTOP / "main.js").read_text(encoding="utf-8")
        self.assertRegex(main, re.escape("icon: path.join(__dirname, 'assets', 'icon.png')"))

    def test_service_worker_uses_current_brand_icons(self):
        worker = (PUBLIC / "sw.js").read_text(encoding="utf-8")
        for path in ("/favicon-48.png", "/favicon-32.png", "/apple-touch-icon.png"):
            self.assertIn(path, worker)
        version = re.search(r"const CACHE_VERSION = (\d+)", worker)
        self.assertIsNotNone(version)
        self.assertGreaterEqual(int(version.group(1)), 3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
