"""Validate local or RomM ROM files against recomp profile dump metadata."""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, field
import hashlib
from pathlib import Path
import re
import threading
import zlib
from typing import Any, Iterable, Optional

_CACHE_LIMIT = 512
_CACHE: "OrderedDict[tuple, tuple[int, dict[str, str]]]" = OrderedDict()
_CACHE_LOCK = threading.Lock()
_HEX_RE = re.compile(r"^[0-9a-f]+$")


@dataclass(frozen=True)
class DumpSpec:
    name: str
    size: Optional[int] = None
    hashes: tuple[tuple[str, str], ...] = ()

    def hash_map(self) -> dict[str, str]:
        return dict(self.hashes)


@dataclass
class DumpResult:
    status: str  # match | mismatch | unknown
    dumps: list[DumpSpec] = field(default_factory=list)
    matched: Optional[DumpSpec] = None
    actual_size: Optional[int] = None
    actual_hashes: dict[str, str] = field(default_factory=dict)
    error: str = ""

    @property
    def ok(self) -> bool:
        return self.status in ("match", "unknown")

    @property
    def message(self) -> str:
        if self.status == "unknown":
            return self.error or "The ROM dump could not be verified yet."
        return ""


def _normalise_crc32(value: Any) -> str:
    text = str(value or "").strip().lower()
    if text.startswith("0x"):
        text = text[2:]
    if text and len(text) <= 8 and _HEX_RE.match(text):
        return text.zfill(8)
    return ""


def _normalise_hash(algo: str, value: Any) -> str:
    if algo == "crc32":
        return _normalise_crc32(value)
    lengths = {"md5": 32, "sha1": 40, "sha256": 64}
    text = str(value or "").strip().lower()
    if text.startswith("0x"):
        text = text[2:]
    if len(text) == lengths[algo] and _HEX_RE.match(text):
        return text
    return ""


def normalise_dumps(raw: Any) -> list[DumpSpec]:
    if not isinstance(raw, list):
        return []
    out: list[DumpSpec] = []
    seen: set[tuple] = set()
    for item in raw:
        if not isinstance(item, dict):
            continue
        hashes: dict[str, str] = {}
        for algo in ("crc32", "md5", "sha1", "sha256"):
            value = _normalise_hash(algo, item.get(algo))
            if value:
                hashes[algo] = value
        size: Optional[int] = None
        raw_size = item.get("size")
        if raw_size is not None and not isinstance(raw_size, bool):
            try:
                parsed = int(raw_size)
            except (TypeError, ValueError):
                parsed = 0
            if parsed > 0:
                size = parsed
        if not hashes and size is None:
            continue
        name = str(item.get("name") or "").strip() or "known dump"
        key = (name, size, tuple(sorted(hashes.items())))
        if key in seen:
            continue
        seen.add(key)
        out.append(DumpSpec(name=name, size=size, hashes=tuple(sorted(hashes.items()))))
    return out


def _required_algos(dumps: Iterable[DumpSpec]) -> tuple[str, ...]:
    algos: set[str] = set()
    for dump in dumps:
        algos.update(algo for algo, _value in dump.hashes)
    return tuple(sorted(algos))


def _hash_file(path: Path, algos: tuple[str, ...], skip: int) -> tuple[int, dict[str, str]]:
    st = path.stat()
    size = max(0, int(st.st_size) - skip)
    key = (str(path), int(st.st_size), int(st.st_mtime_ns), skip, algos)
    with _CACHE_LOCK:
        cached = _CACHE.get(key)
        if cached is not None:
            _CACHE.move_to_end(key)
            return cached
    crc = 0
    hashers = {algo: hashlib.new(algo) for algo in algos if algo != "crc32"}
    with open(path, "rb") as handle:
        if skip:
            handle.seek(skip)
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            if "crc32" in algos:
                crc = zlib.crc32(chunk, crc)
            for hasher in hashers.values():
                hasher.update(chunk)
    hashes: dict[str, str] = {}
    if "crc32" in algos:
        hashes["crc32"] = f"{crc & 0xFFFFFFFF:08x}"
    for algo, hasher in hashers.items():
        hashes[algo] = hasher.hexdigest().lower()
    value = (size, hashes)
    with _CACHE_LOCK:
        _CACHE[key] = value
        _CACHE.move_to_end(key)
        while len(_CACHE) > _CACHE_LIMIT:
            _CACHE.popitem(last=False)
    return value


def _local_variants(path: Path, algos: tuple[str, ...]) -> list[tuple[int, dict[str, str]]]:
    raw = _hash_file(path, algos, 0)
    variants = [raw]
    try:
        st = path.stat()
        size = int(st.st_size)
    except OSError:
        return variants
    ext = path.suffix.lower()
    skip = 0
    if ext in (".smc", ".sfc", ".fig", ".smd") and size > 512:
        skip = 512
    elif ext == ".nes" and size > 16:
        try:
            with open(path, "rb") as handle:
                if handle.read(4) == b"NES\x1a":
                    skip = 16
        except OSError:
            skip = 0
    if skip:
        try:
            stripped = _hash_file(path, algos, skip)
        except OSError:
            stripped = None
        if stripped is not None and stripped[0] > 0:
            variants.append(stripped)
    return variants


