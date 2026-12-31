"""Read and atomically write RecompLauncher's library.json defensively."""

from __future__ import annotations

import json
import os
import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional

from . import CURRENT_LIBRARY_FORMAT
from .errors import BusyError, LibraryError
from .util import atomic_write_json, file_lock


@dataclass
class LibraryFile:
    path: Path
    data: dict
    format: int
    read_only_reason: Optional[str] = None

    @property
    def installed(self) -> dict[str, dict]:
        value = self.data.get("installed")
        return value if isinstance(value, dict) else {}

    @property
    def settings(self) -> dict:
        value = self.data.get("settings")
        return value if isinstance(value, dict) else {}

    @property
    def roms(self) -> list[dict]:
        value = self.data.get("roms")
        return [r for r in value if isinstance(r, dict)] if isinstance(value, list) else []


def load_library(path: Path) -> LibraryFile:
    path = Path(path)
    try:
        raw = path.read_bytes()
    except FileNotFoundError as exc:
        raise LibraryError("RecompLauncher has no library.json yet.") from exc
    except OSError as exc:
        raise LibraryError(f"Cannot read library.json: {exc}") from exc
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise LibraryError("library.json is not valid JSON.") from exc
    if not isinstance(data, dict):
        raise LibraryError("library.json has an unexpected format.")
    fmt = data.get("format")
    if not isinstance(fmt, int):
        raise LibraryError("library.json has no format version.")
    if not isinstance(data.get("installed", {}), dict):
        raise LibraryError("library.json has an invalid installed list.")
    if not isinstance(data.get("settings", {}), dict):
        raise LibraryError("library.json has invalid settings.")
    read_only = None
    if fmt != CURRENT_LIBRARY_FORMAT:
        read_only = (
            f"library.json has format {fmt}; this plugin only supports writing format "
            f"{CURRENT_LIBRARY_FORMAT}. The plugin is running in read-only mode."
        )
    return LibraryFile(path=path, data=data, format=fmt, read_only_reason=read_only)


def _backup_paths(backup_dir: Path, library_path: Path) -> list[Path]:
    if not backup_dir.is_dir():
        return []
    prefix = library_path.stem + ".recompdeck-"
    return sorted(backup_dir.glob(prefix + "*.json"))


def save_library(
    lib: LibraryFile,
    *,
    backup_dir: Path,
    lock_path: Path,
    pre_write_check: Optional[Callable[[], None]] = None,
    keep_backups: int = 10,
) -> None:
    if lib.read_only_reason:
        raise LibraryError(lib.read_only_reason)
    if lib.format != CURRENT_LIBRARY_FORMAT:
        raise LibraryError("Writing to this library.json version is not supported.")
    lib.data["format"] = CURRENT_LIBRARY_FORMAT
    path = lib.path
    try:
        stat = path.stat()
        mode = stat.st_mode & 0o777
        owner = (stat.st_uid, stat.st_gid)
    except OSError:
        mode = 0o600
        owner = None
    with file_lock(lock_path, blocking=False):
        if pre_write_check is not None:
            pre_write_check()
        backup_dir.mkdir(parents=True, exist_ok=True)
        if path.is_file():
            stamp = time.strftime("%Y%m%d-%H%M%S")
            backup = backup_dir / f"{path.stem}.recompdeck-{stamp}-{time.time_ns() % 1_000_000_000:09d}.json"
            try:
                shutil.copy2(path, backup)
                os.chmod(backup, 0o600)
            except OSError:
                pass
        atomic_write_json(path, lib.data, mode=mode, owner=owner)
        for old in _backup_paths(backup_dir, path)[:-keep_backups] if keep_backups > 0 else []:
            try:
                old.unlink()
            except OSError:
                pass
    try:
        check = load_library(path)
        if check.format != CURRENT_LIBRARY_FORMAT:
            raise LibraryError("library.json could not be verified after writing.")
    except LibraryError:
        raise


def installed_entry(lib: LibraryFile, recomp_id: str) -> Optional[dict]:
    entry = lib.installed.get(recomp_id)
    return entry if isinstance(entry, dict) else None


def apply_rebuild_after_update_defaults(data: dict) -> bool:
    """Make RecompLauncher's build-after-update behavior the default for managed games."""
    if not isinstance(data, dict):
        return False
    settings = data.get("settings")
    if not isinstance(settings, dict):
        settings = {}
        data["settings"] = settings
    changed = False
    if settings.get("rebuild_after_update_all") is not True:
        settings["rebuild_after_update_all"] = True
        changed = True
    installed = data.get("installed")
    managed: set[str] = set()
    if isinstance(installed, dict):
        for recomp_id, entry in installed.items():
            if not isinstance(entry, dict):
                continue
            if entry.get("local") or entry.get("proton"):
                continue
            managed.add(str(recomp_id))
            if entry.get("rebuild_after_update") is not True:
                entry["rebuild_after_update"] = True
                changed = True
    ui = settings.get("ui")
    if isinstance(ui, dict) and managed:
        skip = ui.get("rebuild_after_update_skip")
        if isinstance(skip, list):
            kept = [
                item
                for item in skip
                if not (isinstance(item, str) and item in managed)
            ]
            if kept != skip:
                ui["rebuild_after_update_skip"] = kept
                changed = True
    return changed


def library_dir_for(lib: LibraryFile, env: Optional[dict] = None) -> Path:
    value = lib.settings.get("library_dir")
    if isinstance(value, str) and value.strip():
        return Path(value)
    home = Path((env or os.environ).get("HOME") or os.path.expanduser("~"))
    return home / "Games" / "Recomp Library"


def library_dirs_for(lib: LibraryFile, env: Optional[dict] = None) -> list[Path]:
    dirs = [library_dir_for(lib, env)]
    extra = lib.settings.get("library_dirs")
    if isinstance(extra, list):
        for item in extra:
            if isinstance(item, str) and item.strip():
                p = Path(item)
                if all(p != d for d in dirs):
                    dirs.append(p)
    return dirs
