"""Detect RetroDECK and read its RetroDECK/ES-DE configuration safely.

RetroDECK stores its settings in its Flatpak config directory. ES-DE's
``ROMDirectory`` setting names the ROM root and ES-DE's ``es_systems.xml``
declares each system's folder and accepted file extensions. This module only
reads those files for RecompDeck's emulation fallback; it never edits them.
"""

from __future__ import annotations

import html
import json
import os
import re
import shlex
import shutil
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Optional

from . import roms
from .util import atomic_write_bytes

RETRODECK_APP_ID = "net.retrodeck.retrodeck"
LAUNCHER_DIR_NAME = "retrodeck-launcher"
MAX_SCAN_FILES = 50_000

# RecompLauncher/catalog system id -> preferred ES-DE system name.
ES_SYSTEM_FOR_RECOMP: dict[str, str] = {
    "snes": "snes",
    "nes": "nes",
    "n64": "n64",
    "gb": "gb",
    "gbc": "gbc",
    "gba": "gba",
    "nds": "nds",
    "3ds": "n3ds",
    "gc": "gc",
    "wii": "wii",
    "wiiu": "wiiu",
    "switch": "switch",
    "switch2": "switch2",
    "ps1": "psx",
    "ps2": "ps2",
    "ps3": "ps3",
    "ps4": "ps4",
    "ps5": "ps5",
    "psp": "psp",
    "xbox": "xbox",
    "x360": "xbox360",
    "genesis": "genesis",
    "s32x": "sega32x",
    "gg": "gamegear",
    "sms": "mastersystem",
    "atari2600": "atari2600",
    "vb": "virtualboy",
    "amiga": "amiga",
    "saturn": "saturn",
    "dc": "dreamcast",
    "arcade": "arcade",
    "pce": "pcengine",
    "cdi": "cdi",
}

# ES-DE system names/aliases -> RecompLauncher system id.
_RECOMP_FOR_ES: dict[str, str] = {}
for _recomp, _es_name in ES_SYSTEM_FOR_RECOMP.items():
    _RECOMP_FOR_ES[_es_name] = _recomp
_RECOMP_FOR_ES.update(
    {
        "sfc": "snes",
        "super-nintendo": "snes",
        "super-nintendo-entertainment-system": "snes",
        "famicom": "nes",
        "nintendo-entertainment-system": "nes",
        "nintendo-64": "n64",
        "gameboy": "gb",
        "gameboy-color": "gbc",
        "gameboy-advance": "gba",
        "nintendo-ds": "nds",
        "nintendo-3ds": "3ds",
        "gamecube": "gc",
        "ngc": "gc",
        "megadrive": "genesis",
        "mega-drive": "genesis",
        "sega-genesis": "genesis",
        "sega-mega-drive": "genesis",
        "sega32x": "s32x",
        "sega-32x": "s32x",
        "sega-saturn": "saturn",
        "segadreamcast": "dc",
        "playstation": "ps1",
        "playstation2": "ps2",
        "playstation3": "ps3",
        "playstation-portable": "psp",
        "playstation-vita": "psvita",
        "pcengine": "pce",
        "pc-engine": "pce",
        "turbografx16": "pce",
        "turbografx-16": "pce",
        "atari2600": "atari2600",
        "virtualboy": "vb",
        "wonderswan": "wonderswan",
        "wonderswan-color": "wonderswancolor",
        "neo-geo-pocket": "ngp",
        "neo-geo-pocket-color": "ngpc",
        "neo-geo": "neogeo",
    }
)


def recomp_system_for_es_system(name: str) -> str:
    key = name.strip().lower()
    return _RECOMP_FOR_ES.get(key, key)


@dataclass
class RetroDeckSystem:
    name: str
    recomp_system: str
    folder: Optional[Path]
    extensions: tuple[str, ...] = ()
    fullname: str = ""

    def public(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "recomp_system": self.recomp_system,
            "fullname": self.fullname or self.name,
            "rom_dir": str(self.folder) if self.folder else None,
            "extensions": list(self.extensions),
        }


