"""Manual, backup-first save transfers between RetroDECK folders and RomM."""

from __future__ import annotations

import os
import shutil
import time
from pathlib import Path
from typing import Any, Callable, Optional

from . import checksums
from .errors import Cancelled, SaveSyncError
from .romm import RommClient, RommError

SAVE_EXTENSIONS = {
    "srm", "sav", "rtc", "dsv", "eep", "fla", "mpk", "nvr", "sra", "sa1",
    "mcd", "mcr", "mem", "vms", "vmi", "psv", "psv2", "xps", "xsv", "ppst",
    "p2s", "backup", "bak",
}
MAX_SAVE_BYTES = 256 * 1024 * 1024
UPLOAD_SLOT = "recompdeck"
UPLOAD_EMULATOR = "recompdeck"


def safe_filename(name: object) -> str:
    if not isinstance(name, str):
        raise SaveSyncError("The file name is missing.")
    text = name.strip()
    if (
        not text
        or text in (".", "..")
        or "\x00" in text
        or "/" in text
        or "\\" in text
        or len(text.encode("utf-8")) > 255
    ):
        raise SaveSyncError("The file name is not safe.")
    return text


def save_folder(info, system) -> Path:
    """The system's save folder, without creating the saves root."""
    if info.saves_dir is None:
        raise SaveSyncError("RetroDECK's saves folder is not configured (no saves_path).")
    if not info.saves_dir.is_dir():
        raise SaveSyncError(
            f"RetroDECK's saves folder {info.saves_dir} does not exist. If it is on an SD card or another drive, insert it."
        )
    folder = info.saves_dir / system.name
    if folder.exists():
        if folder.is_symlink() or not folder.is_dir():
            raise SaveSyncError(f"RetroDECK's save folder for '{system.name}' is not a safe folder.")
        try:
            folder.resolve().relative_to(info.saves_dir.resolve())
        except ValueError as exc:
            raise SaveSyncError(f"RetroDECK's save folder for '{system.name}' leaves the saves folder.") from exc
    return folder


def _rom_stem(rom_filename: str) -> str:
    return Path(str(rom_filename)).stem.casefold()


def is_local_save_name(save_name: str, rom_filename: str) -> bool:
    try:
        name = safe_filename(save_name)
    except SaveSyncError:
        return False
    path = Path(name)
    ext = path.suffix.lower().lstrip(".")
    if ext not in SAVE_EXTENSIONS:
        return False
    stem = _rom_stem(rom_filename)
    if not stem:
        return False
    name_low = name.casefold()
    rom_low = Path(str(rom_filename)).name.casefold()
    save_stem = path.stem.casefold()
    return (
        save_stem == stem
        or name_low.startswith(rom_low + ".")
        or name_low.startswith(stem + ".")
    )


def list_local_saves(info, system, rom_filename: str) -> list[dict[str, Any]]:
    if info.saves_dir is None or not info.saves_dir.is_dir():
        return []
    folder = info.saves_dir / system.name
    if not folder.is_dir() or folder.is_symlink():
        return []
    out: list[dict[str, Any]] = []
    try:
        entries = list(os.scandir(folder))
    except OSError:
        return []
    for entry in entries:
        name = entry.name
        if name.startswith(".") or not is_local_save_name(name, rom_filename):
            continue
        try:
            if entry.is_symlink() or not entry.is_file(follow_symlinks=False):
                continue
            info_stat = entry.stat(follow_symlinks=False)
            if info_stat.st_size > MAX_SAVE_BYTES:
                continue
            digest = checksums.md5_file(Path(entry.path))
        except OSError:
            continue
        out.append(
            {
                "name": name,
                "size": info_stat.st_size,
                "modified_at": int(info_stat.st_mtime),
                "content_hash": digest,
            }
        )
    out.sort(key=lambda item: item["name"].casefold())
    return out


def backup_local_file(path: Path, runtime_dir: Path, category: str) -> Path:
    """Copy an existing file into the plugin runtime backup folder owner-only."""
    path = Path(path)
    root = Path(runtime_dir) / "file-backups" / category
    root.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(root, 0o700)
    except OSError:
        pass
    safe_label = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in path.name)[:80] or "file"
    backup = root / f"{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns() % 1_000_000_000:09d}-{safe_label}"
    shutil.copy2(path, backup)
    try:
        os.chmod(backup, 0o600)
    except OSError:
        pass
    return backup


def download_target_name(save: dict[str, Any], rom_filename: str) -> str:
    """The local filename a server save should be restored to."""
    raw_name = safe_filename(save.get("file_name"))
    extension = str(save.get("file_extension") or "").strip().lstrip(".").lower()
    if not extension:
        extension = Path(raw_name).suffix.lstrip(".").lower()
    stem = Path(str(rom_filename)).stem
    if not stem or not extension or not extension.isalnum() or len(extension) > 16:
        return raw_name
    return safe_filename(f"{stem}.{extension}")


def _expected_md5(save: dict[str, Any]) -> str:
    return checksums.normalise_md5(save.get("content_hash"))


