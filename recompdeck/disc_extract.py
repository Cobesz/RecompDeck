"""Extract disc images for manifest inputs with `extract` (xdvdfs or iso9660)."""

from __future__ import annotations

import os
import shutil
import struct
import subprocess
import threading
from pathlib import Path
from typing import Callable, Optional

from .errors import ArchiveError, Cancelled
from .util import safe_relative

XDVDFS_MAGIC = b"MICROSOFT*XBOX*MEDIA"
SECTOR = 2048
MAX_DIR_SIZE = 64 * 1024 * 1024
MAX_FILE_SIZE = 16 * 1024 * 1024 * 1024
KNOWN_VOLUME_OFFSETS = (0x10000, 0x18310000, 0xFDA0000, 0x2090000)


def _check_cancel(cancel: Optional[threading.Event]) -> None:
    if cancel is not None and cancel.is_set():
        raise Cancelled("Disc extraction cancelled.")


def find_xdvdfs_base(path: Path) -> Optional[int]:
    size = path.stat().st_size
    candidates = list(KNOWN_VOLUME_OFFSETS)
    with open(path, "rb") as f:
        for magic_at in candidates:
            if magic_at + 32 > size:
                continue
            f.seek(magic_at)
            if f.read(len(XDVDFS_MAGIC)) == XDVDFS_MAGIC:
                return magic_at - 0x10000
        # Some trimmed images/tools place the descriptor at other sectors.
        f.seek(0)
        limit = min(size, 128 * 1024 * 1024)
        pos = 0
        while pos + len(XDVDFS_MAGIC) <= limit:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            idx = chunk.find(XDVDFS_MAGIC)
            if idx >= 0:
                base = pos + idx - 0x10000
                if base >= 0:
                    return base
            pos += len(chunk) - len(XDVDFS_MAGIC) + 1
            f.seek(pos)
    return None


def _read_table(image: Path, base: int, sector: int, size: int) -> bytes:
    if size <= 0 or size > MAX_DIR_SIZE:
        raise ArchiveError("XDVDFS directory is too large or invalid.")
    offset = base + sector * SECTOR
    if offset < base or offset >= image.stat().st_size:
        raise ArchiveError("XDVDFS directory points outside the image.")
    with open(image, "rb") as f:
        f.seek(offset)
        data = f.read(size)
    if len(data) != size:
        raise ArchiveError("XDVDFS image is incomplete.")
    return data


def extract_xdvdfs(
    image: Path,
    dest: Path,
    *,
    progress: Optional[Callable[[int, int], None]] = None,
    cancel: Optional[threading.Event] = None,
) -> None:
    base = find_xdvdfs_base(image)
    if base is None:
        raise ArchiveError("No XDVDFS volume found in this image.")
    file_size = image.stat().st_size
    with open(image, "rb") as f:
        f.seek(base + 0x10000)
        head = f.read(32)
    if len(head) < 28 or head[: len(XDVDFS_MAGIC)] != XDVDFS_MAGIC:
        raise ArchiveError("Invalid XDVDFS volume descriptor.")
    root_sector, root_size = struct.unpack_from("<II", head, 20)
    root_table = _read_table(image, base, root_sector, root_size)
    dest.mkdir(parents=True, exist_ok=True)
    total_guess = 0
    done = 0

    def walk(table: bytes, offset: int, prefix: str, visited: set[int]) -> None:
        nonlocal done, total_guess
        if offset in visited or offset + 14 > len(table):
            return
        visited.add(offset)
        left, right, sector, size, attrs, name_len = struct.unpack_from("<HHIIBB", table, offset)
        if name_len == 0 or offset + 14 + name_len > len(table):
            return
        raw_name = table[offset + 14 : offset + 14 + name_len]
        name = raw_name.decode("utf-8", "replace").replace("\x00", "")
        padded = (offset + 14 + name_len + 3) & ~3
        if left:
            walk(table, left * 4, prefix, visited)
        if name and name not in (".", "..") and "/" not in name and "\\" not in name:
            rel = f"{prefix}/{name}" if prefix else name
            if attrs & 0x10:
                sub = _read_table(image, base, sector, size)
                (dest / rel).mkdir(parents=True, exist_ok=True)
                walk(sub, 0, rel, set())
            else:
                if not safe_relative(rel) or size > MAX_FILE_SIZE:
                    raise ArchiveError("Unsafe path or oversized file in XDVDFS image.")
                target = dest / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                total_guess = max(total_guess, size)
                data_offset = base + sector * SECTOR
                if data_offset < base or data_offset + size > file_size:
                    raise ArchiveError("XDVDFS file points outside the image.")
                with open(image, "rb") as src, open(target, "wb") as out:
                    src.seek(data_offset)
                    remaining = size
                    while remaining > 0:
                        _check_cancel(cancel)
                        chunk = src.read(min(1024 * 1024, remaining))
                        if not chunk:
                            raise ArchiveError("XDVDFS image is incomplete.")
                        out.write(chunk)
                        remaining -= len(chunk)
                        done += len(chunk)
                        if progress:
                            progress(done, max(total_guess, done))
        if right:
            walk(table, right * 4, prefix, visited)

    walk(root_table, 0, "", set())
    if progress:
        progress(max(done, 1), max(done, 1))


def extract_iso9660(
    image: Path,
    dest: Path,
    *,
    progress: Optional[Callable[[int, int], None]] = None,
    cancel: Optional[threading.Event] = None,
) -> None:
    seven = shutil.which("7z") or shutil.which("7zz") or shutil.which("7za")
    if not seven:
        raise ArchiveError("7z is required to extract an ISO9660 disc.")
    _check_cancel(cancel)
    listing = subprocess.run(
        [seven, "l", "-slt", str(image)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=180,
    )
    if listing.returncode != 0:
        raise ArchiveError("Cannot read the ISO image.")
    for line in listing.stdout.splitlines():
        if line.startswith("Path = "):
            path = line[len("Path = ") :].strip()
            if path and path != str(image) and not safe_relative(path.replace("\\", "/")):
                raise ArchiveError("The ISO image contains an unsafe path.")
    dest.mkdir(parents=True, exist_ok=True)
    _check_cancel(cancel)
    proc = subprocess.run(
        [seven, "x", "-y", "-bd", f"-o{dest}", str(image)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=3600,
    )
    if proc.returncode != 0:
        raise ArchiveError("Cannot extract the ISO image.")
    if progress:
        progress(1, 1)


def extract_disc(
    image: Path,
    kind: str,
    dest: Path,
    *,
    progress: Optional[Callable[[int, int], None]] = None,
    cancel: Optional[threading.Event] = None,
) -> None:
    kind = kind.strip().lower()
    if kind == "xdvdfs":
        extract_xdvdfs(image, dest, progress=progress, cancel=cancel)
    elif kind == "iso9660":
        extract_iso9660(image, dest, progress=progress, cancel=cancel)
    else:
        raise ArchiveError(f"Unknown disc extraction type: {kind}")
