"""Detect RetroDECK and read its RetroDECK/ES-DE configuration safely.

RetroDECK stores its settings in its Flatpak config directory. ES-DE's
``ROMDirectory`` setting names the ROM root and ES-DE's ``es_systems.xml``
declares each system's folder and accepted file extensions. This module only
reads those files for RecompDeck's emulation fallback; it never edits them.
"""

from __future__ import annotations

import glob
import json
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Optional

from . import roms
from .errors import Cancelled, RecompDeckError
from .launcher import session_env, _check_started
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
    commands: tuple[str, ...] = ()
    emulator_available: bool = False
    relative_folder: str = ""

    def public(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "recomp_system": self.recomp_system,
            "fullname": self.fullname or self.name,
            "rom_dir": str(self.folder) if self.folder else None,
            "relative_folder": self.relative_folder,
            "extensions": list(self.extensions),
            "emulator_available": self.emulator_available,
        }


@dataclass
class RetroDeckInfo:
    found: bool = False
    installed: bool = False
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
            "installed": self.installed,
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


def _xml_unescape(value: str) -> str:
    text = str(value)
    text = re.sub(
        r"&#x([0-9a-fA-F]+);",
        lambda match: chr(int(match.group(1), 16)) if int(match.group(1), 16) < 0x110000 else "",
        text,
    )
    text = re.sub(
        r"&#(\d+);",
        lambda match: chr(int(match.group(1))) if int(match.group(1)) < 0x110000 else "",
        text,
    )
    return (
        text.replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&quot;", '"')
        .replace("&apos;", "'")
        .replace("&amp;", "&")
    )


def _xml_attrs(text: str) -> dict[str, str]:
    attrs: dict[str, str] = {}
    pattern = re.compile(r"([A-Za-z_:][A-Za-z0-9_.:-]*)\s*=\s*(?:\"([^\"]*)\"|'([^']*)')")
    for match in pattern.finditer(text):
        attrs[match.group(1).lower()] = _xml_unescape(
            match.group(2) if match.group(2) is not None else match.group(3) or ""
        )
    return attrs


def parse_es_settings_rom_directory(text: str, home: Path) -> Optional[Path]:
    """Read ES-DE's ROMDirectory setting without needing an XML module."""
    if not text.strip():
        return None
    without_decl = re.sub(r"^\s*<\?xml[^>]*\?>", "", text, count=1, flags=re.IGNORECASE)
    for match in re.finditer(r"<\s*string\b([^>]*)>", without_decl, re.IGNORECASE):
        attrs = _xml_attrs(match.group(1))
        if attrs.get("name") == "ROMDirectory":
            path = _expand_path(attrs.get("value"), home)
            if path is not None:
                return path
    return None


