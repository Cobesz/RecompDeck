import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check_version.py"

spec = importlib.util.spec_from_file_location("check_version", SCRIPT)
check_version = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(check_version)


def write_fixture(root: Path, version: str = "1.2.3", changelog: str = "## v1.2.3 — Notes\n") -> None:
    (root / "recompdeck").mkdir(parents=True)
    (root / "package.json").write_text(
        json.dumps({"name": "example", "version": version}), encoding="utf-8"
    )
    (root / "package-lock.json").write_text(
        json.dumps(
            {
                "name": "example",
                "version": version,
                "lockfileVersion": 3,
                "packages": {"": {"name": "example", "version": version}},
            }
        ),
        encoding="utf-8",
    )
    (root / "recompdeck" / "__init__.py").write_text(
        f'__version__ = "{version}"\n', encoding="utf-8"
    )
    (root / "CHANGELOG.md").write_text(changelog, encoding="utf-8")


class VersionCheckTests(unittest.TestCase):
    def test_repository_versions_agree(self):
        package = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
        version = str(package["version"])
        self.assertEqual(check_version.check_versions(ROOT), [])
        self.assertEqual(check_version.check_versions(ROOT, f"v{version}"), [])

    def test_valid_fixture_with_tag(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_fixture(root)
            self.assertEqual(check_version.check_versions(root), [])
            self.assertEqual(check_version.check_versions(root, "v1.2.3"), [])

    def test_each_mismatched_marker_is_reported(self):
        cases = {
            "lock root": ("package-lock.json", '"version": "1.2.3"', '"version": "1.2.4"'),
            "lock packages": (
                "package-lock.json",
                '"packages": {"": {"name": "example", "version": "1.2.3"}}',
                '"packages": {"": {"name": "example", "version": "1.2.4"}}',
            ),
            "dunder version": ("recompdeck/__init__.py", "1.2.3", "1.2.4"),
            "changelog top": ("CHANGELOG.md", "## v1.2.3", "## v1.2.4"),
        }
        for label, (relative, old, new) in cases.items():
            with self.subTest(label), tempfile.TemporaryDirectory() as td:
                root = Path(td)
                write_fixture(root)
                path = root / relative
                text = path.read_text(encoding="utf-8")
                self.assertIn(old, text)
                path.write_text(text.replace(old, new, 1), encoding="utf-8")
                self.assertTrue(check_version.check_versions(root))

    def test_missing_or_invalid_files_are_reported(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_fixture(root)
            (root / "package-lock.json").write_text("{broken", encoding="utf-8")
            (root / "recompdeck" / "__init__.py").write_text("", encoding="utf-8")
            errors = check_version.check_versions(root)
            self.assertTrue(any("invalid JSON" in error for error in errors))
            self.assertTrue(any("__version__" in error for error in errors))

    def test_tag_mismatch_is_reported(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_fixture(root)
            errors = check_version.check_versions(root, "v9.9.9")
            self.assertTrue(any("tag 'v9.9.9'" in error for error in errors))


if __name__ == "__main__":
    unittest.main()
