#!/usr/bin/env python3
"""Create one bundled patch release for pending Dependabot updates.

The scheduled release train runs on Monday/Wednesday/Friday and only releases
when merged pull requests carry the ``release-pending`` label. Critical
production security PRs also carry ``security-release`` and major production
updates carry ``maintenance-release``; both trigger an immediate run on the
resulting push to main.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Callable, Optional

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
from check_version import check_versions  # noqa: E402

ROOT = SCRIPTS_DIR.parent
RELEASE_PENDING_LABEL = "release-pending"
SECURITY_RELEASE_LABEL = "security-release"
MAINTENANCE_RELEASE_LABEL = "maintenance-release"
IMMEDIATE_RELEASE_LABELS = {SECURITY_RELEASE_LABEL, MAINTENANCE_RELEASE_LABEL}
RELEASE_NOTES_TEMPLATE = (
    "Install or update the plugin ZIP from **Assets** (not **Source code**), "
    "through Decky Loader. See the [user guide](user-guide.md) for setup and usage. "
    "All CI checks passed before publishing. RecompLauncher setup and existing "
    "game library behavior are unchanged."
)


def label_names(pr: dict) -> set[str]:
    names: set[str] = set()
    for label in pr.get("labels") or []:
        if isinstance(label, dict):
            name = label.get("name")
        else:
            name = label
        if name:
            names.add(str(name))
    return names


def next_patch(version: str) -> str:
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", str(version).strip())
    if not match:
        raise ValueError(f"Expected a plain x.y.z version, got {version!r}")
    major, minor, patch = (int(part) for part in match.groups())
    return f"{major}.{minor}.{patch + 1}"


def select_pending(
    prs: list[dict],
    *,
    is_ancestor: Callable[[str, str], bool],
    ref_tag: Optional[str],
) -> list[dict]:
    """Return merged release-pending PRs that are not part of ref_tag yet."""
    pending: list[dict] = []
    for pr in prs:
        if not isinstance(pr, dict) or not pr.get("merged_at"):
            continue
        if RELEASE_PENDING_LABEL not in label_names(pr):
            continue
        sha = str(pr.get("merge_commit_sha") or "").strip()
        if not sha:
            continue
        if not is_ancestor(sha, "HEAD"):
            continue
        if ref_tag and is_ancestor(sha, ref_tag):
            continue
        pending.append(pr)
    pending.sort(key=lambda item: (str(item.get("merged_at") or ""), int(item.get("number") or 0)))
    return pending


def _pr_number(pr: dict) -> str:
    number = pr.get("number")
    return str(number) if number is not None else "?"


def _pr_title(pr: dict) -> str:
    title = " ".join(str(pr.get("title") or "Dependabot update").split())
    if len(title) > 80:
        title = title[:77].rstrip() + "..."
    return title


def change_bullets(prs: list[dict], limit: int = 4) -> list[str]:
    lines = [f"- #{_pr_number(pr)}: {_pr_title(pr)}" for pr in prs[:limit]]
    if len(prs) > limit:
        lines.append(f"- Plus {len(prs) - limit} more dependency update(s).")
    return lines or ["- Dependency updates."]


def release_notes(prs: list[dict]) -> str:
    text = "\n".join(
        [
            "Automated dependency release for RecompDeck.",
            "",
            "## What's changed",
            "",
            *change_bullets(prs),
            "",
            RELEASE_NOTES_TEMPLATE,
            "",
        ]
    )
    words = len(text.split())
    if not 50 <= words <= 150:
        raise ValueError(f"Generated release notes have {words} words (expected 50-150)")
    return text


def changelog_section(version: str, prs: list[dict]) -> str:
    return "\n".join(
        [
            f"## v{version} — Automated dependency release",
            "",
            *change_bullets(prs),
            "",
        ]
    ) + "\n"


def _write_json(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def update_version_files(
    root: Path,
    old_version: str,
    new_version: str,
    prs: list[dict],
) -> list[Path]:
    package_path = root / "package.json"
    package = json.loads(package_path.read_text(encoding="utf-8"))
    if str(package.get("version")) != old_version:
        raise ValueError(
            f"package.json is {package.get('version')!r}, expected {old_version!r}"
        )
    package["version"] = new_version
    _write_json(package_path, package)

    lock_path = root / "package-lock.json"
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    if str(lock.get("version")) != old_version:
        raise ValueError(
            f"package-lock.json is {lock.get('version')!r}, expected {old_version!r}"
        )
    lock["version"] = new_version
    packages = lock.setdefault("packages", {})
    root_package = packages.setdefault("", {})
    if str(root_package.get("version")) != old_version:
        raise ValueError(
            'package-lock.json packages[""].version is '
            f"{root_package.get('version')!r}, expected {old_version!r}"
        )
    root_package["version"] = new_version
    _write_json(lock_path, lock)

    init_path = root / "recompdeck" / "__init__.py"
    init_text = init_path.read_text(encoding="utf-8")
    old_line = f'__version__ = "{old_version}"'
    if old_line not in init_text:
        raise ValueError(f"recompdeck/__init__.py does not contain {old_line!r}")
    init_path.write_text(
        init_text.replace(old_line, f'__version__ = "{new_version}"', 1),
        encoding="utf-8",
    )

    changelog_path = root / "CHANGELOG.md"
    changelog = changelog_path.read_text(encoding="utf-8")
    header = "# Changelog\n\n"
    if not changelog.startswith(header):
        raise ValueError("CHANGELOG.md must start with '# Changelog\\n\\n'")
    changelog_path.write_text(
        header + changelog_section(new_version, prs) + changelog[len(header) :],
        encoding="utf-8",
    )

    notes_path = root / "docs" / "release-notes.md"
    notes_path.write_text(release_notes(prs), encoding="utf-8")

    return [
        package_path,
        lock_path,
        init_path,
        changelog_path,
        notes_path,
    ]


def _run(args: list[str], root: Path, *, capture: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(
        args,
        cwd=str(root),
        check=True,
        capture_output=capture,
        text=capture,
    )


def _is_ancestor(root: Path, sha: str, ref: str) -> bool:
    result = subprocess.run(
        ["git", "merge-base", "--is-ancestor", sha, ref],
        cwd=str(root),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    if result.returncode not in (0, 1):
        raise subprocess.CalledProcessError(result.returncode, ["git", "merge-base", "--is-ancestor", sha, ref])
    return result.returncode == 0


def latest_tag(root: Path) -> Optional[str]:
    result = _run(
        ["git", "tag", "--list", "v*", "--sort=-v:refname"],
        root,
        capture=True,
    )
    tags = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    return tags[0] if tags else None


def fetch_closed_prs(root: Path, repo: str) -> list[dict]:
    result = _run(
        [
            "gh",
            "api",
            "--paginate",
            "--slurp",
            f"repos/{repo}/pulls?state=closed&base=main&sort=updated&direction=desc&per_page=100",
        ],
        root,
        capture=True,
    )
    pages = json.loads(result.stdout)
    prs: list[dict] = []
    for page in pages:
        if isinstance(page, list):
            prs.extend(item for item in page if isinstance(item, dict))
    return prs


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("schedule", "immediate"), default="schedule")
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args(argv)

    root = args.root.resolve()
    repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
    if not repo:
        raise SystemExit("GITHUB_REPOSITORY is required")

    package = json.loads((root / "package.json").read_text(encoding="utf-8"))
    old_version = str(package.get("version") or "").strip()
    tag = latest_tag(root)
    marker_errors = check_versions(root, tag)
    if marker_errors:
        raise SystemExit("Version markers are inconsistent before release: " + "; ".join(marker_errors))

    prs = fetch_closed_prs(root, repo)
    pending = select_pending(
        prs,
        is_ancestor=lambda sha, ref: _is_ancestor(root, sha, ref),
        ref_tag=tag,
    )
    if not pending:
        print("No release-pending merged pull requests; nothing to release.")
        return 0
    if args.mode == "immediate" and not any(
        IMMEDIATE_RELEASE_LABELS & label_names(pr) for pr in pending
    ):
        print("No immediate release pending; waiting for the scheduled train.")
        return 0

    new_version = next_patch(old_version)
    tag_name = f"v{new_version}"
    existing = subprocess.run(
        ["git", "rev-parse", "--verify", "--quiet", f"refs/tags/{tag_name}"],
        cwd=str(root),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    if existing.returncode == 0:
        raise SystemExit(f"Tag {tag_name} already exists")

    updated_paths = update_version_files(root, old_version, new_version, pending)
    marker_errors = check_versions(root, tag_name)
    if marker_errors:
        raise SystemExit("Version markers are inconsistent after bump: " + "; ".join(marker_errors))

    relative_paths = [str(path.relative_to(root)) for path in updated_paths]
    _run(["git", "add", *relative_paths], root)
    _run(
        [
            "git",
            "commit",
            "-m",
            f"Release {tag_name}",
        ],
        root,
    )
    _run(["git", "tag", tag_name], root)
    _run(
        [
            "git",
            "push",
            "--atomic",
            "origin",
            "HEAD:refs/heads/main",
            f"refs/tags/{tag_name}",
        ],
        root,
    )
    print(
        f"Released {tag_name} with {len(pending)} bundled pull request(s): "
        + ", ".join(f"#{_pr_number(pr)}" for pr in pending)
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