@dataclass
class RetroDeckInfo:
    found: bool = False
    ready: bool = False
    flatpak_available: bool = False
    flatpak_path: str = ""
    home_path: Optional[Path] = None
    roms_dir: Optional[Path] = None
    saves_dir: Optional[Path] = None
    bios_dir: Optional[Path] = None
    systems: dict[str, RetroDeckSystem] = field(default_factory=dict)
    error: Optional[str] = None
    warnings: list[str] = field(default_factory=list)

    def public(self) -> dict[str, Any]:
        return {
            "found": self.found,
            "ready": self.ready,
            "flatpak_available": self.flatpak_available,
            "home_dir": str(self.home_path) if self.home_path else None,
            "roms_dir": str(self.roms_dir) if self.roms_dir else None,
            "saves_dir": str(self.saves_dir) if self.saves_dir else None,
            "bios_dir": str(self.bios_dir) if self.bios_dir else None,
            "system_count": len(self.systems),
            "systems": [self.systems[name].public() for name in sorted(self.systems)],
            "error": self.error,
            "warnings": list(self.warnings),
        }


def _home(env: Mapping[str, str]) -> Path:
    return Path(env.get("HOME") or os.path.expanduser("~"))


def _config_dir(env: Mapping[str, str]) -> Path:
    return _home(env) / ".var" / "app" / RETRODECK_APP_ID / "config"


def flatpak_command(env: Mapping[str, str]) -> str:
    found = shutil.which("flatpak", path=env.get("PATH"))
    if found:
        return found
    system = Path("/usr/bin/flatpak")
    if system.is_file():
        return str(system)
    return ""


def _expand_path(value: Any, home: Path) -> Optional[Path]:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text or "\x00" in text:
        return None
    text = text.replace("$HOME", str(home)).replace("${HOME}", str(home))
    if text == "~":
        text = str(home)
    elif text.startswith("~/"):
        text = str(home) + text[1:]
    path = Path(text)
    if not path.is_absolute():
        return None
    return path


def parse_retrodeck_json(
    text: str, home: Path
) -> tuple[dict[str, Optional[Path]], Optional[str]]:
    """Read the path values RecompDeck uses from ``retrodeck.json``."""
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        return {}, f"RetroDECK's retrodeck.json is not valid JSON: {exc}"
    if not isinstance(data, dict):
        return {}, "RetroDECK's retrodeck.json has an unexpected format."
    paths = data.get("paths")
    source = paths if isinstance(paths, dict) else data

    def pick(*keys: str) -> Optional[Path]:
        for key in keys:
            if key in source:
                found = _expand_path(source.get(key), home)
                if found is not None:
                    return found
        return None

    result = {
        "home": pick("rd_home_path", "retrodeck_home_path"),
        "roms": pick("roms_path"),
        "saves": pick("saves_path"),
        "bios": pick("bios_path"),
    }
    return result, None


def parse_es_settings_rom_directory(text: str, home: Path) -> Optional[Path]:
    """Read ES-DE's ROMDirectory setting from es_settings.xml-like text."""
    if not text.strip():
        return None
    without_decl = re.sub(r"^\s*<\?xml[^>]*\?>", "", text, count=1, flags=re.IGNORECASE)
    try:
        wrapped = ET.fromstring("<recompdeck_settings>" + without_decl + "</recompdeck_settings>")
        nodes = list(wrapped.iter())
    except ET.ParseError:
        nodes = []
    for node in nodes:
        if node.tag.lower().endswith("string") and node.attrib.get("name") == "ROMDirectory":
            value = node.attrib.get("value")
            path = _expand_path(value, home)
            if path is not None:
                return path
    # ES-DE writes one <string> tag after another without a wrapper; if a
    # malformed file stops the XML parser, read the attribute pair directly.
    match = re.search(
        r"<string\b[^>]*\bname\s*=\s*[\"']ROMDirectory[\"'][^>]*\bvalue\s*=\s*[\"']([^\"']*)[\"']",
        text,
        re.IGNORECASE,
    )
    if match:
        return _expand_path(html.unescape(match.group(1)), home)
    return None


