"""RomM library conversion and caching for RecompDeck's ROM matching.

A RomM ROM is turned into the same lightweight shape RecompLauncher stores for
local ROMs, with a ``romm://<id>/<filename>`` virtual path and ``source=romm``.
The existing name/system matching can therefore use both sources side by side.
"""

from __future__ import annotations

import hashlib
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from .errors import RommAuthError, RommConfigError, RommError, RommVersionError
from .romm import RommClient
from .util import atomic_write_json, read_json

ROMM_VIRTUAL_PREFIX = "romm://"
CACHE_TTL_SECONDS = 300
MAX_ROMS = 100_000
PAGE_SIZE = 100


def _key(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    return re.sub(r"[^a-z0-9]+", "-", value.strip().lower()).strip("-")


def _compact(value: str) -> str:
    return value.replace("-", "")


# Aliases for RomM platform slug/fs_slug/name -> RecompLauncher/catalog system.
_ALIASES: dict[str, set[str]] = {
    "n64": {"n64", "nintendo64", "nintendo-64"},
    "snes": {
        "snes", "super-nintendo", "super-nintendo-entertainment-system", "super-famicom", "sfc",
        "supernintendo", "supernintendoentertainmentsystem",
    },
    "nes": {"nes", "nintendo-entertainment-system", "famicom", "nintendoentertainmentsystem"},
    "gb": {"gb", "game-boy", "gameboy"},
    "gbc": {"gbc", "game-boy-color", "gameboy-color", "gameboycolor"},
    "gba": {"gba", "game-boy-advance", "gameboy-advance", "gameboyadvance"},
    "nds": {"nds", "ds", "nintendo-ds", "nintendods"},
    "3ds": {"3ds", "n3ds", "nintendo-3ds", "new-nintendo-3ds", "nintendo3ds"},
    "gc": {"gc", "ngc", "gamecube", "nintendo-gamecube", "nintendo-game-cube", "nintendogamecube"},
    "wii": {"wii", "nintendo-wii", "nintendowii"},
    "wiiu": {"wiiu", "wii-u", "nintendo-wii-u", "nintendowiiu"},
    "switch": {"switch", "ns", "nsw", "nintendo-switch", "nintendoswitch"},
    "switch2": {"switch2", "ns2", "nintendo-switch-2", "switch-2", "nintendoswitch2"},
    "ps1": {"ps1", "psx", "ps", "playstation", "sony-playstation", "sonyplaystation", "ps-1"},
    "ps2": {"ps2", "playstation2", "playstation-2", "sony-playstation-2", "sonyplaystation2"},
    "ps3": {"ps3", "playstation3", "playstation-3", "sony-playstation-3", "sonyplaystation3"},
    "ps4": {"ps4", "playstation4", "playstation-4", "sony-playstation-4", "sonyplaystation4"},
    "ps5": {"ps5", "playstation5", "playstation-5", "sony-playstation-5", "sonyplaystation5"},
    "psp": {"psp", "playstation-portable", "playstationportable", "sony-psp"},
    "xbox": {"xbox", "microsoft-xbox", "xbox-original", "microsoftxbox"},
    "x360": {"x360", "xbox360", "xbox-360", "microsoft-xbox-360", "microsoftxbox360"},
    "genesis": {
        "genesis", "megadrive", "mega-drive", "sega-genesis", "sega-mega-drive",
        "segagenesis", "segamegadrive",
    },
    "s32x": {"s32x", "sega32x", "32x", "sega-32x", "sega32x"},
    "gg": {"gg", "gamegear", "game-gear", "sega-game-gear", "segagamegear"},
    "sms": {"sms", "mastersystem", "master-system", "sega-master-system", "segamastersystem"},
    "atari2600": {"atari2600", "2600", "atari-2600"},
    "vb": {"vb", "virtualboy", "virtual-boy", "virtualboy"},
    "amiga": {"amiga", "commodore-amiga", "commodoreamiga"},
    "saturn": {"saturn", "sega-saturn", "segasaturn"},
    "dc": {"dc", "dreamcast", "sega-dreamcast", "segadreamcast"},
    "arcade": {"arcade", "mame"},
    "pce": {"pce", "tg16", "turbografx16", "turbografx-16", "pc-engine", "pcengine"},
    "cdi": {"cdi", "cd-i", "philips-cdi"},
}

_LOOKUP: dict[str, str] = {}
for _system, _names in _ALIASES.items():
    _LOOKUP[_system] = _system
    for _name in _names:
        _LOOKUP[_key(_name)] = _system
        _LOOKUP[_compact(_key(_name))] = _system


def recomp_system_for_platform(platform: dict[str, Any]) -> Optional[str]:
    """Map a RomM platform to the system name RecompLauncher profiles use."""
    if not isinstance(platform, dict):
        return None
    for field_name in ("slug", "fs_slug", "name"):
        value = platform.get(field_name)
        if not isinstance(value, str) or not value.strip():
            continue
        normalized = _key(value)
        for candidate in (normalized, _compact(normalized)):
            found = _LOOKUP.get(candidate)
            if found:
                return found
    return None


def _region(rom: dict[str, Any]) -> str:
    raw = rom.get("regions")
    if not isinstance(raw, list):
        return ""
    for item in raw:
        if not isinstance(item, str) or not item.strip():
            continue
        low = item.strip().lower()
        if low in ("usa", "us", "united states", "north america", "ntsc-u"):
            return "US"
        if low in ("europe", "eu", "pal", "ntsc-e"):
            return "Europe"
        if low in ("japan", "jp", "ntsc-j"):
            return "Japan"
        return item.strip()
    return ""


def virtual_rom_path(rom_id: int, filename: str) -> str:
    return f"{ROMM_VIRTUAL_PREFIX}{int(rom_id)}/{filename}"


def parse_virtual_rom_path(path: str) -> Optional[tuple[int, str]]:
    if not isinstance(path, str) or not path.startswith(ROMM_VIRTUAL_PREFIX):
        return None
    rest = path[len(ROMM_VIRTUAL_PREFIX) :]
    id_text, sep, filename = rest.partition("/")
    if not sep or not filename:
        raise RommConfigError("The RomM download reference is incomplete.")
    try:
        rom_id = int(id_text)
    except ValueError as exc:
        raise RommConfigError("The RomM download reference has an invalid ROM id.") from exc
    if rom_id <= 0:
        raise RommConfigError("The RomM download reference has an invalid ROM id.")
    if filename in (".", "..") or "/" in filename or "\\" in filename or "\x00" in filename:
        raise RommConfigError("The RomM download reference has an unsafe file name.")
    return rom_id, filename


def _hashes(rom: dict[str, Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    for key, source in (("crc32", "crc_hash"), ("md5", "md5_hash"), ("sha1", "sha1_hash")):
        value = rom.get(source)
        if isinstance(value, str) and value.strip():
            out[key] = value.strip().lower()
    return out


def rom_to_entry(
    rom: dict[str, Any],
    system: str,
    *,
    platform_name: str = "",
    platform_slug: str = "",
    platform_fs_slug: str = "",
) -> Optional[dict[str, Any]]:
    try:
        rom_id = int(rom.get("id"))
    except (TypeError, ValueError):
        return None
    if rom_id <= 0:
        return None
    fs_name = rom.get("fs_name")
    if not isinstance(fs_name, str) or not fs_name.strip():
        return None
    fs_name = fs_name.strip()
    if fs_name in (".", "..") or "/" in fs_name or "\\" in fs_name or "\x00" in fs_name:
        return None
    if rom.get("has_file_on_disk") is False:
        return None
    title = rom.get("name")
    if not isinstance(title, str) or not title.strip():
        title = Path(fs_name).stem
    size = 0
    try:
        size = max(0, int(rom.get("fs_size_bytes") or 0))
    except (TypeError, ValueError):
        size = 0
    extension = str(rom.get("fs_extension") or "").strip().lower()
    multi_file = (
        bool(rom.get("has_multiple_files"))
        or not extension
        or extension in ("cue", "gdi", "m3u")
    )
    virtual = virtual_rom_path(rom_id, fs_name)
    return {
        "path": virtual,
        "name": fs_name,
        "title": title.strip(),
        "system": system,
        "region": _region(rom),
        "size": size,
        "source": "romm",
        "romm_id": rom_id,
        "romm_file_name": fs_name,
        "romm_available": True,
        "romm_multi_file": multi_file,
        "romm_hashes": _hashes(rom),
        "romm_tags": [str(t) for t in (rom.get("tags") or []) if isinstance(t, str)],
        "romm_revision": str(rom.get("revision") or ""),
        "romm_version": str(rom.get("version") or ""),
        "platform_name": platform_name or str(rom.get("platform_name") or ""),
        "platform_slug": platform_slug or str(rom.get("platform_slug") or ""),
        "platform_fs_slug": platform_fs_slug or str(rom.get("platform_fs_slug") or ""),
    }


def _platform_summary(platform: dict[str, Any], system: str) -> Optional[dict[str, Any]]:
    try:
        pid = int(platform.get("id"))
    except (TypeError, ValueError):
        return None
    if pid <= 0:
        return None
    name = platform.get("name") or platform.get("slug") or platform.get("fs_slug") or str(pid)
    return {
        "id": pid,
        "name": str(name),
        "slug": str(platform.get("slug") or ""),
        "fs_slug": str(platform.get("fs_slug") or ""),
        "system": system,
        "rom_count": int(platform.get("rom_count") or 0) if isinstance(platform.get("rom_count"), int) else 0,
    }


@dataclass
class RommLibraryData:
    roms: list[dict[str, Any]] = field(default_factory=list)
    platforms: list[dict[str, Any]] = field(default_factory=list)
    fetched_at: int = 0
    offline: bool = False
    from_cache: bool = False
    error: Optional[str] = None


def fetch_library(client: RommClient) -> RommLibraryData:
    platforms_raw = client.list_platforms()
    platforms: list[dict[str, Any]] = []
    roms: list[dict[str, Any]] = []
    for platform in platforms_raw:
        system = recomp_system_for_platform(platform)
        if not system:
            continue
        summary = _platform_summary(platform, system)
        if summary is None:
            continue
        platforms.append(summary)
        platform_id = summary["id"]
        platform_name = summary["name"]
        platform_slug = summary["slug"]
        platform_fs_slug = summary["fs_slug"]
        offset = 0
        while len(roms) < MAX_ROMS:
            page = client.list_roms([platform_id], limit=PAGE_SIZE, offset=offset, with_files=False)
            items = page.get("items") if isinstance(page, dict) else None
            if not isinstance(items, list):
                raise RommError("RomM's ROM list has an unexpected format.")
            for raw in items:
                if not isinstance(raw, dict):
                    continue
                entry = rom_to_entry(
                    raw,
                    system,
                    platform_name=platform_name,
                    platform_slug=platform_slug,
                    platform_fs_slug=platform_fs_slug,
                )
                if entry is not None:
                    roms.append(entry)
            if len(items) < PAGE_SIZE:
                break
            offset += len(items)
        if len(roms) >= MAX_ROMS:
            break
    return RommLibraryData(roms=roms, platforms=platforms, fetched_at=int(time.time()))


def _cache_path(cache_dir: Path, base_url: str) -> Path:
    digest = hashlib.sha256(base_url.encode("utf-8")).hexdigest()[:24]
    return Path(cache_dir) / f"romm-{digest}.json"


def load_library(
    client: RommClient,
    cache_dir: Path,
    *,
    force: bool = False,
    ttl: int = CACHE_TTL_SECONDS,
) -> RommLibraryData:
    path = _cache_path(cache_dir, client.base_url)
    cached: Optional[RommLibraryData] = None
    try:
        raw = read_json(path)
        if isinstance(raw, dict) and raw.get("base_url") == client.base_url:
            platforms = raw.get("platforms")
            roms = raw.get("roms")
            fetched_at = raw.get("fetched_at")
            if (
                isinstance(platforms, list)
                and isinstance(roms, list)
                and all(isinstance(p, dict) for p in platforms)
                and all(isinstance(r, dict) for r in roms)
                and isinstance(fetched_at, int)
            ):
                cached = RommLibraryData(
                    roms=roms,
                    platforms=platforms,
                    fetched_at=fetched_at,
                    offline=False,
                    from_cache=True,
                )
    except (OSError, ValueError):
        cached = None

    now = int(time.time())
    if cached is not None and not force and ttl > 0 and now - cached.fetched_at < ttl:
        return cached
    try:
        fresh = fetch_library(client)
        fresh.from_cache = False
        try:
            Path(cache_dir).mkdir(parents=True, exist_ok=True)
            atomic_write_json(
                path,
                {
                    "base_url": client.base_url,
                    "fetched_at": fresh.fetched_at,
                    "platforms": fresh.platforms,
                    "roms": fresh.roms,
                },
                mode=0o600,
            )
        except OSError:
            pass
        return fresh
    except RommError as exc:
        if isinstance(exc, (RommAuthError, RommConfigError, RommVersionError)):
            raise
        if cached is not None:
            cached.offline = True
            cached.error = str(exc)
            return cached
        raise
