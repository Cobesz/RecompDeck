"""Download selected RomM ROM files into a local ROM folder safely."""

from __future__ import annotations

import hashlib
import os
import zipfile
import zlib
from pathlib import Path
from typing import Any, Callable, Optional

from .errors import (
    Cancelled,
    RommAuthError,
    RommConfigError,
    RommDownloadError,
    RommError,
    RommNotFoundError,
    RommVersionError,
)
from .romm import RommClient
from .romm_library import parse_virtual_rom_path


def _file_hashes(path: Path, cancel=None) -> dict[str, str]:
    sha1 = hashlib.sha1()
    md5 = hashlib.md5()
    crc = 0
    with open(path, "rb") as handle:
        while True:
            if cancel is not None and cancel.is_set():
                raise Cancelled("Download cancelled.")
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            sha1.update(chunk)
            md5.update(chunk)
            crc = zlib.crc32(chunk, crc)
    return {
        "sha1": sha1.hexdigest().lower(),
        "md5": md5.hexdigest().lower(),
        "crc32": f"{crc & 0xFFFFFFFF:08x}",
    }


def _detail_hashes(rom: dict[str, Any], file_name: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for key, field in (("crc32", "crc_hash"), ("md5", "md5_hash"), ("sha1", "sha1_hash")):
        value = rom.get(field)
        if isinstance(value, str) and value.strip():
            out[key] = value.strip().lower()
    files = rom.get("files")
    if isinstance(files, list):
        match = next(
            (
                item
                for item in files
                if isinstance(item, dict) and item.get("file_name") == file_name
            ),
            None,
        )
        if match is not None:
            for key, field in (("crc32", "crc_hash"), ("md5", "md5_hash"), ("sha1", "sha1_hash")):
                value = match.get(field)
                if isinstance(value, str) and value.strip():
                    out[key] = value.strip().lower()
    return out


def _detail_size(rom: dict[str, Any], file_name: str, default: int = 0) -> int:
    files = rom.get("files")
    if isinstance(files, list):
        match = next(
            (
                item
                for item in files
                if isinstance(item, dict) and item.get("file_name") == file_name
            ),
            None,
        )
        if match is not None:
            try:
                size = int(match.get("file_size_bytes") or 0)
            except (TypeError, ValueError):
                size = 0
            if size > 0:
                return size
    try:
        return max(0, int(rom.get("fs_size_bytes") or default or 0))
    except (TypeError, ValueError):
        return max(0, int(default or 0))


def _hashes_match(got: dict[str, str], expected: dict[str, str]) -> bool:
    checked = 0
    for algo in ("sha1", "md5", "crc32"):
        want = str(expected.get(algo) or "").strip().lower()
        if not want:
            continue
        checked += 1
        if got.get(algo, "").lower() != want:
            return False
    return checked > 0


def _zip_matches_expected(
    local: Path,
    expected: dict[str, str],
    cancel=None,
) -> bool:
    """RomM often lists the hash of the ROM inside a .zip, not of the archive."""
    name_low = local.name.lower()
    if not (name_low.endswith(".zip") or ".zip." in name_low):
        return False
    max_entries = 128
    max_uncompressed = 8 * 1024 * 1024 * 1024
    total_uncompressed = 0
    try:
        with zipfile.ZipFile(local, "r") as archive:
            infos = [info for info in archive.infolist() if not info.is_dir()]
            if not infos or len(infos) > max_entries:
                return False
            for info in infos:
                if info.flag_bits & 0x1:  # encrypted
                    continue
                total_uncompressed += max(0, int(info.file_size or 0))
                if total_uncompressed > max_uncompressed:
                    return False
                sha1 = hashlib.sha1()
                md5 = hashlib.md5()
                crc = 0
                try:
                    with archive.open(info, "r") as handle:
                        while True:
                            if cancel is not None and cancel.is_set():
                                raise Cancelled("Download cancelled.")
                            chunk = handle.read(1024 * 1024)
                            if not chunk:
                                break
                            sha1.update(chunk)
                            md5.update(chunk)
                            crc = zlib.crc32(chunk, crc)
                except (OSError, zipfile.BadZipFile, RuntimeError):
                    continue
                got = {
                    "sha1": sha1.hexdigest().lower(),
                    "md5": md5.hexdigest().lower(),
                    "crc32": f"{crc & 0xFFFFFFFF:08x}",
                }
                if _hashes_match(got, expected):
                    return True
    except (OSError, zipfile.BadZipFile, RuntimeError):
        return False
    return False


def _file_matches_expected(local: Path, expected: dict[str, str], cancel=None) -> bool:
    if not expected:
        return True
    got = _file_hashes(local, cancel=cancel)
    if _hashes_match(got, expected):
        return True
    return _zip_matches_expected(local, expected, cancel=cancel)


def _check_hashes(local: Path, expected: dict[str, str], cancel=None) -> None:
    if not expected:
        return
    if _file_matches_expected(local, expected, cancel=cancel):
        return
    for algo in ("sha1", "md5", "crc32"):
        want = expected.get(algo)
        if want:
            raise RommDownloadError(
                f"The downloaded ROM file does not match its RomM {algo.upper()} checksum. "
                "The file was not kept."
            )
    raise RommDownloadError(
        "The downloaded ROM file does not match its RomM checksum. The file was not kept."
    )


def download_rom_path(
    client: RommClient,
    virtual_path: str,
    dest_dir: Path,
    *,
    progress: Optional[Callable[[int, int], None]] = None,
    cancel=None,
    log: Optional[Callable[[str], None]] = None,
) -> Path:
    """Download one single-file RomM ROM identified by a romm:// virtual path."""
    parsed = parse_virtual_rom_path(virtual_path)
    if parsed is None:
        raise RommConfigError("The selected ROM is not a RomM download reference.")
    rom_id, path_filename = parsed
    try:
        detail = client.get_rom(rom_id)
    except RommNotFoundError as exc:
        raise RommDownloadError(f"The RomM ROM could not be found: {exc}") from exc
    except (RommAuthError, RommConfigError, RommVersionError):
        raise
    except RommError as exc:
        raise RommDownloadError(str(exc)) from exc
    if detail.get("has_file_on_disk") is False:
        raise RommDownloadError("RomM has no file on disk for this ROM.")
    extension = str(detail.get("fs_extension") or "").strip().lower()
    if detail.get("has_multiple_files") or not extension:
        raise RommDownloadError(
            "This RomM entry contains multiple files or a folder. "
            "Multi-file ROM downloads are not supported yet."
        )
    if extension in ("cue", "gdi", "m3u"):
        raise RommDownloadError(
            "This RomM entry is a disc descriptor that needs other files. "
            "Multi-file ROM downloads are not supported yet."
        )
    file_name = detail.get("fs_name")
    if not isinstance(file_name, str) or not file_name.strip():
        file_name = path_filename
    file_name = file_name.strip()
    if file_name != path_filename:
        raise RommDownloadError("RomM changed this ROM's file name. Refresh the library and try again.")
    if file_name in (".", "..") or "/" in file_name or "\\" in file_name or "\x00" in file_name:
        raise RommDownloadError("RomM returned an unsafe ROM file name.")
    dest_dir = Path(dest_dir)
    if dest_dir.exists() and not dest_dir.is_dir():
        raise RommDownloadError("The ROM download folder is not a folder.")
    try:
        dest_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise RommDownloadError(f"The ROM download folder could not be created: {exc}") from exc
    if not dest_dir.is_dir():
        raise RommDownloadError("The ROM download folder is not a folder.")
    target = dest_dir / file_name
    expected_size = _detail_size(detail, file_name)
    expected_hashes = _detail_hashes(detail, file_name)
    if target.exists() or target.is_symlink():
        if target.is_symlink() or not target.is_file():
            raise RommDownloadError(
                f"A different file or link already exists at {target}. Choose another download folder or rename it."
            )
        try:
            same_size = not expected_size or target.stat().st_size == expected_size
            verified = False
            if same_size and expected_hashes:
                verified = _file_matches_expected(target, expected_hashes)
            elif same_size and expected_size:
                verified = True
            if verified:
                if log:
                    log(f"Using existing ROM file at {target}.")
                return target
        except (OSError, RommDownloadError):
            pass
        raise RommDownloadError(
            f"A different file already exists at {target}. Rename or remove it, or choose another download folder."
        )
    part = dest_dir / f".{file_name}.recompdeck-part"
    try:
        try:
            part.unlink()
        except FileNotFoundError:
            pass
        if log:
            log(f"Downloading {file_name} from RomM...")
        client.download_rom_content(
            rom_id,
            file_name,
            part,
            progress=progress,
            cancel=cancel,
        )
        if cancel is not None and cancel.is_set():
            raise Cancelled("Download cancelled.")
        try:
            got_size = part.stat().st_size
        except OSError as exc:
            raise RommDownloadError(f"The downloaded ROM file is missing: {exc}") from exc
        if expected_size and got_size != expected_size:
            raise RommDownloadError(
                f"The downloaded ROM is incomplete ({got_size} of {expected_size} bytes). "
                "The file was not kept."
            )
        _check_hashes(part, expected_hashes, cancel=cancel)
        try:
            os.replace(part, target)
        except OSError as exc:
            raise RommDownloadError(f"The downloaded ROM could not be placed: {exc}") from exc
        return target
    finally:
        try:
            if part.exists():
                part.unlink()
        except OSError:
            pass
