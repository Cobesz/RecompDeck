import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

from recompdeck import discovery, library, util
from recompdeck.errors import BusyError, LibraryError


class UtilTests(unittest.TestCase):
    def test_tags_and_versions(self):
        self.assertTrue(util.same_tag("v1.2.3", "1.2.3"))
        self.assertFalse(util.same_tag("", ""))
        self.assertTrue(util.version_greater("1.0.0", "0.9.9"))
        self.assertTrue(util.version_greater("0.95.0", "0.95.0-beta.3"))
        self.assertFalse(util.version_greater("0.95.0-beta.3", "0.95.0"))
        self.assertTrue(util.version_greater("0.95.0-beta.10", "0.95.0-beta.2"))

    def test_safe_relative(self):
        self.assertTrue(util.safe_relative("a/b.txt"))
        self.assertFalse(util.safe_relative("../x"))
        self.assertFalse(util.safe_relative("/etc/passwd"))
        self.assertFalse(util.safe_relative("a\\b"))
        self.assertFalse(util.safe_relative("a/../b"))

    def test_folder_name(self):
        self.assertEqual(util.folder_name("my-recomp"), "my-recomp")
        self.assertEqual(util.folder_name("../evil"), "evil")


class DiscoveryTests(unittest.TestCase):
    def test_discovery_override_and_flatpak(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td) / "home"
            native = home / ".local" / "share" / "com.recomplauncher.app"
            native.mkdir(parents=True)
            (native / "library.json").write_text('{"format":4,"installed":{},"settings":{}}')
            disc = discovery.discover(env={"HOME": str(home)}, home=home, running_check=lambda: False)
            self.assertTrue(disc.found)
            self.assertEqual(disc.data_dir, native)
            self.assertEqual(disc.source, "default")

            flat = home / ".var" / "app" / "com.recomplauncher.RecompLauncher" / "data" / "com.recomplauncher.app"
            flat.mkdir(parents=True)
            (flat / "library.json").write_text('{"format":4,"installed":{},"settings":{}}')
            disc2 = discovery.discover(
                settings_override=str(flat), env={"HOME": str(home)}, home=home, running_check=lambda: False
            )
            self.assertEqual(disc2.data_dir, flat)
            self.assertEqual(disc2.source, "setting")

    def test_discovery_not_found(self):
        with tempfile.TemporaryDirectory() as td:
            disc = discovery.discover(env={"HOME": td}, home=Path(td), running_check=lambda: False)
            self.assertFalse(disc.found)
            self.assertIsNotNone(disc.error)


class LibraryTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.root = Path(self.td.name)
        self.data = self.root / "data"
        self.data.mkdir()
        self.lib_path = self.data / "library.json"
        self.original = {
            "format": 4,
            "installed": {"a": {"id": "a", "name": "A", "tag": "v1", "path": str(self.root / "a"), "custom_field": {"keep": True}}},
            "settings": {"library_dir": str(self.root / "lib"), "rom_dirs": [str(self.root / "roms")]},
            "roms": [{"path": "/r/x.sfc", "system": "snes", "title": "X", "region": "", "size": 1}],
            "unknown_top": [1, 2, 3],
        }
        self.lib_path.write_text(json.dumps(self.original))
        os.chmod(self.lib_path, 0o640)

    def tearDown(self):
        self.td.cleanup()

    def test_load_and_save_preserves_unknown_fields_and_backup(self):
        lib = library.load_library(self.lib_path)
        self.assertEqual(lib.format, 4)
        lib.installed["a"]["tag"] = "v2"
        backups = self.root / "backups"
        library.save_library(lib, backup_dir=backups, lock_path=self.root / "lock")
        saved = json.loads(self.lib_path.read_text())
        self.assertEqual(saved["installed"]["a"]["tag"], "v2")
        self.assertEqual(saved["installed"]["a"]["custom_field"], {"keep": True})
        self.assertEqual(saved["unknown_top"], [1, 2, 3])
        self.assertEqual(stat.S_IMODE(self.lib_path.stat().st_mode), 0o640)
        self.assertTrue(list(backups.glob("library.recompdeck-*.json")))
        self.assertEqual(json.loads(next(backups.glob("library.recompdeck-*.json")).read_text())["installed"]["a"]["tag"], "v1")

    def test_unknown_future_format_is_read_only(self):
        data = dict(self.original)
        data["format"] = 99
        self.lib_path.write_text(json.dumps(data))
        lib = library.load_library(self.lib_path)
        self.assertIsNotNone(lib.read_only_reason)
        with self.assertRaises(LibraryError):
            library.save_library(lib, backup_dir=self.root / "b", lock_path=self.root / "lock")

    def test_corrupt_library_raises(self):
        self.lib_path.write_text("{broken")
        with self.assertRaises(LibraryError):
            library.load_library(self.lib_path)

    def test_pre_write_check_blocks_and_leaves_file_unchanged(self):
        lib = library.load_library(self.lib_path)
        lib.installed["a"]["tag"] = "v2"

        def blocked():
            raise BusyError("busy")

        with self.assertRaises(BusyError):
            library.save_library(lib, backup_dir=self.root / "b", lock_path=self.root / "lock", pre_write_check=blocked)
        self.assertEqual(json.loads(self.lib_path.read_text())["installed"]["a"]["tag"], "v1")

    def test_locked_library_refuses_second_writer(self):
        lib = library.load_library(self.lib_path)
        lib2 = library.load_library(self.lib_path)
        lock = self.root / "lock"
        with util.file_lock(lock):
            with self.assertRaises(BusyError):
                library.save_library(lib, backup_dir=self.root / "b", lock_path=lock)
        library.save_library(lib2, backup_dir=self.root / "b", lock_path=lock)


if __name__ == "__main__":
    unittest.main()