def _system_folder(
    raw_path: str,
    rom_root: Optional[Path],
    system_name: str,
) -> Optional[Path]:
    text = raw_path.strip()
    if not text:
        return rom_root / system_name if rom_root else None
    if "\x00" in text:
        return None
    if "%ROMPATH%" in text:
        if rom_root is None:
            return None
        text = text.replace("%ROMPATH%", str(rom_root))
    if "$HOME" in text or "${HOME}" in text:
        return None
    try:
        path = Path(text).expanduser()
    except RuntimeError:
        return None
    if not path.is_absolute():
        if rom_root is None:
            return None
        path = rom_root / path
    normalized = Path(os.path.normpath(str(path)))
    if rom_root is None:
        return normalized
    root = Path(os.path.normpath(str(rom_root)))
    try:
        normalized.relative_to(root)
    except ValueError:
        return None
    return normalized


def parse_es_systems(
    text: str,
    *,
    rom_root: Optional[Path],
    location: str = "es_systems.xml",
) -> tuple[dict[str, RetroDeckSystem], list[str]]:
    """Parse an ES-DE es_systems.xml into safe system definitions."""
    warnings: list[str] = []
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        return {}, [f"{location} could not be parsed: {exc}"]
    systems: dict[str, RetroDeckSystem] = {}
    for element in root.iter():
        if element.tag.rsplit("}", 1)[-1].lower() != "system":
            continue
        raw_name = (element.findtext("name") or "").strip().lower()
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", raw_name):
            warnings.append(f"{location} contains a system with an invalid name.")
            continue
        raw_folder = (element.findtext("path") or "").strip()
        folder = _system_folder(raw_folder, rom_root, raw_name)
        if folder is None:
            warnings.append(
                f"{location} names a folder for '{raw_name}' outside the RetroDECK ROM folder."
            )
        extensions: list[str] = []
        for item in re.split(r"\s+", (element.findtext("extension") or "").strip()):
            cleaned = item.strip().lower().lstrip(".")
            if cleaned and cleaned not in extensions:
                extensions.append(cleaned)
        systems[raw_name] = RetroDeckSystem(
            name=raw_name,
            recomp_system=recomp_system_for_es_system(raw_name),
            folder=folder,
            extensions=tuple(extensions),
            fullname=(element.findtext("fullname") or raw_name).strip(),
        )
    return systems, warnings


def _es_systems_candidates(env: Mapping[str, str], home: Path) -> list[Path]:
    xdg_data = env.get("XDG_DATA_HOME", "").strip()
    users = []
    if xdg_data:
        users.append(Path(xdg_data) / "flatpak" / "app")
    users.append(home / ".local" / "share" / "flatpak" / "app")
    roots: list[Path] = []
    for base in [*users, Path("/var/lib/flatpak/app")]:
        root = base / RETRODECK_APP_ID / "current" / "active" / "files" / "retrodeck" / "components" / "es-de" / "share" / "es-de" / "resources" / "systems"
        for flavour in ("linux", "unix"):
            path = root / flavour / "es_systems.xml"
            if path not in roots:
                roots.append(path)
    return roots


def es_system_for_recomp(info: RetroDeckInfo, canonical: str) -> Optional[str]:
    key = str(canonical or "").strip().lower()
    if not key:
        return None
    preferred = ES_SYSTEM_FOR_RECOMP.get(key)
    if preferred and preferred in info.systems:
        return preferred
    if key in info.systems:
        return key
    for name, system in info.systems.items():
        if system.recomp_system == key:
            return name
    return None


def resolve_system(info: RetroDeckInfo, value: str) -> Optional[RetroDeckSystem]:
    key = str(value or "").strip().lower()
    if not key:
        return None
    if key in info.systems:
        return info.systems[key]
    es_name = es_system_for_recomp(info, key)
    if es_name:
        return info.systems.get(es_name)
    return None


