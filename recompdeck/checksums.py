"""Small streaming checksum helpers shared by save and firmware handling."""

from __future__ import annotations

import hashlib
import zlib
from pathlib import Path
from typing import Optional


def file_checksums(path: Path, *, cancel=None) -> dict[str, str]:
    """Return lowercase MD5, SHA-1 and CRC32 values for a file."""
    from .errors import Cancelled

    md5 = hashlib.md5()
    sha1 = hashlib.sha1()
    crc = 0
    with open(path, "rb") as handle:
        while True:
            if cancel is not None and cancel.is_set():
                raise Cancelled("Operation cancelled.")
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            md5.update(chunk)
            sha1.update(chunk)
            crc = zlib.crc32(chunk, crc)
    return {
        "md5": md5.hexdigest().lower(),
        "sha1": sha1.hexdigest().lower(),
        "crc32": f"{crc & 0xFFFFFFFF:08x}",
    }


def md5_file(path: Path, *, cancel=None) -> str:
    return file_checksums(path, cancel=cancel)["md5"]


def normalise_md5(value: object) -> str:
    text = str(value or "").strip().lower()
    if len(text) == 32 and all(ch in "0123456789abcdef" for ch in text):
        return text
    return ""


def sha256_file(path: Path, *, cancel=None) -> str:
    """Return the lowercase SHA-256 of a file."""
    from .errors import Cancelled

    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            if cancel is not None and cancel.is_set():
                raise Cancelled("Operation cancelled.")
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest().lower()
