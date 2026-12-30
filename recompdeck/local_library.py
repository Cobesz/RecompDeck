"""Local ROM library support using the ES-DE per-system folder layout.

The local library is a first-class ROM source next to RomM. New folders use
ES-DE system folder names (for example ``snes``, ``psx``, ``n3ds``) so the
same directory can be used by RetroDECK/ES-DE and RecompLauncher. Existing
non-ES-DE folders are still scanned with the extension fallback.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional

from . import retrodeck, roms
from .errors import RecompDeckError

MAX_LOCAL_ROMS = 200_000
MAX_LOCAL_DIRS = 20

SYSTEM_DISPLAY_NAMES: dict[str, str] = {
    "snes": "Super Nintendo",
    "nes": "NES",
    "n64": "Nintendo 64",
    "gb": "Game Boy",
    "gbc": "Game Boy Color",
    "gba": "Game Boy Advance",
    "nds": "Nintendo DS",
    "3ds": "Nintendo 3DS",
    "gc": "GameCube",
    "wii": "Wii",
    "wiiu": "Wii U",
    "switch": "Nintendo Switch",
    "switch2": "Nintendo Switch 2",
    "ps1": "PlayStation",
    "ps2": "PlayStation 2",
    "ps3": "PlayStation 3",
    "ps4": "PlayStation 4",
    "ps5": "PlayStation 5",
    "psp": "PSP",
    "psvita": "PS Vita",
    "xbox": "Xbox",
    "x360": "Xbox 360",
    "genesis": "Sega Genesis",
    "s32x": "Sega 32X",
    "gg": "Game Gear",
    "sms": "Master System",
    "atari2600": "Atari 2600",
    "vb": "Virtual Boy",
    "amiga": "Amiga",
    "saturn": "Sega Saturn",
    "dc": "Dreamcast",
    "arcade": "Arcade",
    "pce": "PC Engine",
    "cdi": "CD-i",
    "ngp": "Neo Geo Pocket",
    "ngpc": "Neo Geo Pocket Color",
    "wonderswan": "WonderSwan",
    "wonderswancolor": "WonderSwan Color",
    "neogeo": "Neo Geo",
    "ports": "Ports",
    "scummvm": "ScummVM",
    "desktop": "Desktop",
}

# Canonical RecompLauncher system id -> preferred ES-DE system folder name.
_PREFERRED_ES: dict[str, str] = dict(retrodeck.ES_SYSTEM_FOR_RECOMP)
_PREFERRED_ES.update(
    {
        "nds": "nds",
        "ds": "nds",
        "psvita": "psvita",
        "ngp": "ngp",
        "ngpc": "ngpc",
        "wonderswan": "wonderswan",
        "wonderswancolor": "wonderswancolor",
        "neogeo": "neogeo",
    }
)

_DISC_CANONICAL = {
    "ps1", "ps2", "ps3", "ps4", "ps5", "psp", "psvita", "xbox", "x360",
    "saturn", "dc", "gc", "wii", "wiiu", "pce", "arcade", "cdi", "neogeo",
}
_EXTRA_EXTENSIONS: dict[str, set[str]] = {
    "genesis": {"md", "gen", "smd", "bin", "32x"},
    "pce": {"pce", "sgx", "bin", "iso", "chd", "cue"},
    "arcade": {"zip", "7z"},
    "ports": {"sh", "love", "py", "html"},
    "scummvm": {"scummvm", "zip"},
    "desktop": {"desktop", "sh"},
}


def _normal_folder_key(value: str) -> str:
    parts = []
    for part in str(value).replace("\\", "/").split("/"):
        if not part:
            continue
        # ES-DE folder names and common aliases differ only in case/punctuation.
        parts.append(re.sub(r"[^a-z0-9]+", "", part.lower()))
    return "/".join(parts)


def _builtin_extensions(canonical: str) -> tuple[str, ...]:
    exts: set[str] = set()
    key = canonical
    if canonical == "nds":
        key = "ds"
    if canonical == "3ds":
        key = "3ds"
    exts.update(roms.ROM_EXTENSIONS.get(key, ()))
    if canonical in _DISC_CANONICAL:
        exts.update(roms.DISC_EXTENSIONS)
    exts.update(_EXTRA_EXTENSIONS.get(canonical, ()))
    if canonical == "switch2":
        exts.update({"nup", "nsp", "xci", "xcz", "nsz"})
    return tuple(sorted(exts))


def _truncate(value: str, limit: int = 240) -> str:
    return value if len(value) <= limit else value[: limit - 1] + "…"


@dataclass
class SystemEntry:
    es_name: str
    canonical: str
    folder: str
    fullname: str
    extensions: tuple[str, ...] = ()
    recomp_system: str = ""

    def public(self) -> dict[str, Any]:
        return {
            "name": self.es_name,
            "folder": self.folder,
            "recomp_system": self.canonical,
            "fullname": self.fullname,
            "extensions": list(self.extensions),
        }


@dataclass
class RomLayout:
    """System folders and extension rules for a local ES-DE style library."""

    entries: dict[str, SystemEntry] = field(default_factory=dict)
    canonical_to_es: dict[str, str] = field(default_factory=dict)
    folder_map: dict[str, str] = field(default_factory=dict)
    known_extensions: set[str] = field(default_factory=set)

    def es_for_canonical(self, canonical: str) -> Optional[str]:
        key = str(canonical or "").strip().lower()
        if key in self.canonical_to_es:
            return self.canonical_to_es[key]
        preferred = _PREFERRED_ES.get(key)
        if preferred and preferred in self.entries:
            return preferred
        if key in self.entries:
            return key
        for entry in self.entries.values():
            if entry.recomp_system == key:
                return entry.es_name
        return None

    def entry_for_canonical(self, canonical: str) -> Optional[SystemEntry]:
        es_name = self.es_for_canonical(canonical)
        return self.entries.get(es_name) if es_name else None

    def folder_for_canonical(self, canonical: str) -> str:
        entry = self.entry_for_canonical(canonical)
        if entry and entry.folder:
            return entry.folder
        preferred = _PREFERRED_ES.get(str(canonical or "").strip().lower())
        return preferred or str(canonical or "").strip().lower() or "other"

    def system_for_parts(self, parts: Iterable[str]) -> Optional[tuple[str, str]]:
        cleaned = [part for part in parts if part]
        if not cleaned:
            return None
        keys = [_normal_folder_key(part) for part in cleaned]
        for count in range(len(keys), 0, -1):
            key = "/".join(keys[:count])
            es_name = self.folder_map.get(key)
            if es_name and es_name in self.entries:
                entry = self.entries[es_name]
                return entry.canonical, entry.es_name
        return None

    def system_for_relative(self, relative: Path) -> Optional[tuple[str, str]]:
        return self.system_for_parts(relative.parts[:-1])

    def extensions_for(self, es_name: str) -> tuple[str, ...]:
        entry = self.entries.get(es_name)
        return entry.extensions if entry else ()

    def public(self) -> dict[str, Any]:
        return {
            "systems": [entry.public() for entry in sorted(self.entries.values(), key=lambda e: e.es_name)],
        }


def _add_alias(mapping: dict[str, str], alias: str, es_name: str) -> None:
    key = _normal_folder_key(alias)
    if key and key not in mapping:
        mapping[key] = es_name


def _builtin_entries() -> dict[str, SystemEntry]:
    entries: dict[str, SystemEntry] = {}
    canonical_names = set(_PREFERRED_ES)
    canonical_names.update(
        {
            "snes", "nes", "n64", "gb", "gbc", "gba", "nds", "3ds", "gc", "wii",
            "wiiu", "switch", "switch2", "ps1", "ps2", "ps3", "ps4", "ps5", "psp",
            "xbox", "x360", "genesis", "s32x", "gg", "sms", "atari2600", "vb",
            "amiga", "saturn", "dc", "arcade", "pce", "cdi", "ngp", "ngpc",
            "wonderswan", "wonderswancolor", "neogeo",
        }
    )
    for canonical in sorted(canonical_names):
        es_name = _PREFERRED_ES.get(canonical, canonical)
        if es_name in entries:
            continue
        entries[es_name] = SystemEntry(
            es_name=es_name,
            canonical=canonical,
            folder=es_name,
            fullname=SYSTEM_DISPLAY_NAMES.get(canonical, es_name),
            extensions=_builtin_extensions(canonical),
            recomp_system=canonical,
        )
    return entries


def layout_for(info: Optional["retrodeck.RetroDeckInfo"] = None) -> RomLayout:
    """Build a local library layout from ES-DE systems when available.

    RetroDECK's ES-DE declarations are authoritative when present. Built-in
    ES-DE-compatible entries fill gaps such as Switch 2 or a machine without
    RetroDECK installed.
    """
    builtin = _builtin_entries()
    entries: dict[str, SystemEntry] = {}
    if info is not None and info.systems:
        for es_name, system in sorted(info.systems.items()):
            canonical = system.recomp_system or retrodeck.recomp_system_for_es_system(es_name)
            folder = system.relative_folder or es_name
            extensions = system.extensions or _builtin_extensions(canonical)
            entries[es_name] = SystemEntry(
                es_name=es_name,
                canonical=canonical,
                folder=folder,
                fullname=system.fullname or SYSTEM_DISPLAY_NAMES.get(canonical, es_name),
                extensions=tuple(extensions),
                recomp_system=canonical,
            )
    for es_name, entry in builtin.items():
        if entry.canonical in {item.canonical for item in entries.values()}:
            continue
        entries[es_name] = entry

    canonical_to_es: dict[str, str] = {}
    for entry in entries.values():
        preferred = _PREFERRED_ES.get(entry.canonical)
        current = canonical_to_es.get(entry.canonical)
        if current is None:
            canonical_to_es[entry.canonical] = entry.es_name
        elif preferred and entry.es_name == preferred:
            canonical_to_es[entry.canonical] = entry.es_name

    folder_map: dict[str, str] = {}
    for entry in entries.values():
        _add_alias(folder_map, entry.folder, entry.es_name)
        _add_alias(folder_map, entry.es_name, entry.es_name)
        # Unknown ES-DE systems use their own folder/name; keep both aliases.
    for canonical, es_name in canonical_to_es.items():
        _add_alias(folder_map, canonical, es_name)
    for origin, aliases in roms.CONSOLE_FOLDERS:
        es_name = canonical_to_es.get(origin) or _PREFERRED_ES.get(origin)
        if es_name and es_name in entries:
            for alias in aliases:
                _add_alias(folder_map, alias, es_name)
    for canonical, es_name in _PREFERRED_ES.items():
        if es_name in entries:
            _add_alias(folder_map, canonical, es_name)
    for alias, canonical in getattr(retrodeck, "_RECOMP_FOR_ES", {}).items():
        es_name = canonical_to_es.get(canonical)
        if es_name and es_name in entries:
            _add_alias(folder_map, alias, es_name)

    known: set[str] = set(roms.DISC_EXTENSIONS)
    known.update(roms.ROM_EXTENSIONS["snes"])
    for exts in roms.ROM_EXTENSIONS.values():
        known.update(exts)
    for exts in _EXTRA_EXTENSIONS.values():
        known.update(exts)
    known.update({"md", "gen", "smd", "bin", "rom", "zip", "7z"})
    for entry in entries.values():
        known.update(entry.extensions)

    return RomLayout(
        entries=entries,
        canonical_to_es=canonical_to_es,
        folder_map=folder_map,
        known_extensions=known,
    )


def _is_useful_extension(ext: str, layout: RomLayout) -> bool:
    return bool(ext) and (ext in layout.known_extensions or ext in roms.DISC_EXTENSIONS)


def _dir_stats(path: Path, layout: RomLayout, env: Mapping[str, str]) -> dict[str, Any]:
    raw = str(path)
    result: dict[str, Any] = {
        "path": raw,
        "exists": False,
        "is_dir": False,
        "writable": False,
        "network": False,
        "games": 0,
        "systems": {},
        "warnings": [],
    }
    try:
        expanded = path.expanduser()
        result["exists"] = expanded.exists()
        result["is_dir"] = expanded.is_dir()
        result["writable"] = expanded.is_dir() and os.access(expanded, os.W_OK)
        result["network"] = retrodeck.is_network_mount(expanded) if expanded.is_dir() else False
    except OSError as exc:
        result["warnings"].append(f"Could not inspect {_truncate(raw)}: {exc}")
    return result


def scan_local_dirs(
    dirs: Iterable[str],
    layout: Optional[RomLayout] = None,
    env: Optional[Mapping[str, str]] = None,
    *,
    max_files: int = MAX_LOCAL_ROMS,
) -> dict[str, Any]:
    """Scan configured local ROM folders with ES-DE folder-first detection."""
    env = dict(os.environ if env is None else env)
    layout = layout if layout is not None else layout_for(None)
    out_roms: list[dict[str, Any]] = []
    dir_stats: list[dict[str, Any]] = []
    warnings: list[str] = []
    seen_paths: set[str] = set()
    seen_dirs: set[str] = set()
    total_files = 0
    for raw_dir in dirs:
        if not isinstance(raw_dir, str) or not raw_dir.strip():
            continue
        root = Path(raw_dir).expanduser()
        stats = _dir_stats(root, layout, env)
        dir_stats.append(stats)
        if not stats["exists"]:
            stats["warnings"].append(f"ROM folder does not exist: {_truncate(str(root))}")
            warnings.extend(stats["warnings"])
            continue
        if not stats["is_dir"]:
            stats["warnings"].append(f"ROM folder is not a folder: {_truncate(str(root))}")
            warnings.extend(stats["warnings"])
            continue
        if stats["network"]:
            stats["warnings"].append(
                f"ROM folder is on a network share; skipped: {_truncate(str(root))}"
            )
            warnings.extend(stats["warnings"])
            continue
        try:
            root_real = root.resolve()
        except OSError:
            root_real = root
        pending: list[Path] = [root]
        skipped_unknown = 0
        while pending:
            directory = pending.pop()
            try:
                real_dir = directory.resolve()
            except OSError:
                real_dir = directory
            key = str(real_dir)
            if key in seen_dirs:
                continue
            seen_dirs.add(key)
            try:
                entries = list(os.scandir(directory))
            except OSError as exc:
                message = f"Could not read ROM folder {_truncate(str(directory))}: {exc}"
                stats["warnings"].append(message)
                warnings.append(message)
                continue
            for entry in entries:
                total_files += 1
                if total_files > max_files:
                    message = f"Local ROM scan stopped after {max_files} files."
                    stats["warnings"].append(message)
                    warnings.append(message)
                    pending.clear()
                    break
                name = entry.name
                low = name.lower()
                try:
                    if entry.is_dir(follow_symlinks=False):
                        if name.startswith(".") or low in (
                            "node_modules", "windows", "system volume information",
                        ):
                            continue
                        pending.append(Path(entry.path))
                        continue
                    if not entry.is_file(follow_symlinks=False):
                        continue
                except OSError:
                    continue
                path = Path(entry.path)
                ext = path.suffix.lower().lstrip(".")
                if not _is_useful_extension(ext, layout):
                    continue
                try:
                    relative = path.relative_to(root)
                except ValueError:
                    relative = Path(path.name)
                resolved = layout.system_for_relative(relative)
                system = ""
                es_name = ""
                if resolved is not None:
                    system, es_name = resolved
                else:
                    # Existing flat or non-ES-DE folders get a best-effort
                    # extension/folder fallback, without requiring a rename.
                    guess = roms._detect_system(path)
                    if guess:
                        system = guess
                        found_es = layout.es_for_canonical(system)
                        es_name = found_es or _PREFERRED_ES.get(system, system)
                    else:
                        skipped_unknown += 1
                        continue
                if not system:
                    skipped_unknown += 1
                    continue
                try:
                    size = entry.stat(follow_symlinks=False).st_size
                except OSError:
                    size = 0
                normalized = os.path.normpath(str(path))
                if normalized in seen_paths:
                    continue
                seen_paths.add(normalized)
                out_roms.append(
                    {
                        "path": str(path),
                        "name": path.name,
                        "title": roms.display_title(path.stem),
                        "system": system,
                        "retrodeck_system": es_name,
                        "region": "",
                        "size": size,
                        "source": "local",
                    }
                )
                stats["games"] += 1
                systems_count = stats["systems"]
                systems_count[system] = int(systems_count.get(system, 0)) + 1
        if skipped_unknown:
            message = (
                f"{skipped_unknown} file(s) in {_truncate(str(root))} were skipped because "
                "their system could not be determined."
            )
            stats["warnings"].append(message)
            warnings.append(message)
        _ = root_real
    out_roms.sort(key=lambda item: str(item.get("path") or "").casefold())
    return {
        "roms": out_roms,
        "dirs": dir_stats,
        "warnings": warnings[:20],
    }


def normalize_rom_dir(value: str, home: Optional[Path] = None) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if "\x00" in text or "\n" in text or "\r" in text:
        raise RecompDeckError("The ROM folder path contains invalid characters.")
    path = Path(text).expanduser()
    if not path.is_absolute():
        base = Path(home) if home is not None else Path.home()
        path = base / path
    return os.path.normpath(str(path))


def check_rom_dir(
    path: str,
    *,
    layout: Optional[RomLayout] = None,
    env: Optional[Mapping[str, str]] = None,
    create: bool = False,
) -> dict[str, Any]:
    env = dict(os.environ if env is None else env)
    home = Path(env.get("HOME") or Path.home())
    normalized = normalize_rom_dir(path, home=home)
    if not normalized:
        raise RecompDeckError("Enter a ROM folder path.")
    target = Path(normalized)
    created = False
    error: Optional[str] = None
    if create and not target.exists():
        try:
            target.mkdir(parents=True, exist_ok=True)
            created = True
        except OSError as exc:
            error = f"Could not create the ROM folder: {exc}"
    layout = layout if layout is not None else layout_for(None)
    scan = scan_local_dirs([normalized], layout, env)
    stats = scan["dirs"][0] if scan["dirs"] else {
        "path": normalized,
        "exists": target.exists(),
        "is_dir": target.is_dir(),
        "writable": target.is_dir() and os.access(target, os.W_OK),
        "network": False,
        "games": 0,
        "systems": {},
        "warnings": [],
    }
    warnings = list(scan.get("warnings") or [])
    if error:
        warnings.insert(0, error)
    return {
        "path": normalized,
        "exists": bool(stats.get("exists")),
        "created": created,
        "is_dir": bool(stats.get("is_dir")),
        "writable": bool(stats.get("writable")),
        "network": bool(stats.get("network")),
        "games": int(stats.get("games") or 0),
        "systems": dict(stats.get("systems") or {}),
        "warnings": warnings,
        "error": error,
    }


def resolve_system_folder(
    root: str | Path,
    canonical: str,
    layout: Optional[RomLayout] = None,
) -> Path:
    """Pick an existing system folder under root or return the ES-DE default."""
    layout = layout if layout is not None else layout_for(None)
    base = Path(root).expanduser()
    if base.is_dir():
        try:
            children = sorted(base.iterdir(), key=lambda p: p.name.casefold())
        except OSError:
            children = []
        matches: list[Path] = []
        for child in children:
            if not child.is_dir():
                continue
            found = layout.system_for_parts([child.name])
            if found and found[0] == canonical:
                matches.append(child)
        if matches:
            preferred_name = layout.folder_for_canonical(canonical).split("/")[-1].casefold()
            for candidate in matches:
                if candidate.name.casefold() == preferred_name:
                    return candidate
            return matches[0]
    return download_target(base, canonical, layout)


def download_target(
    root: str | Path,
    canonical: str,
    layout: Optional[RomLayout] = None,
) -> Path:
    layout = layout if layout is not None else layout_for(None)
    folder = layout.folder_for_canonical(canonical)
    parts = [part for part in str(folder).replace("\\", "/").split("/") if part and part not in (".", "..")]
    if not parts:
        parts = ["other"]
    return Path(root).expanduser() / Path(*parts)