def detect(env: Mapping[str, str], *, home: Optional[Path] = None) -> RetroDeckInfo:
    """Detect RetroDECK and parse its paths, ES-DE settings and system list."""
    env = dict(env)
    if home is not None:
        env["HOME"] = str(home)
    home_path = _home(env)
    flatpak = flatpak_command(env)
    config = _config_dir(env)
    marker = config / "retrodeck" / "retrodeck.json"
    info = RetroDeckInfo(flatpak_available=bool(flatpak), flatpak_path=flatpak)
    if not marker.is_file():
        return info
    info.found = True
    try:
        marker_text = marker.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        info.error = f"RetroDECK's retrodeck.json could not be read: {exc}"
        return info
    paths, path_error = parse_retrodeck_json(marker_text, home_path)
    if path_error:
        info.error = path_error
        return info
    info.home_path = paths.get("home")
    info.roms_dir = paths.get("roms")
    info.saves_dir = paths.get("saves")
    info.bios_dir = paths.get("bios")
    if info.saves_dir is None and info.home_path is not None:
        info.saves_dir = info.home_path / "saves"
    if info.bios_dir is None and info.home_path is not None:
        info.bios_dir = info.home_path / "bios"

    settings = config / "ES-DE" / "settings" / "es_settings.xml"
    if settings.is_file():
        try:
            es_text = settings.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            info.warnings.append(f"ES-DE settings could not be read: {exc}")
        else:
            configured_root = parse_es_settings_rom_directory(es_text, home_path)
            if configured_root is not None:
                info.roms_dir = configured_root
            elif es_text.strip():
                info.warnings.append("ES-DE ROMDirectory could not be read from es_settings.xml.")

    systems: dict[str, RetroDeckSystem] = {}
    found_any = False
    bundled_found = False
    for candidate in _es_systems_candidates(env, home_path):
        if not candidate.is_file():
            continue
        bundled_found = True
        try:
            xml_text = candidate.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            info.warnings.append(f"ES-DE systems list could not be read: {exc}")
            continue
        parsed, warnings = parse_es_systems(xml_text, rom_root=info.roms_dir, location=candidate.name)
        info.warnings.extend(warnings)
        systems.update(parsed)
        break
    custom = config / "ES-DE" / "custom_systems" / "es_systems.xml"
    if custom.is_file():
        found_any = True
        try:
            xml_text = custom.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            info.warnings.append(f"Custom ES-DE systems list could not be read: {exc}")
        else:
            parsed, warnings = parse_es_systems(xml_text, rom_root=info.roms_dir, location="custom_systems/es_systems.xml")
            info.warnings.extend(warnings)
            systems.update(parsed)
    elif bundled_found:
        found_any = True
    info.systems = systems

    reasons: list[str] = []
    if not found_any:
        reasons.append("ES-DE's es_systems.xml was not found, so no RetroDECK systems are available.")
    elif not systems:
        reasons.append("ES-DE's es_systems.xml lists no systems.")
    if info.roms_dir is None:
        reasons.append("RetroDECK's ROM folder is not configured (no ROMDirectory or roms_path).")
    elif not info.roms_dir.is_dir():
        reasons.append(
            f"RetroDECK's ROM folder {info.roms_dir} does not exist. If it is on an SD card or another drive, insert it."
        )
    if not flatpak:
        reasons.append("The flatpak command was not found, so RetroDECK cannot be launched.")
    if reasons:
        # Keep parse errors visible; warnings alone do not block.
        info.error = " ".join(reasons)
    info.ready = bool(
        info.found
        and not info.error
        and flatpak
        and info.roms_dir is not None
        and info.roms_dir.is_dir()
        and bool(systems)
    )
    return info


def _region_from_name(name: str) -> str:
    low = name.lower()
    if re.search(r"\((?:usa|us|united states)\)", low):
        return "US"
    if re.search(r"\((?:europe|eu|pal)\)", low):
        return "Europe"
    if re.search(r"\((?:japan|jp)\)", low):
        return "Japan"
    return ""