def _relative_system_folder(raw_path: str, system_name: str) -> str:
    """Return the system folder relative to the ES-DE ROM root, if safe."""
    text = raw_path.strip()
    if not text:
        return system_name
    if "\x00" in text or "$HOME" in text or "${HOME}" in text:
        return ""
    if "%ROMPATH%" in text:
        text = text.replace("%ROMPATH%", "").strip()
    elif text.startswith("/") or text.startswith("~"):
        # An absolute custom system folder cannot be used as a portable local
        # ES-DE layout; the standard folder name remains the fallback.
        return ""
    text = text.replace("\\", "/")
    parts = [part for part in text.split("/") if part not in ("", ".")]
    if not parts or any(part == ".." or "%" in part for part in parts):
        return ""
    return "/".join(parts)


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
    if not re.search(r"<\s*systemList\b", text, re.IGNORECASE) or not re.search(
        r"<\s*/\s*systemList\s*>", text, re.IGNORECASE
    ):
        return {}, [f"{location} could not be parsed: missing systemList root."]
    cleaned = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)
    systems: dict[str, RetroDeckSystem] = {}

    def tag_text(block: str, tag: str) -> str:
        match = re.search(
            rf"<\s*{tag}\b[^>]*>(.*?)<\s*/\s*{tag}\s*>",
            block,
            re.IGNORECASE | re.DOTALL,
        )
        if not match:
            return ""
        value = match.group(1)
        value = re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", value, flags=re.DOTALL)
        return _xml_unescape(value).strip()

    for block_match in re.finditer(
        r"<\s*system\b[^>]*>(.*?)<\s*/\s*system\s*>",
        cleaned,
        re.IGNORECASE | re.DOTALL,
    ):
        block = block_match.group(1)
        raw_name = tag_text(block, "name").lower()
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", raw_name):
            warnings.append(f"{location} contains a system with an invalid name.")
            continue
        raw_folder = tag_text(block, "path")
        folder = _system_folder(raw_folder, rom_root, raw_name)
        commands: list[str] = []
        for command_match in re.finditer(
            r"<\s*command\b[^>]*>(.*?)<\s*/\s*command\s*>",
            block,
            re.IGNORECASE | re.DOTALL,
        ):
            command = _xml_unescape(command_match.group(1)).strip()
            if command:
                commands.append(command)
        if folder is None:
            warnings.append(
                f"{location} names a folder for '{raw_name}' outside the RetroDECK ROM folder."
            )
        extensions: list[str] = []
        for item in re.split(r"\s+", tag_text(block, "extension")):
            cleaned_ext = item.strip().lower().lstrip(".")
            if cleaned_ext and cleaned_ext not in extensions:
                extensions.append(cleaned_ext)
        systems[raw_name] = RetroDeckSystem(
            name=raw_name,
            recomp_system=recomp_system_for_es_system(raw_name),
            folder=folder,
            extensions=tuple(extensions),
            fullname=tag_text(block, "fullname") or raw_name,
            commands=tuple(commands),
            relative_folder=_relative_system_folder(raw_folder, raw_name),
        )
    return systems, warnings


def flatpak_app_bases(env: Mapping[str, str], home: Optional[Path] = None) -> list[Path]:
    env = env
    home_path = Path(home) if home is not None else _home(env)
    bases: list[Path] = []
    xdg_data = env.get("XDG_DATA_HOME", "").strip()
    if xdg_data:
        bases.append(Path(xdg_data) / "flatpak" / "app")
    bases.append(home_path / ".local" / "share" / "flatpak" / "app")
    bases.append(Path("/var/lib/flatpak/app"))
    out: list[Path] = []
    for base in bases:
        if base not in out:
            out.append(base)
    return out


def deployment_files_root(env: Mapping[str, str], home: Optional[Path] = None) -> Optional[Path]:
    """The host path that RetroDECK's sandbox sees as ``/app``."""
    home_path = Path(home) if home is not None else _home(env)
    for base in flatpak_app_bases(env, home_path):
        app = base / RETRODECK_APP_ID
        candidates = [app / "current" / "active" / "files"]
        try:
            for found in sorted(glob.glob(str(app / "*" / "*" / "active" / "files"))):
                candidates.append(Path(found))
        except OSError:
            pass
        for candidate in candidates:
            if candidate.is_dir():
                return candidate
    return None


