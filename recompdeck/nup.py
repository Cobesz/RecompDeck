"""Read the build ID of a Nintendo Switch `.nup` package or extracted `exefs/main`."""

from __future__ import annotations

import struct
import subprocess
import tempfile
from pathlib import Path
from typing import Optional

NONE = 0xFFFFFFFF
NSO_HEAD = 0x60
ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"


def _u32(b: bytes, o: int) -> int:
    return struct.unpack_from("<I", b, o)[0]


def _u64(b: bytes, o: int) -> int:
    return struct.unpack_from("<Q", b, o)[0]


def _at(f, pos: int, n: int) -> bytes:
    f.seek(pos)
    data = f.read(n)
    if len(data) != n:
        raise ValueError("incomplete")
    return data


def _id_of_header(head: bytes) -> str:
    if len(head) < NSO_HEAD or head[:4] != b"NSO0":
        raise ValueError("no valid NSO header")
    return head[0x40:0x60].hex()


def _zstd_prefix(data: bytes, limit: int = NSO_HEAD) -> bytes:
    try:
        from compression import zstd  # type: ignore[attr-defined]

        dctx = zstd.ZstdDecompressor()
        out = dctx.decompress(data)
        return out[:limit]
    except Exception:
        pass
    try:
        import zstandard  # type: ignore

        dctx = zstandard.ZstdDecompressor()
        return dctx.decompressobj().decompress(data)[:limit]
    except Exception:
        pass
    try:
        with tempfile.NamedTemporaryFile(delete=True) as tmp:
            tmp.write(data)
            tmp.flush()
            proc = subprocess.run(
                ["zstd", "-dc", tmp.name],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=10,
            )
        if proc.returncode == 0:
            return proc.stdout[:limit]
    except (OSError, subprocess.SubprocessError):
        pass
    raise ValueError("cannot decompress zstd frame")


def _read_main(f, file_len: int, size: int, off: int, stored: int, codec: int) -> str:
    if off >= file_len:
        raise ValueError("incomplete package")
    first = _at(f, off, 4)
    if codec == 0 and first == b"NSO0":
        if size < NSO_HEAD:
            raise ValueError("incomplete NSO")
        return _id_of_header(_at(f, off, NSO_HEAD))
    if codec != 1 and first != ZSTD_MAGIC:
        return _id_of_header(first)
    limit = stored if codec == 1 else min(size + 65536, file_len - off)
    limit = min(limit, file_len - off)
    f.seek(off)
    data = f.read(max(0, limit))
    return _id_of_header(_zstd_prefix(data))


def build_id_of_package(path: Path) -> str:
    path = Path(path)
    file_len = path.stat().st_size
    with open(path, "rb") as f:
        head = _at(f, 0, 0x80)
        if head[:4] != b"NUP\x01":
            raise ValueError("not a Nintendo Switch .nup package")
        declared = _u64(head, 0x40)
        if declared and file_len < declared:
            raise ValueError("the .nup file is incomplete")
        toc = _at(f, 0x80, 0x30)
        if toc[:4] != b"TOC\x01":
            raise ValueError("invalid NUP table of contents")
        nt = _u32(toc, 4)
        nd, nf, soff, ssz = _u64(toc, 8), _u64(toc, 16), _u64(toc, 24), _u64(toc, 32)
        if nt == 0 or nt > 64 or nd == 0 or nd > (1 << 24) or nf > (1 << 24) or soff > file_len or ssz > file_len:
            raise ValueError("invalid NUP table")
        titles = _at(f, 0xB0, nt * 0x40)
        newest: Optional[tuple[int, int]] = None
        for i in range(nt):
            exefs = _u32(titles, i * 0x40 + 12)
            version = _u32(titles, i * 0x40 + 20)
            if newest is None or version > newest[1]:
                newest = (exefs, version)
        if newest is None or newest[0] == NONE or newest[0] >= nd:
            raise ValueError("the package has no exefs")
        exefs = newest[0]
        dirs_at = 0xB0 + 0x40 * nt
        files_at = dirs_at + 24 * nd
        kids_at = files_at + 80 * nf
        strings_at = 0x80 + soff
        entry = _at(f, dirs_at + 24 * exefs, 24)
        first, count = _u32(entry, 8), _u32(entry, 12)
        if count > 4096 or kids_at > strings_at or first + count > (strings_at - kids_at) // 4:
            raise ValueError("invalid exefs directory")
        kids = _at(f, kids_at + 4 * first, count * 4)
        for k in range(count):
            node = _u32(kids, k * 4)
            if node < nd or node >= nd + nf:
                continue
            rec = _at(f, files_at + 80 * (node - nd), 80)
            name_off, name_len = _u32(rec, 0), _u32(rec, 4)
            if name_len != 4 or name_off + name_len > ssz:
                continue
            if _at(f, strings_at + name_off, 4) != b"main":
                continue
            size, off, stored = _u64(rec, 8), _u64(rec, 16), _u64(rec, 24)
            codec = rec[64]
            return _read_main(f, file_len, size, off, stored, codec)
    raise ValueError("the package has no exefs/main")


def build_id_of_input(path: Path) -> Optional[str]:
    path = Path(path)
    if path.is_dir():
        main = path / "exefs" / "main"
        if not main.is_file():
            return None
        try:
            with open(main, "rb") as f:
                return _id_of_header(f.read(NSO_HEAD))
        except (OSError, ValueError):
            return None
    if not path.is_file():
        return None
    try:
        with open(path, "rb") as f:
            if f.read(4) == b"NUP\x01":
                return build_id_of_package(path)
    except (OSError, ValueError):
        return None
    return None
