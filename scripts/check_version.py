#!/usr/bin/env python3
"""Check that every release version marker in the repository agrees."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parents[1]
VERSION_RE = re.compile(r"^\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?$")
INIT_VERSION_RE = re.compile(r'^__version__\s*=\s*["\']([^"\']+)["\']', re.MULTILINE)
CHANGELOG_HEADING_RE = re.compile(r"^##\s+(.+)$", re.MULTILINE)


def _load_json(path: Path) -> tuple[Optional[dict], Optional[str]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        return None, f"could not read {path.name}: {exc}"
    except ValueError as exc:
        return None, f"invalid JSON in {path.name}: {exc}"
    if not isinstance(data, dict):
        return None, f"{path.name} must contain a JSON object"
    return data, None


def check_versions(root: Path = ROOT, tag: Optional[str] = None) -> list[str]:
    """Return human-readable mismatches; an empty list means every marker agrees."""
    errors: list[str] = []

    package_path = root / "package.json"
    package, error = _load_json(package_path)
    if error:
        errors.append(error)
        package_version = ""
    else:
        assert package is not None
        package_version = str(package.get("version") or "").strip()
        if not package_version:
            errors.append("package.json has no version")
        elif not VERSION_RE.fullmatch(package_version):
            errors.append(f"package.json version is not valid semver: {package_version!r}")
    if package_version == "":
        display_version = ""
    else:
        display_version = package_version

    lock_path = root / "package-lock.json"
    lock, error = _load_json(lock_path)
    if error:
        errors.append(error)
    elif lock is not None:
        root_version = str(lock.get("version") or "")
        if root_version != package_version:
            errors.append(
                f"package-lock.json version {root_version!r} != package.json {package_version!r}"
            )
        packages = lock.get("packages")
        root_package = packages.get("") if isinstance(packages, dict) else None
        locked_version = (
            str(root_package.get("version") or "") if isinstance(root_package, dict) else ""
        )
        if locked_version != package_version:
            errors.append(
                'package-lock.json packages[""].version '
                f"{locked_version!r} != package.json {package_version!r}"
            )

    init_path = root / "recompdeck" / "__init__.py"
    try:
        init_text = init_path.read_text(encoding="utf-8")
    except OSError as exc:
        errors.append(f"could not read recompdeck/__init__.py: {exc}")
    else:
        match = INIT_VERSION_RE.search(init_text)
        if not match:
            errors.append("recompdeck/__init__.py has no __version__")
        else:
            init_version = match.group(1)
            if init_version != package_version:
                errors.append(
                    f"recompdeck/__init__.py __version__ {init_version!r} "
                    f"!= package.json {package_version!r}"
                )

    changelog_path = root / "CHANGELOG.md"
    try:
        changelog_text = changelog_path.read_text(encoding="utf-8")
    except OSError as exc:
        errors.append(f"could not read CHANGELOG.md: {exc}")
    else:
        headings = CHANGELOG_HEADING_RE.findall(changelog_text)
        if not headings:
            errors.append("CHANGELOG.md has no version heading")
        else:
            heading = headings[0].strip()
            prefix = f"v{display_version}" if display_version else ""
            if not prefix or not re.match(rf"^{re.escape(prefix)}(?:\s|$)", heading):
                errors.append(
                    f"top CHANGELOG.md heading {heading!r} does not start "
                    f"with {prefix!r}"
                )

    if tag is not None and display_version:
        expected_tag = f"v{display_version}"
        if tag != expected_tag:
            errors.append(f"tag {tag!r} != package version tag {expected_tag!r}")

    return errors


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root",
        type=Path,
        default=ROOT,
        help="Repository root (default: this checkout)",
    )
    parser.add_argument("--tag", help="Release tag to compare against the package version")
    args = parser.parse_args(argv)
    errors = check_versions(args.root, args.tag)
    if errors:
        for error in errors:
            print(f"version check failed: {error}", file=sys.stderr)
        return 1
    package = json.loads((args.root / "package.json").read_text(encoding="utf-8"))
    print(f"Version markers agree: {package['version']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