def _dump_matches(dump: DumpSpec, signature: tuple[int, dict[str, str]]) -> bool:
    size, hashes = signature
    if dump.size is not None and dump.size != size:
        return False
    for algo, expected in dump.hashes:
        if hashes.get(algo) != expected:
            return False
    return True


def check_local(path: Path, raw_dumps: Any) -> DumpResult:
    dumps = normalise_dumps(raw_dumps)
    if not dumps:
        return DumpResult(status="match", dumps=[])
    algos = _required_algos(dumps)
    try:
        variants = _local_variants(Path(path), algos)
    except OSError as exc:
        return DumpResult(
            status="unknown",
            dumps=dumps,
            error=f"Could not read the ROM dump for verification: {exc}",
        )
    raw_size, raw_hashes = variants[0]
    for dump in dumps:
        for variant in variants:
            if _dump_matches(dump, variant):
                return DumpResult(
                    status="match",
                    dumps=dumps,
                    matched=dump,
                    actual_size=raw_size,
                    actual_hashes=raw_hashes,
                )
    return DumpResult(
        status="mismatch",
        dumps=dumps,
        actual_size=raw_size,
        actual_hashes=raw_hashes,
    )


def check_romm_entry(rom: dict[str, Any], raw_dumps: Any) -> DumpResult:
    dumps = normalise_dumps(raw_dumps)
    if not dumps:
        return DumpResult(status="match", dumps=[])
    raw_hashes = rom.get("romm_hashes")
    hashes: dict[str, str] = {}
    if isinstance(raw_hashes, dict):
        for algo in ("crc32", "md5", "sha1"):
            value = _normalise_hash(algo, raw_hashes.get(algo))
            if value:
                hashes[algo] = value
    size = 0
    try:
        size = max(0, int(rom.get("size") or 0))
    except (TypeError, ValueError):
        size = 0
    if not hashes and not size:
        return DumpResult(
            status="unknown",
            dumps=dumps,
            error="RomM did not provide checksums or a size for this ROM yet.",
        )
    ambiguous = False
    known_mismatch = False
    for dump in dumps:
        failed = False
        incomplete = False
        if dump.size is not None:
            if size and dump.size != size:
                failed = True
            elif not size:
                incomplete = True
        for algo, expected in dump.hashes:
            got = hashes.get(algo)
            if got is None:
                incomplete = True
            elif got != expected:
                failed = True
        if not failed and not incomplete:
            return DumpResult(
                status="match",
                dumps=dumps,
                matched=dump,
                actual_size=size or None,
                actual_hashes=hashes,
            )
        if failed:
            known_mismatch = True
        if incomplete and not failed:
            ambiguous = True
    if ambiguous:
        return DumpResult(
            status="unknown",
            dumps=dumps,
            actual_size=size or None,
            actual_hashes=hashes,
            error="RomM did not provide all checksums needed to verify this ROM.",
        )
    if known_mismatch:
        return DumpResult(
            status="mismatch",
            dumps=dumps,
            actual_size=size or None,
            actual_hashes=hashes,
        )
    return DumpResult(status="unknown", dumps=dumps)


def describe_dumps(raw_dumps: Any, *, limit: int = 2) -> str:
    if isinstance(raw_dumps, (list, tuple)) and all(isinstance(item, DumpSpec) for item in raw_dumps):
        dumps = list(raw_dumps)
    else:
        dumps = normalise_dumps(raw_dumps)
    parts: list[str] = []
    for dump in dumps[:limit]:
        bits = [dump.name]
        crc = dump.hash_map().get("crc32")
        if crc:
            bits.append(f"CRC32 {crc}")
        if dump.size:
            bits.append(f"{dump.size:,} bytes")
        parts.append(" (".join([bits[0], ", ".join(bits[1:]) + ")"]) if len(bits) > 1 else bits[0])
    if len(dumps) > limit:
        parts.append(f"+{len(dumps) - limit} more")
    return "; ".join(parts) if parts else "a known ROM dump"


def mismatch_message(path_or_name: str, result: DumpResult) -> str:
    name = Path(str(path_or_name)).name
    actual: list[str] = []
    crc = result.actual_hashes.get("crc32")
    if crc:
        actual.append(f"CRC32 {crc}")
    if result.actual_size:
        actual.append(f"{result.actual_size:,} bytes")
    found = f" (found {', '.join(actual)})" if actual else ""
    return (
        f"'{name}' is not a supported ROM dump for this recomp. "
        f"Needs {describe_dumps(result.dumps)}{found}."
    )