def scan_roms(info: RetroDeckInfo) -> list[dict[str, Any]]:
    """Find local ROM files that RetroDECK/ES-DE would see in its system folders."""
    if not info.found or info.roms_dir is None or not info.systems:
        return []
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    count = 0
    for system_name in sorted(info.systems):
        system = info.systems[system_name]
        folder = system.folder
        if folder is None or not folder.is_dir():
            continue
        allowed = set(system.extensions)
        if not allowed:
            allowed = set(roms.ROM_EXTENSIONS.get(system.recomp_system, set())) | set(roms.DISC_EXTENSIONS) | {"zip", "7z", "gz"}
        pending = [(folder, 0)]
        visited_dirs: set[str] = set()
        while pending:
            directory, depth = pending.pop()
            if depth > 3:
                continue
            try:
                real = str(directory.resolve())
            except OSError:
                real = str(directory)
            if real in visited_dirs:
                continue
            visited_dirs.add(real)
            try:
                entries = list(os.scandir(directory))
            except OSError:
                continue
            for entry in entries:
                count += 1
                if count > MAX_SCAN_FILES:
                    return out
                name = entry.name
                if name.startswith("."):
                    continue
                try:
                    if entry.is_dir(follow_symlinks=False):
                        pending.append((Path(entry.path), depth + 1))
                        continue
                    if not entry.is_file(follow_symlinks=True):
                        continue
                except OSError:
                    continue
                path = Path(entry.path)
                ext = path.suffix.lower().lstrip(".")
                if not ext or ext not in allowed:
                    continue
                key = str(path)
                if key in seen:
                    continue
                seen.add(key)
                try:
                    size = entry.stat(follow_symlinks=True).st_size
                except OSError:
                    size = 0
                title = path.stem
                out.append(
                    {
                        "path": key,
                        "name": name,
                        "title": title,
                        "system": system.recomp_system,
                        "region": _region_from_name(title),
                        "size": size,
                        "source": "local",
                        "retrodeck_system": system.name,
                    }
                )
    out.sort(key=lambda item: (str(item.get("system") or ""), str(item.get("name") or "").casefold()))
    return out


def shortcut_id(es_system: str, name: str) -> str:
    system = re.sub(r"[^a-z0-9_-]+", "-", str(es_system).strip().lower()).strip("-") or "system"
    normalized_name = " ".join(str(name).split()).casefold()
    slug = re.sub(r"[^a-z0-9]+", "-", normalized_name).strip("-")[:40] or "game"
    import hashlib

    digest = hashlib.sha1(f"{system}\0{normalized_name}".encode("utf-8")).hexdigest()[:8]
    out = f"rd-{system}-{slug}-{digest}"
    return out[:80]


def wrapper_path(settings_dir: Path, shortcut_id_value: str) -> Path:
    return Path(settings_dir) / LAUNCHER_DIR_NAME / f"{shortcut_id_value}.sh"


def write_wrapper(path: Path, flatpak: str, es_system: str, rom_path: Path) -> None:
    """Write a small executable wrapper that runs RetroDECK with fixed argv."""
    path = Path(path)
    if path.is_symlink():
        raise OSError("The launcher path is a symbolic link.")
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass
    argv = [flatpak, "run", RETRODECK_APP_ID, "-s", str(es_system), str(rom_path)]
    script = (
        "#!/bin/sh\n"
        "# Generated by RecompDeck. Safe RetroDECK launcher; do not edit.\n"
        "exec " + " ".join(shlex.quote(part) for part in argv) + "\n"
    )
    atomic_write_bytes(path, script.encode("utf-8"), mode=0o700)


def system_accepts_file(system: RetroDeckSystem, filename: str) -> bool:
    if not system.extensions:
        return True
    extension = Path(filename).suffix.lower().lstrip(".")
    return extension in set(system.extensions)
