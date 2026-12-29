"""Safe downloads of firmware/BIOS/key files from RomM into RetroDECK's BIOS folder."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Callable, Optional

from . import checksums
from .errors import Cancelled, RecompDeckError
from .romm import RommClient, RommError
from .saves import backup_local_file, safe_filename


def firmware_public(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": int(row.get("id") or 0),
        "file_name": str(row.get("file_name") or ""),
        "file_size_bytes": int(row.get("file_size_bytes") or 0),
        "md5_hash": str(row.get("md5_hash") or "").lower(),
        "sha1_hash": str(row.get("sha1_hash") or "").lower(),
        "crc_hash": str(row.get("crc_hash") or "").lower(),
        "platform_id": row.get("platform_id"),
        "platform_slug": str(row.get("platform_slug") or ""),
        "platform_fs_slug": str(row.get("platform_fs_slug") or ""),
        "platform_name": str(row.get("platform_name") or ""),
    }


def _expected_hashes(row: dict[str, Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    for key, field in (("md5", "md5_hash"), ("sha1", "sha1_hash"), ("crc32", "crc_hash")):
        value = str(row.get(field) or "").strip().lower()
        if value:
            out[key] = value
    return out


def _verify(path: Path, expected: dict[str, str], cancel=None) -> None:
    if not expected:
        raise RecompDeckError(
            "RomM lists no checksum for this firmware file, so RecompDeck cannot verify it."
        )
    got = checksums.file_checksums(path, cancel=cancel)
    for algo, want in expected.items():
        if got.get(algo) != want:
            raise RecompDeckError(
                f"The downloaded firmware does not match its RomM {algo.upper()} checksum. It was not kept."
            )


def download_firmware(
    client: RommClient,
    row: dict[str, Any],
    *,
    info,
    runtime_dir: Path,
    progress: Optional[Callable[[int, int], None]] = None,
    cancel=None,
    log: Optional[Callable[[str], None]] = None,
) -> dict[str, Any]:
    try:
        firmware_id = int(row.get("id"))
    except (TypeError, ValueError) as exc:
        raise RecompDeckError("The RomM firmware entry has no valid id.") from exc
    if firmware_id <= 0:
        raise RecompDeckError("The RomM firmware entry has no valid id.")
    file_name = safe_filename(row.get("file_name"))
    expected = _expected_hashes(row)
    if not expected:
        raise RecompDeckError(
            "RomM lists no checksum for this firmware file, so RecompDeck cannot verify it."
        )
    if info.bios_dir is None:
        raise RecompDeckError("RetroDECK's BIOS folder is not configured (no bios_path).")
    bios_dir = Path(info.bios_dir)
    if bios_dir.exists() and (bios_dir.is_symlink() or not bios_dir.is_dir()):
        raise RecompDeckError("RetroDECK's BIOS folder is not a safe folder.")
    if not bios_dir.exists():
        if not bios_dir.parent.is_dir():
            raise RecompDeckError(
                f"RetroDECK's BIOS folder {bios_dir} does not exist. Insert the drive or start RetroDECK first."
            )
        try:
            bios_dir.mkdir(parents=True, exist_ok=False)
        except OSError as exc:
            raise RecompDeckError(f"The BIOS folder could not be created: {exc}") from exc
    target = bios_dir / file_name
    if target.exists() or target.is_symlink():
        if target.is_symlink() or not target.is_file():
            raise RecompDeckError(f"A different file or link already exists at {target}.")
        try:
            existing_ok = True
            got = checksums.file_checksums(target, cancel=cancel)
            for algo, want in expected.items():
                if got.get(algo) != want:
                    existing_ok = False
                    break
        except Cancelled:
            raise
        except (OSError, RecompDeckError):
            existing_ok = False
        if existing_ok:
            if log:
                log(f"Using existing firmware file at {target}.")
            return {
                "path": str(target),
                "name": file_name,
                "downloaded": False,
                "backup": None,
                "size": target.stat().st_size,
            }
    part = bios_dir / f".{file_name}.recompdeck-part"
    backup: Optional[Path] = None
    try:
        try:
            part.unlink()
        except FileNotFoundError:
            pass
        if log:
            log(f"Downloading firmware {file_name} from RomM...")
        try:
            client.download_firmware(firmware_id, file_name, part, progress=progress, cancel=cancel)
        except RommError as exc:
            raise RecompDeckError(str(exc)) from exc
        if cancel is not None and cancel.is_set():
            raise Cancelled("Firmware download cancelled.")
        _verify(part, expected, cancel=cancel)
        expected_size = row.get("file_size_bytes")
        if isinstance(expected_size, int) and expected_size > 0 and part.stat().st_size != expected_size:
            raise RecompDeckError(
                f"The downloaded firmware is incomplete ({part.stat().st_size} of {expected_size} bytes). It was not kept."
            )
        if target.exists():
            try:
                backup = backup_local_file(target, runtime_dir, "firmware-backups")
            except OSError as exc:
                raise RecompDeckError(
                    f"The existing firmware file could not be backed up, so it was not replaced: {exc}"
                ) from exc
        try:
            os.replace(part, target)
            os.chmod(target, 0o600)
        except OSError as exc:
            raise RecompDeckError(f"The firmware file could not be placed: {exc}") from exc
        if log:
            log(
                f"Downloaded firmware {file_name} to {target}."
                + (f" Previous file backed up to {backup}." if backup else "")
            )
        return {
            "path": str(target),
            "name": file_name,
            "downloaded": True,
            "backup": str(backup) if backup else None,
            "size": target.stat().st_size,
        }
    finally:
        try:
            if part.exists():
                part.unlink()
        except OSError:
            pass
