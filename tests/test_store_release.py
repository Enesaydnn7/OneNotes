"""Chrome Web Store'a liste dışı yayın için gerekenler (v2.39.0)."""

import json
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

import main

ROOT = Path(__file__).resolve().parents[1]
EXT = ROOT / "store_assets" / "chrome_magaza_paketi"  # magaza paketi; v3.0.0dan beri gunluk eklentiyle ayni
DAILY = ROOT / "comed_bridge_extension"


class StoreManifestTests(unittest.TestCase):
    def setUp(self):
        self.manifest = json.loads((EXT / "manifest.json").read_text(encoding="utf-8"))

    def test_name_is_onenotes_only(self):
        self.assertEqual(self.manifest["name"], "OneNotes")
        self.assertNotIn("COMED", self.manifest["description"])

    def test_icons_exist(self):
        for size, path in self.manifest["icons"].items():
            with self.subTest(size=size):
                self.assertTrue((EXT / path).is_file())

    def test_no_local_dev_hosts(self):
        text = json.dumps(self.manifest)
        self.assertNotIn("localhost", text)
        self.assertNotIn("127.0.0.1", text)


class StorePackageMatchesDailyTests(unittest.TestCase):
    """Mağaza paketi = günlük eklenti + canlı ayar (scripts/build_extension.py)."""

    def test_store_package_is_built_from_the_daily_extension(self):
        import sys
        import tempfile

        sys.path.insert(0, str(ROOT / "scripts"))
        import build_extension

        with tempfile.TemporaryDirectory() as tmp:
            fresh = build_extension.build(Path(tmp) / "pkg")
            self.assertEqual(
                build_extension.differences(fresh, EXT), [],
                "Mağaza paketi eski: python scripts/build_extension.py",
            )

    def test_store_package_talks_only_to_the_live_server(self):
        config = (EXT / "config.js").read_text(encoding="utf-8")
        self.assertIn('ONENOTES_API = "https://comed.onenotes.ai"', config)
        self.assertIn("ONENOTES_DEV = false", config)
        self.assertFalse((EXT / "README.md").exists())


class PrivacyPageTests(unittest.TestCase):
    def test_privacy_page_is_public(self):
        res = TestClient(main.app).get("/gizlilik")
        self.assertEqual(res.status_code, 200)
        self.assertIn("Gizlilik Politikası", res.text)
        self.assertNotIn("COMED", res.text)


if __name__ == "__main__":
    unittest.main()