def download_save(
    client: RommClient,
    save: dict[str, Any],
    *,
    info,
    system,
    rom_filename: str,
    runtime_dir: Path,
    progress: Optional[Callable[[int, int], None]] = None,
    cancel=None,
    log: Optional[Callable[[str], None]] = None,
) -> dict[str, Any]:
    """Download one RomM save into the system save folder, backing up conflicts."""
    try:
        save_id = int(save.get("id"))
    except (TypeError, ValueError) as exc:
        raise SaveSyncError("The RomM save has no valid id.") from exc
    if save_id <= 0:
        raise SaveSyncError("The RomM save has no valid id.")
    target_name = download_target_name(save, rom_filename)
    folder = save_folder(info, system)
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise SaveSyncError(f"The save folder could not be created: {exc}") from exc
    if folder.is_symlink() or not folder.is_dir():
        raise SaveSyncError(f"RetroDECK's save folder for '{system.name}' is not a folder.")
    target = folder / target_name
    if target.exists() or target.is_symlink():
        if target.is_symlink() or not target.is_file():
            raise SaveSyncError(f"A different file or link already exists at {target}.")
    part = folder / f".{target_name}.recompdeck-part"
    try:
        try:
            part.unlink()
        except FileNotFoundError:
            pass
        if log:
            log(f"Downloading save {target_name} from RomM...")
        client.download_save_content(save_id, part, progress=progress, cancel=cancel)
        if cancel is not None and cancel.is_set():
            raise Cancelled("Save download cancelled.")
        try:
            size = part.stat().st_size
        except OSError as exc:
            raise SaveSyncError(f"The downloaded save is missing: {exc}") from exc
        expected_size = save.get("file_size_bytes")
        if isinstance(expected_size, int) and expected_size > 0 and size != expected_size:
            raise SaveSyncError(
                f"The downloaded save is incomplete ({size} of {expected_size} bytes). It was not kept."
            )
        got = checksums.file_checksums(part, cancel=cancel)
        expected = _expected_md5(save)
        if expected and got["md5"] != expected:
            raise SaveSyncError(
                "The downloaded save does not match RomM's MD5 checksum. It was not kept."
            )
        backup_path: Optional[Path] = None
        if target.exists():
            try:
                existing = checksums.md5_file(target, cancel=cancel)
            except OSError as exc:
                raise SaveSyncError(f"The existing local save could not be read: {exc}") from exc
            if existing == got["md5"]:
                return {
                    "path": str(target),
                    "name": target_name,
                    "unchanged": True,
                    "backup": None,
                    "content_hash": got["md5"],
                    "size": size,
                }
            try:
                backup_path = backup_local_file(target, runtime_dir, "save-backups")
            except OSError as exc:
                raise SaveSyncError(
                    f"The existing local save could not be backed up, so it was not replaced: {exc}"
                ) from exc
        try:
            os.replace(part, target)
            os.chmod(target, 0o600)
        except OSError as exc:
            raise SaveSyncError(f"The downloaded save could not be placed: {exc}") from exc
        if log:
            log(
                f"Downloaded save {target_name} to {target}."
                + (f" Previous save backed up to {backup_path}." if backup_path else "")
            )
        return {
            "path": str(target),
            "name": target_name,
            "unchanged": False,
            "backup": str(backup_path) if backup_path else None,
            "content_hash": got["md5"],
            "size": size,
        }
    finally:
        try:
            if part.exists():
                part.unlink()
        except OSError:
            pass


def upload_save(
    client: RommClient,
    rom_id: int,
    local_path: Path,
    *,
    log: Optional[Callable[[str], None]] = None,
) -> dict[str, Any]:
    """Upload a local save as a new RomM backup version without overwriting server saves."""
    local_path = Path(local_path)
    if local_path.is_symlink() or not local_path.is_file():
        raise SaveSyncError("The local save file no longer exists or is not a regular file.")
    name = safe_filename(local_path.name)
    try:
        size = local_path.stat().st_size
    except OSError as exc:
        raise SaveSyncError(f"The local save file could not be read: {exc}") from exc
    if size > MAX_SAVE_BYTES:
        raise SaveSyncError("The save file is larger than RecompDeck allows to upload.")
    digest = checksums.md5_file(local_path)
    if log:
        log(f"Uploading save {name} to RomM as a new backup version...")
    try:
        response = client.upload_save(
            int(rom_id),
            local_path,
            emulator=UPLOAD_EMULATOR,
            slot=UPLOAD_SLOT,
            autocleanup=True,
            autocleanup_limit=10,
            content_hash=digest,
        )
    except RommError as exc:
        raise SaveSyncError(str(exc)) from exc
    if log:
        log(f"Uploaded save {name} to RomM.")
    return {
        "name": name,
        "size": size,
        "content_hash": digest,
        "save": response,
    }


def save_public(save: dict[str, Any]) -> dict[str, Any]:
    """Only the harmless metadata of a RomM save entry for the QAM."""
    return {
        "id": int(save.get("id") or 0),
        "file_name": str(save.get("file_name") or ""),
        "file_extension": str(save.get("file_extension") or ""),
        "file_size_bytes": int(save.get("file_size_bytes") or 0),
        "emulator": str(save.get("emulator") or ""),
        "slot": str(save.get("slot") or ""),
        "content_hash": checksums.normalise_md5(save.get("content_hash")),
        "created_at": str(save.get("created_at") or ""),
        "updated_at": str(save.get("updated_at") or ""),
        "is_favorite": bool(save.get("is_favorite")),
        "labels": [str(x) for x in (save.get("labels") or []) if isinstance(x, str)],
    }


def newest_save(saves: list[dict[str, Any]]) -> Optional[dict[str, Any]]:
    if not saves:
        return None
    return max(
        saves,
        key=lambda item: (
            str(item.get("updated_at") or item.get("created_at") or ""),
            int(item.get("id") or 0),
        ),
    )