def parse_es_find_rules(text: str) -> tuple[dict[str, dict[str, list[str]]], dict[str, list[str]]]:
    """Parse ES-DE es_find_rules.xml into emulator and core lookup rules."""
    cleaned = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)
    emulators: dict[str, dict[str, list[str]]] = {}
    cores: dict[str, list[str]] = {}

    def entries_in(block: str) -> list[str]:
        out: list[str] = []
        for match in re.finditer(r"<\s*entry\b[^>]*>(.*?)<\s*/\s*entry\s*>", block, re.IGNORECASE | re.DOTALL):
            value = _xml_unescape(re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", match.group(1), flags=re.DOTALL)).strip()
            if value:
                out.append(value)
        return out

    for match in re.finditer(
        r"<\s*emulator\b([^>]*)>(.*?)<\s*/\s*emulator\s*>",
        cleaned,
        re.IGNORECASE | re.DOTALL,
    ):
        name = _xml_attrs(match.group(1)).get("name", "").strip().upper()
        if not name:
            continue
        rules = emulators.setdefault(name, {"staticpath": [], "systempath": []})
        for rule_match in re.finditer(
            r"<\s*rule\b([^>]*)>(.*?)<\s*/\s*rule\s*>",
            match.group(2),
            re.IGNORECASE | re.DOTALL,
        ):
            kind = _xml_attrs(rule_match.group(1)).get("type", "").strip().lower()
            values = entries_in(rule_match.group(2))
            if kind in rules and values:
                for value in values:
                    if value not in rules[kind]:
                        rules[kind].append(value)
    for match in re.finditer(
        r"<\s*core\b([^>]*)>(.*?)<\s*/\s*core\s*>",
        cleaned,
        re.IGNORECASE | re.DOTALL,
    ):
        name = _xml_attrs(match.group(1)).get("name", "").strip().upper()
        if not name:
            continue
        values = cores.setdefault(name, [])
        for rule_match in re.finditer(
            r"<\s*rule\b[^>]*>(.*?)<\s*/\s*rule\s*>",
            match.group(2),
            re.IGNORECASE | re.DOTALL,
        ):
            for value in entries_in(rule_match.group(1)):
                if value not in values:
                    values.append(value)
    return emulators, cores


def _merge_find_rules(
    target: tuple[dict[str, dict[str, list[str]]], dict[str, list[str]]],
    extra: tuple[dict[str, dict[str, list[str]]], dict[str, list[str]]],
) -> None:
    emulators, cores = target
    extra_emulators, extra_cores = extra
    for name, rules in extra_emulators.items():
        current = emulators.setdefault(name, {"staticpath": [], "systempath": []})
        for kind in ("staticpath", "systempath"):
            for value in rules.get(kind, []):
                if value not in current[kind]:
                    current[kind].append(value)
    for name, values in extra_cores.items():
        current_core = cores.setdefault(name, [])
        for value in values:
            if value not in current_core:
                current_core.append(value)


def _sandbox_path(
    value: str, env: Mapping[str, str], home: Path, files_root: Optional[Path]
) -> Path:
    text = value.strip()
    if text == "~":
        text = str(home)
    elif text.startswith("~/"):
        text = str(home) + text[1:]
    if files_root is not None:
        if text == "/app":
            text = str(files_root)
        elif text.startswith("/app/"):
            text = str(files_root) + text[len("/app"):]
    app_config = home / ".var" / "app" / RETRODECK_APP_ID / "config"
    app_data = home / ".var" / "app" / RETRODECK_APP_ID / "data"
    if text == "/var/config":
        text = str(app_config)
    elif text.startswith("/var/config/"):
        text = str(app_config) + text[len("/var/config"):]
    elif text == "/var/data":
        text = str(app_data)
    elif text.startswith("/var/data/"):
        text = str(app_data) + text[len("/var/data"):]
    return Path(text)


def _path_exists_with_glob(path: Path, *, want_dir: bool = False) -> bool:
    text = str(path)
    if any(ch in text for ch in "*?["):
        try:
            matches = glob.glob(text)
        except OSError:
            return False
        return any((Path(m).is_dir() if want_dir else Path(m).is_file()) for m in matches)
    return path.is_dir() if want_dir else path.is_file()


def _system_command_exists(
    entry: str, env: Mapping[str, str], home: Path, files_root: Optional[Path]
) -> bool:
    if shutil.which(entry, path=env.get("PATH")):
        return True
    for base in (
        Path("/var/lib/flatpak/exports/bin"),
        home / ".local" / "share" / "flatpak" / "exports" / "bin",
        home / ".local" / "bin",
        Path("/usr/bin"),
        Path("/usr/local/bin"),
        Path("/bin"),
    ):
        candidate = base / entry
        if candidate.exists():
            return True
    return False


def _resolve_symlinked_dir(
    base: Path, files_root: Optional[Path]
) -> Path:
    """Resolve a Flatpak-sandbox symlink to its host path when needed."""
    try:
        if base.is_symlink():
            target = Path(os.readlink(base))
            text = str(target)
            if not target.is_absolute():
                return (base.parent / target).resolve()
            if files_root is not None and (text == "/app" or text.startswith("/app/")):
                return Path(str(files_root) + text[len("/app") :])
            if text == "/var/config":
                return base.parent
            if text.startswith("/var/config/"):
                # Callers pass host ~/.var/app paths; remap only if a link
                # inside the sandbox points at /var/config itself.
                return Path(str(base.parent) + text[len("/var/config") :])
    except OSError:
        pass
    return base


def command_emulator_available(
    command: str,
    emulators: dict[str, dict[str, list[str]]],
    cores: dict[str, list[str]],
    env: Mapping[str, str],
    home: Path,
    files_root: Optional[Path],
) -> bool:
    """Whether every emulator/core placeholder in one ES-DE command is installed."""
    tokens = re.findall(r"%EMULATOR_([A-Za-z0-9_-]+)%", command)
    if not tokens:
        return False
    for token in tokens:
        rules = emulators.get(token.upper())
        if not rules:
            return False
        available = False
        for entry in rules.get("staticpath", []):
            if _path_exists_with_glob(_sandbox_path(entry, env, home, files_root)):
                available = True
                break
        if not available:
            for entry in rules.get("systempath", []):
                if _system_command_exists(entry, env, home, files_root):
                    available = True
                    break
        if not available:
            return False
    for match in re.finditer(r"%CORE_([A-Za-z0-9_-]+)%(?:/([^\s\"']+))?", command):
        name = match.group(1).upper()
        relative = match.group(2)
        directories = cores.get(name) or []
        if not directories:
            return False
        found = False
        for entry in directories:
            base = _resolve_symlinked_dir(
                _sandbox_path(entry, env, home, files_root), files_root
            )
            if relative:
                candidate = base / relative.lstrip("/")
                if _path_exists_with_glob(candidate):
                    found = True
                    break
            elif base.is_dir():
                found = True
                break
        if not found:
            return False
    return True


def _es_systems_candidates(env: Mapping[str, str], home: Path) -> list[Path]:
    roots: list[Path] = []
    files_root = deployment_files_root(env, home)
    bases: list[Path] = []
    if files_root is not None:
        bases.append(files_root / "retrodeck" / "components" / "es-de" / "share" / "es-de" / "resources" / "systems")
    for base in flatpak_app_bases(env, home):
        bases.append(
            base
            / RETRODECK_APP_ID
            / "current"
            / "active"
            / "files"
            / "retrodeck"
            / "components"
            / "es-de"
            / "share"
            / "es-de"
            / "resources"
            / "systems"
        )
    for systems_dir in bases:
        for flavour in ("linux", "unix"):
            path = systems_dir / flavour / "es_systems.xml"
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


_NETWORK_FILESYSTEMS = {
    "cifs", "smb3", "nfs", "nfs4", "sshfs", "fuse.sshfs", "davfs", "davfs2",
    "fuse.davfs2", "9p", "fuse.rclone", "ceph", "glusterfs",
}


def _unescape_mount_path(value: str) -> str:
    return re.sub(
        r"\\([0-7]{3})",
        lambda match: chr(int(match.group(1), 8)),
        value,
    )


def mount_fstype(path: Path, mount_text: Optional[str] = None) -> str:
    """The filesystem type of the mount holding *path* (longest matching mount point)."""
    try:
        real = str(Path(path).resolve())
    except OSError:
        real = str(path)
    if mount_text is None:
        try:
            with open("/proc/self/mounts", "r", encoding="utf-8", errors="replace") as handle:
                mount_text = handle.read()
        except OSError:
            return ""
    best = ""
    best_type = ""
    for line in mount_text.splitlines():
        parts = line.split()
        if len(parts) < 3:
            continue
        mount_point = _unescape_mount_path(parts[1])
        if not mount_point:
            continue
        prefix = mount_point.rstrip("/") or "/"
        if real == prefix or (prefix == "/" and real.startswith("/")) or real.startswith(prefix + "/"):
            if len(prefix) >= len(best):
                best = prefix
                best_type = parts[2]
    return best_type


def is_network_mount(path: Optional[Path], mount_text: Optional[str] = None) -> bool:
    """Network shares can hold huge libraries; scanning them synchronously is too slow."""
    if path is None:
        return False
    return mount_fstype(path, mount_text) in _NETWORK_FILESYSTEMS


def detect(env: Mapping[str, str], *, home: Optional[Path] = None) -> RetroDeckInfo:
    """Detect RetroDECK and parse its paths, ES-DE settings and system list."""
    env = dict(env)
    if home is not None:
        env["HOME"] = str(home)
    home_path = _home(env)
    flatpak = flatpak_command(env)
    files_root = deployment_files_root(env, home_path)
    config = _config_dir(env)
    marker = config / "retrodeck" / "retrodeck.json"
    info = RetroDeckInfo(
        installed=bool(files_root) or marker.is_file(),
        flatpak_available=bool(flatpak),
        flatpak_path=flatpak,
    )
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
    emulators: dict[str, dict[str, list[str]]] = {}
    cores: dict[str, list[str]] = {}

    def add_rules(path: Path) -> None:
        if not path.is_file():
            return
        try:
            rules_text = path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            info.warnings.append(f"ES-DE find rules could not be read: {exc}")
            return
        parsed_rules = parse_es_find_rules(rules_text)
        _merge_find_rules((emulators, cores), parsed_rules)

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
        add_rules(candidate.with_name("es_find_rules.xml"))
        break
    custom_dir = config / "ES-DE" / "custom_systems"
    custom = custom_dir / "es_systems.xml"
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
        add_rules(custom_dir / "es_find_rules.xml")
    elif bundled_found:
        found_any = True
    for system in systems.values():
        system.emulator_available = any(
            command_emulator_available(
                command, emulators, cores, env, home_path, files_root
            )
            for command in system.commands
        )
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
    elif is_network_mount(info.roms_dir):
        info.warnings.append(
            "RetroDECK's ROM folder is on a network share; local RetroDECK ROM scanning was skipped. Use RecompLauncher ROM folders or RomM for those games."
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
    if is_network_mount(info.roms_dir):
        # A network share can contain a huge library; walking it would block
        # the QAM refresh for minutes. RecompLauncher's own ROM list and RomM
        # remain available.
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
                raw_title = path.stem
                title = roms.display_title(raw_title)
                out.append(
                    {
                        "path": key,
                        "name": name,
                        "title": title,
                        "system": system.recomp_system,
                        "region": _region_from_name(raw_title),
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

    def shell_quote(value: object) -> str:
        text = str(value)
        if text and re.fullmatch(r"[A-Za-z0-9_@%+=:,./-]+", text):
            return text
        return "'" + text.replace("'", "'\"'\"'") + "'"

    script = (
        "#!/bin/sh\n"
        "# Generated by RecompDeck. Safe RetroDECK launcher; do not edit.\n"
        "exec " + " ".join(shell_quote(part) for part in argv) + "\n"
    )
    atomic_write_bytes(path, script.encode("utf-8"), mode=0o700)


def system_accepts_file(system: RetroDeckSystem, filename: str) -> bool:
    if not system.extensions:
        return True
    extension = Path(filename).suffix.lower().lstrip(".")
    return extension in set(system.extensions)


def install_retrodeck(
    env: Mapping[str, str],
    *,
    progress=None,
    log=None,
    cancel=None,
) -> dict[str, Any]:
    """Install RetroDECK from Flathub as a per-user Flatpak."""
    env_copy = dict(env)
    flatpak = flatpak_command(env_copy)
    if not flatpak:
        raise RecompDeckError(
            "The flatpak command was not found, so RetroDECK cannot be installed."
        )
    steps = [
        (
            "Flathub",
            "Ensuring the Flathub remote is configured...",
            [
                flatpak,
                "remote-add",
                "--user",
                "--if-not-exists",
                "flathub",
                "https://flathub.org/repo/flathub.flatpakrepo",
            ],
        ),
        (
            "RetroDECK",
            "Installing RetroDECK from Flathub...",
            [
                flatpak,
                "install",
                "--user",
                "-y",
                "--noninteractive",
                "flathub",
                RETRODECK_APP_ID,
            ],
        ),
    ]
    tail: list[str] = []
    for index, (_name, message, command) in enumerate(steps):
        if cancel is not None and cancel.is_set():
            raise Cancelled("RetroDECK installation cancelled.")
        if log:
            log(message)
        if progress:
            progress(0.01 if index == 0 else 0.03, message)
        try:
            proc = subprocess.Popen(
                command,
                env=env_copy,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                errors="replace",
                start_new_session=True,
                close_fds=True,
            )
        except OSError as exc:
            raise RecompDeckError(f"Could not run flatpak: {exc}") from exc
        cancelled = False
        try:
            assert proc.stdout is not None
            for raw_line in proc.stdout:
                if cancel is not None and cancel.is_set():
                    cancelled = True
                    try:
                        proc.terminate()
                    except OSError:
                        pass
                    break
                line = raw_line.strip()
                if not line:
                    continue
                tail.append(line)
                if len(tail) > 40:
                    tail = tail[-40:]
                if progress:
                    match = re.search(r"(\d{1,3})%", line)
                    if match:
                        percent = max(0, min(100, int(match.group(1))))
                        fraction = (percent / 100.0)
                        if index == 0:
                            progress(min(0.02, 0.02 * fraction), message)
                        else:
                            progress(0.03 + 0.95 * fraction, message)
                if log and any(
                    word in line.lower()
                    for word in ("installing", "downloading", "error", "failed", "installed")
                ):
                    log(line[:400])
            if cancelled:
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)
                raise Cancelled("RetroDECK installation cancelled.")
            code = proc.wait()
        finally:
            try:
                if proc.stdout is not None:
                    proc.stdout.close()
            except Exception:
                pass
            try:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=5)
            except Exception:
                pass
        if code != 0:
            detail = " | ".join(tail[-4:])
            raise RecompDeckError(
                f"Flatpak could not install RetroDECK (exit code {code})."
                + (f" {detail}" if detail else "")
            )
    info = detect(env_copy)
    if not info.installed:
        raise RecompDeckError(
            "Flatpak finished, but RetroDECK was not found afterwards. Check the Decky logs."
        )
    if progress:
        progress(1.0, "RetroDECK installed.")
    return {
        "installed": True,
        "app_id": RETRODECK_APP_ID,
        "flatpak": flatpak,
        "version": "",
    }


def open_retrodeck(env: Mapping[str, str]) -> dict[str, Any]:
    """Launch RetroDECK through Flatpak for its first-run setup."""
    env_copy = dict(env)
    flatpak = flatpak_command(env_copy)
    if not flatpak:
        raise RecompDeckError("The flatpak command was not found.")
    info = detect(env_copy)
    if not info.installed:
        raise RecompDeckError("RetroDECK is not installed yet.")
    command = [flatpak, "run", RETRODECK_APP_ID]
    try:
        process = subprocess.Popen(
            command,
            env=session_env(env_copy),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            close_fds=True,
        )
    except OSError as exc:
        raise RecompDeckError(f"Could not open RetroDECK: {exc}") from exc
    _check_started(process, "RetroDECK")
    return {"launched": True, "kind": "flatpak", "app_id": RETRODECK_APP_ID, "command": command}
