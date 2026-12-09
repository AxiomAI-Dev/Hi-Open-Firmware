import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from tools.identify_stock import identify


class IdentificationTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_local_inventory_scopes_log_and_excludes_configuration_contents(self):
        (self.root / "metadata.json").write_text(json.dumps({
            "firmware_version": "fixture",
            "baseboard_revision": "fixture-board",
            "architecture": "armv7l",
            "python_version": "3.9",
            "klipper_version": "operator-version",
            "active_services": ["klipper", "moonraker"],
            "backup_options": ["fixture"],
        }), encoding="utf-8")
        (self.root / "klippy.log").write_text(
            "Git version: 'old'\nLoaded MCU 'old' 10 commands (stale / gcc)\n"
            "Git version: 'new'\n[serial:ready:123] Loaded MCU 'mcu' 10 commands (main-fixture / gcc)\n",
            encoding="utf-8",
        )
        (self.root / "config").mkdir()
        (self.root / "config/printer.cfg").write_text("hidden content", encoding="utf-8")
        result = identify(self.root)
        self.assertEqual(result["identity"]["baseboard_revision"]["value"], "fixture-board")
        self.assertEqual(result["identity"]["klipper_version"]["conflicting_log_version"], "new")
        self.assertIsNone(result["identity"]["cfs_version"]["value"])
        self.assertEqual(result["mcus_reported_in_log"], {"mcu": "main-fixture"})
        self.assertEqual(result["mcus_logged_before_version_marker"], {"old": "stale"})
        self.assertEqual(result["configuration"][0]["file"], "printer.cfg")
        self.assertNotIn("hidden content", json.dumps(result))

    def test_cli_reads_only_exported_files(self):
        log = self.root / "klippy.log"
        log.write_text("Git version: 'fixture-version'\n", encoding="utf-8")
        before = log.read_bytes()
        result = subprocess.run(
            [sys.executable, "-m", "tools.identify_stock", str(self.root)],
            capture_output=True, text=True, check=True,
        )
        self.assertEqual(json.loads(result.stdout)["identity"]["klipper_version"]["value"], "fixture-version")
        self.assertEqual(log.read_bytes(), before)
        self.assertEqual(list(self.root.iterdir()), [log])

    def test_collects_logged_versions_and_separate_python_runtimes(self):
        (self.root / "klippy.log").write_text(
            "Git version: 'fixture'\nPython: '3.9.16 (stock)'\n", encoding="utf-8",
        )
        (self.root / "moonraker.log").write_text(
            "software_version: old\n[utils.py:setup_logging()] - software_version: v0.7.1-fixture\n"
            "[utils.py:setup_logging()] - python_version: 3.10.8 (fixture)\n", encoding="utf-8",
        )
        result = identify(self.root)
        self.assertEqual(result["identity"]["python_version"]["value"], "3.9.16")
        self.assertEqual(result["identity"]["moonraker_version"]["value"], "v0.7.1-fixture")
        self.assertEqual(result["runtime_python_by_service"], {"klipper": "3.9.16", "moonraker": "3.10.8"})

    def test_rejects_invalid_metadata(self):
        (self.root / "metadata.json").write_text('{"active_services": "bad schema"}', encoding="utf-8")
        with self.assertRaises(ValueError):
            identify(self.root)

    def test_rejects_symbolic_link_before_reading(self):
        target = self.root / "op"
        target.write_text("private", encoding="utf-8")
        try:
            (self.root / "metadata.json").symlink_to(target)
        except (OSError, NotImplementedError):
            self.skipTest("La cuenta local no puede crear enlaces simbólicos")
        with self.assertRaisesRegex(ValueError, "redirecci"):
            identify(self.root)
