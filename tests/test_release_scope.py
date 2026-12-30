import importlib.util
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check_release_scope.py"
spec = importlib.util.spec_from_file_location("check_release_scope", SCRIPT)
check_release_scope = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(check_release_scope)


def git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", *args],
        cwd=str(root),
        check=True,
        text=True,
        capture_output=True,
    )


def write_release(root: Path, version: str, *, dependency: str = "1.0.0", core: str = "value = 1\n") -> None:
    (root / "recompdeck").mkdir(exist_ok=True)
    (root / "docs").mkdir(exist_ok=True)
    (root / "package.json").write_text(
        json.dumps({"name": "example", "version": version, "dependencies": {"dep": dependency}}, indent=2) + "\n",
        encoding="utf-8",
    )
    (root / "package-lock.json").write_text(
        json.dumps(
            {
                "name": "example",
                "version": version,
                "lockfileVersion": 3,
                "packages": {
                    "": {"name": "example", "version": version, "dependencies": {"dep": dependency}},
                    "node_modules/dep": {"version": dependency},
                },
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (root / "recompdeck" / "__init__.py").write_text(
        f'"""Example."""\n\n__version__ = "{version}"\nPLUGIN_NAME = "Example"\n',
        encoding="utf-8",
    )
    (root / "recompdeck" / "core.py").write_text(core, encoding="utf-8")
    (root / "README.md").write_text(f"# Example {version}\n", encoding="utf-8")
    (root / "CHANGELOG.md").write_text(
        f"# Changelog\n\n## v{version} — Notes\n\n- Entry.\n", encoding="utf-8"
    )
    (root / "docs" / "release-notes.md").write_text(f"Notes {version}\n", encoding="utf-8")


def commit_and_tag(root: Path, tag: str) -> None:
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", f"release {tag}")
    git(root, "tag", tag)


class ReleaseScopeTests(unittest.TestCase):
    def test_scope_rejects_docs_only_and_allows_dependency_or_code_changes(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            git(root, "init", "-q")
            git(root, "config", "user.name", "Test")
            git(root, "config", "user.email", "test@example.com")
            write_release(root, "1.0.0")
            commit_and_tag(root, "v1.0.0")

            write_release(root, "1.0.1")
            (root / "docs" / "images").mkdir()
            (root / "docs" / "images" / "shot.png").write_bytes(b"png")
            (root / "README.md").write_text("# Updated docs\n", encoding="utf-8")
            commit_and_tag(root, "v1.0.1")
            self.assertEqual(check_release_scope.substantive_changes(root, "v1.0.0", "v1.0.1"), [])
            self.assertEqual(
                check_release_scope.main(["--root", str(root), "--tag", "v1.0.1"]), 1
            )

            write_release(root, "1.0.2", dependency="1.0.1")
            commit_and_tag(root, "v1.0.2")
            self.assertEqual(
                sorted(check_release_scope.substantive_changes(root, "v1.0.1", "v1.0.2")),
                ["package-lock.json", "package.json"],
            )
            self.assertEqual(
                check_release_scope.main(["--root", str(root), "--tag", "v1.0.2"]), 0
            )

            write_release(root, "1.0.3", dependency="1.0.1", core="value = 2\n")
            commit_and_tag(root, "v1.0.3")
            self.assertEqual(
                check_release_scope.substantive_changes(root, "v1.0.2", "v1.0.3"),
                ["recompdeck/core.py"],
            )
            self.assertEqual(
                check_release_scope.main(["--root", str(root), "--tag", "v1.0.3"]), 0
            )


if __name__ == "__main__":
    unittest.main()
