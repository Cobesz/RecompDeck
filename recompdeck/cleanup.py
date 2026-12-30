"""Safe cleanup helpers for leftover uninstall backups and downloaded ROMs."""

from __future__ import annotations

import copy
import fnmatch
import os
from pathlib import Path
from typing import Any, Iterable, Optional

from .util import atomic_write_json, read_json


def normalise_local_path(value: Any) -> str:
    if not isinstance(value, (str, os.PathLike)):
        return ""
    text = os.fspath(value).strip()
    if not text or "\x00" in text or "\n" in text or "\r" in text:
        return ""
    return os.path.abspath(os.path.expanduser(text))


def normalise_whitelist(values: Any, *, limit: int = 100) -> list[str]:
    if not isinstance(values, list):
        return []
    out: list[str] = []
    for value in values:
        path = normalise_local_path(value)
        if not path or path in out:
            continue
        out.append(path)
        if len(out) >= limit:
            break
    return out


def _resolved_text(path: str) -> str:
    try:
        return str(Path(path).resolve(strict=False))
    except OSError:
        return path


def is_whitelisted(path: Any, whitelist: Iterable[str]) -> bool:
    raw = normalise_local_path(path)
    if not raw:
        return False
    resolved = _resolved_text(raw)
    name = Path(raw).name
    for entry in whitelist or []:
        if not isinstance(entry, str) or not entry.strip():
            continue
        pattern = normalise_local_path(entry)
        if not pattern:
            continue
        has_glob = any(ch in pattern for ch in "*?[")
        if has_glob:
            if fnmatch.fnmatch(raw, pattern) or fnmatch.fnmatch(resolved, pattern):
                return True
            if fnmatch.fnmatch(name, pattern):
                return True
            continue
        pattern_resolved = _resolved_text(pattern)
        prefix = pattern_resolved.rstrip(os.sep)
        for candidate in (raw, resolved):
            if candidate == prefix or candidate.startswith(prefix + os.sep):
                return True
    return False


def tree_contains_whitelisted(directory: Path, whitelist: Iterable[str]) -> bool:
    if is_whitelisted(directory, whitelist):
        return True
    try:
        for root, dirs, files in os.walk(directory, followlinks=False):
            root_path = Path(root)
            for name in dirs + files:
                if is_whitelisted(root_path / name, whitelist):
                    return True
    except OSError:
        return False
    return False


def path_usage(path: Path) -> tuple[int, int]:
    """Return (total bytes, file count) without following symlinks."""
    if path.is_symlink():
        return (0, 0)
    if path.is_file():
        try:
            return (int(path.stat().st_size), 1)
        except OSError:
            return (0, 0)
    if not path.is_dir():
        return (0, 0)
    total = 0
    files = 0
    try:
        for root, _dirs, names in os.walk(path, followlinks=False):
            root_path = Path(root)
            for name in names:
                item = root_path / name
                try:
                    if item.is_symlink() or not item.is_file():
                        continue
                    total += int(item.stat().st_size)
                    files += 1
                except OSError:
                    continue
    except OSError:
        pass
    return (total, files)


def remove_path(path: Path) -> None:
    if path.is_symlink():
        path.unlink()
        return
    if path.is_file():
        path.unlink()
        return
    if not path.exists():
        return
    if not path.is_dir():
        raise OSError(f"Not a regular file or folder: {path}")
    for root, dirs, files in os.walk(path, topdown=False, followlinks=False):
        root_path = Path(root)
        for name in files:
            item = root_path / name
            try:
                item.unlink()
            except FileNotFoundError:
                pass
        for name in dirs:
            item = root_path / name
            if item.is_symlink():
                try:
                    item.unlink()
                except FileNotFoundError:
                    pass
            else:
                try:
                    item.rmdir()
                except FileNotFoundError:
                    pass
    try:
        path.rmdir()
    except FileNotFoundError:
        pass


class DownloadRegistry:
    """Owner-only ledger of ROM files RecompDeck downloaded from RomM."""

    FORMAT = 1

    def __init__(self, settings_dir: Path):
        self.path = Path(settings_dir) / "rom_downloads.json"
        self.files: dict[str, dict[str, Any]] = {}
        self.load()

    def load(self) -> None:
        try:
            raw = read_json(self.path)
        except (OSError, ValueError):
            self.files = {}
            return
        if not isinstance(raw, dict) or raw.get("format") != self.FORMAT:
            self.files = {}
            return
        items = raw.get("files")
        if not isinstance(items, dict):
            self.files = {}
            return
        clean: dict[str, dict[str, Any]] = {}
        for key, value in items.items():
            path = normalise_local_path(key)
            if not path or not isinstance(value, dict):
                continue
            clean[path] = {
                str(k): v
                for k, v in value.items()
                if isinstance(k, str) and isinstance(v, (str, int, float))
            }
        self.files = clean

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_json(self.path, {"format": self.FORMAT, "files": self.files}, mode=0o600)

    def all(self) -> dict[str, dict[str, Any]]:
        return copy.deepcopy(self.files)

    def paths(self) -> set[str]:
        return set(self.files)

    def contains(self, path: Any) -> bool:
        return normalise_local_path(path) in self.files

    def record(self, path: Any, *, romm_ref: str = "", romm_id: Optional[int] = None, size: int = 0) -> None:
        normalised = normalise_local_path(path)
        if not normalised:
            return
        entry: dict[str, Any] = {"source": "romm"}
        if romm_ref:
            entry["romm_ref"] = str(romm_ref)
        if romm_id is not None:
            entry["romm_id"] = int(romm_id)
        if size:
            entry["size"] = int(size)
        if self.files.get(normalised) == entry:
            return
        self.files[normalised] = entry
        self.save()

    def forget(self, path: Any) -> None:
        normalised = normalise_local_path(path)
        if normalised and normalised in self.files:
            del self.files[normalised]
            self.save()
