#!/usr/bin/env python3
"""Build a Decky-installable zip for RecompDeck without committing the artifact."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def project_version() -> str:
    pkg = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
    return str(pkg.get("version") or "0.0.0")


def collect_files(include_source_maps: bool = False) -> list[tuple[Path, str]]:
    files: list[tuple[Path, str]] = []
    for name in ("plugin.json", "main.py", "package.json", "LICENSE", "NOTICE", "README.md", "CHANGELOG.md", "CONTRIBUTING.md", "SECURITY.md"):
        p = ROOT / name
        if p.is_file():
            files.append((p, name))
    for p in sorted((ROOT / "recompdeck").rglob("*")):
        if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc":
            files.append((p, p.relative_to(ROOT).as_posix()))
    dist = ROOT / "dist" / "index.js"
    if not dist.is_file():
        raise SystemExit("dist/index.js is missing. Run npm run build first.")
    files.append((dist, "dist/index.js"))
    if include_source_maps and (ROOT / "dist" / "index.js.map").is_file():
        files.append((ROOT / "dist" / "index.js.map", "dist/index.js.map"))
    docs = ROOT / "docs"
    for p in sorted(docs.glob("*.md")):
        files.append((p, f"docs/{p.name}"))
    images = docs / "images"
    if images.is_dir():
        for p in sorted(images.glob("*.png")):
            files.append((p, f"docs/images/{p.name}"))
    return files


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="", help="Output zip path (default: release/recompdeck-<version>.zip)")
    parser.add_argument("--build", action="store_true", help="Run npm run build first")
    parser.add_argument("--source-map", action="store_true", help="Include dist/index.js.map")
    args = parser.parse_args()
    if args.build:
        subprocess.run(["npm", "run", "build"], cwd=str(ROOT), check=True)
    version = project_version()
    out = Path(args.output) if args.output else ROOT / "release" / f"recompdeck-v{version}.zip"
    if not out.is_absolute():
        out = ROOT / out
    out.parent.mkdir(parents=True, exist_ok=True)
    files = collect_files(args.source_map)
    plugin_meta = json.loads((ROOT / "plugin.json").read_text(encoding="utf-8"))
    folder = "".join(c for c in str(plugin_meta.get("name") or "RecompDeck") if c.isalnum() or c in "-_") or "RecompDeck"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for src, arc in files:
            zf.write(src, f"{folder}/{arc}")
    print(f"{out} ({out.stat().st_size} bytes, {len(files)} files, folder {folder}/)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
