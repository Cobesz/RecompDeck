import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "release_train.py"

spec = importlib.util.spec_from_file_location("release_train", SCRIPT)
release_train = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(release_train)


def write_repo(root: Path, version: str = "1.2.3") -> None:
    (root / "recompdeck").mkdir(parents=True)
    (root / "docs").mkdir(parents=True)
    (root / "package.json").write_text(
        json.dumps({"name": "example", "version": version}, indent=2) + "\n",
        encoding="utf-8",
    )
    (root / "package-lock.json").write_text(
        json.dumps(
            {
                "name": "example",
                "version": version,
                "lockfileVersion": 3,
                "packages": {"": {"name": "example", "version": version}},
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (root / "recompdeck" / "__init__.py").write_text(
        f'__version__ = "{version}"\n', encoding="utf-8"
    )
    (root / "CHANGELOG.md").write_text(
        f"# Changelog\n\n## v{version} — Existing\n\n- Existing entry.\n\n## v0.0.1\n",
        encoding="utf-8",
    )
    (root / "docs" / "release-notes.md").write_text("Old notes.\n", encoding="utf-8")


class ReleaseTrainTests(unittest.TestCase):
    def test_next_patch(self):
        self.assertEqual(release_train.next_patch("0.7.3"), "0.7.4")
        self.assertEqual(release_train.next_patch("1.9.9"), "1.9.10")
        for bad in ("v1.2.3", "1.2", "1.2.3-beta", "1.2.x", ""):
            with self.subTest(version=bad), self.assertRaises(ValueError):
                release_train.next_patch(bad)

    def test_select_pending_filters_labels_ancestry_and_released(self):
        prs = [
            {
                "number": 1,
                "title": "Bump production dependency",
                "merged_at": "2026-01-02T10:00:00Z",
                "merge_commit_sha": "sha-pending",
                "labels": [{"name": "release-pending"}],
            },
            {
                "number": 2,
                "title": "Bump dev dependency",
                "merged_at": "2026-01-02T11:00:00Z",
                "merge_commit_sha": "sha-unlabeled",
                "labels": [],
            },
            {
                "number": 3,
                "title": "Already released",
                "merged_at": "2026-01-01T10:00:00Z",
                "merge_commit_sha": "sha-released",
                "labels": [{"name": "release-pending"}],
            },
            {
                "number": 4,
                "title": "Not merged yet",
                "merged_at": None,
                "merge_commit_sha": "sha-open",
                "labels": [{"name": "release-pending"}],
            },
            {
                "number": 5,
                "title": "Critical security update",
                "merged_at": "2026-01-03T10:00:00Z",
                "merge_commit_sha": "sha-security",
                "labels": ["release-pending", "security-release"],
            },
        ]
        ancestry = {
            "sha-pending": {"HEAD"},
            "sha-unlabeled": {"HEAD"},
            "sha-released": {"HEAD", "v1.0.0"},
            "sha-open": {"HEAD"},
            "sha-security": {"HEAD"},
        }
        pending = release_train.select_pending(
            prs,
            is_ancestor=lambda sha, ref: ref in ancestry.get(sha, set()),
            ref_tag="v1.0.0",
        )
        self.assertEqual([pr["number"] for pr in pending], [1, 5])

    def test_immediate_release_labels(self):
        self.assertEqual(
            release_train.IMMEDIATE_RELEASE_LABELS,
            {"security-release", "maintenance-release"},
        )

    def test_update_version_files_updates_every_marker_and_notes(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_repo(root)
            prs = [
                {
                    "number": 10,
                    "title": "Bump lodash from 4.17.20 to 4.17.21",
                }
            ]
            changed = release_train.update_version_files(root, "1.2.3", "1.2.4", prs)
            self.assertEqual(len(changed), 5)
            package = json.loads((root / "package.json").read_text(encoding="utf-8"))
            lock = json.loads((root / "package-lock.json").read_text(encoding="utf-8"))
            self.assertEqual(package["version"], "1.2.4")
            self.assertEqual(lock["version"], "1.2.4")
            self.assertEqual(lock["packages"][""]["version"], "1.2.4")
            init = (root / "recompdeck" / "__init__.py").read_text(encoding="utf-8")
            self.assertIn('__version__ = "1.2.4"', init)
            changelog = (root / "CHANGELOG.md").read_text(encoding="utf-8")
            self.assertTrue(
                changelog.startswith(
                    "# Changelog\n\n## v1.2.4 — Automated dependency release\n"
                )
            )
            self.assertIn("## v1.2.3 — Existing", changelog)
            notes = (root / "docs" / "release-notes.md").read_text(encoding="utf-8")
            self.assertEqual(notes, release_train.release_notes(prs))
            from scripts.check_version import check_versions

            self.assertEqual(check_versions(root, "v1.2.4"), [])

    def test_release_notes_contract_and_upper_word_limit(self):
        prs = [
            {"number": 100 + index, "title": "Bump " + "very-long-package-name " * 10}
            for index in range(10)
        ]
        notes = release_train.release_notes(prs)
        words = len(notes.split())
        self.assertGreaterEqual(words, 50)
        self.assertLessEqual(words, 150)
        self.assertNotRegex(notes, r"(?m)^#\s")
        for phrase in ("Assets", "Decky Loader", "RecompLauncher", "Source code"):
            self.assertIn(phrase, notes)
        self.assertIn("Plus 6 more dependency update(s).", notes)


if __name__ == "__main__":
    unittest.main()
