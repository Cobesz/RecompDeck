"""Group local/RomM ROMs into RetroDECK emulation choices and track shortcuts."""

from __future__ import annotations

import copy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Optional

from . import local_library, retrodeck, roms
from .candidates import _rom_public
from .errors import RecompDeckError
from .util import atomic_write_json, read_json


class EmulationShortcutStore:
    """Small owner-only registry of RetroDECK shortcuts RecompDeck created."""

    FORMAT = 1

    def __init__(self, settings_dir: Path):
        self.path = Path(settings_dir) / "emulation.json"
        self.shortcuts: dict[str, dict[str, Any]] = {}
        self.load()

    def load(self) -> None:
        try:
            raw = read_json(self.path)
        except (OSError, ValueError):
            self.shortcuts = {}
            return
        if not isinstance(raw, dict) or raw.get("format") != self.FORMAT:
            self.shortcuts = {}
            return
        items = raw.get("shortcuts")
        if not isinstance(items, dict):
            self.shortcuts = {}
            return
        clean: dict[str, dict[str, Any]] = {}
        for key, value in items.items():
            if not isinstance(key, str) or not isinstance(value, dict):
                continue
            if not all(isinstance(value.get(field), str) for field in ("id", "name", "system", "rom_path", "wrapper")):
                continue
            clean[key] = dict(value)
        self.shortcuts = clean

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_json(self.path, {"format": self.FORMAT, "shortcuts": self.shortcuts}, mode=0o600)

    def all(self) -> list[dict[str, Any]]:
        return [copy.deepcopy(value) for value in self.shortcuts.values()]

    def get(self, shortcut_id: str) -> Optional[dict[str, Any]]:
        value = self.shortcuts.get(shortcut_id)
        return copy.deepcopy(value) if isinstance(value, dict) else None

    def upsert(self, entry: dict[str, Any]) -> None:
        self.shortcuts[str(entry["id"])] = copy.deepcopy(entry)
        self.save()

    def remove(self, shortcut_id: str) -> Optional[dict[str, Any]]:
        old = self.shortcuts.pop(shortcut_id, None)
        if old is not None:
            self.save()
            return copy.deepcopy(old)
        return None


def _match_sort_key(match: dict[str, Any]) -> tuple:
    region = str(match.get("region") or "")
    local = match.get("source") != "romm"
    return (
        0 if region == "US" else 1 if region == "Europe" else 2,
        0 if local else 1,
        str(match.get("path") or "").casefold(),
    )


def _candidate_paths(candidates: Iterable[dict]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        info = {
            "id": str(candidate.get("id") or ""),
            "name": str(candidate.get("name") or candidate.get("id") or ""),
            "supported": bool(candidate.get("supported", True)),
        }
        paths: list[str] = []
        inputs = candidate.get("inputs")
        if isinstance(inputs, list):
            for entry in inputs:
                if not isinstance(entry, dict):
                    continue
                for match in entry.get("matches") or []:
                    if isinstance(match, dict) and isinstance(match.get("path"), str):
                        paths.append(match["path"])
                if isinstance(entry.get("selected_path"), str) and entry["selected_path"]:
                    paths.append(entry["selected_path"])
        for match in candidate.get("matches") or []:
            if isinstance(match, dict) and isinstance(match.get("path"), str):
                paths.append(match["path"])
        for path in paths:
            bucket = out.setdefault(path, [])
            if all(item["id"] != info["id"] for item in bucket):
                bucket.append(info)
    return out


def _installed_paths(installed: dict) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    if not isinstance(installed, dict):
        return out
    for recomp_id, entry in installed.items():
        if not isinstance(entry, dict):
            continue
        info = {
            "id": str(recomp_id),
            "name": str(entry.get("name") or entry.get("game") or recomp_id),
            "installed": True,
        }
        setup = entry.get("setup_inputs")
        if not isinstance(setup, dict):
            continue
        for value in setup.values():
            if isinstance(value, str) and value:
                bucket = out.setdefault(value, [])
                if all(item["id"] != info["id"] for item in bucket):
                    bucket.append(info)
    return out


def _system_allows_rom(system: retrodeck.RetroDeckSystem, rom: dict) -> bool:
    if system.folder is None:
        return False
    if not system.extensions:
        return True
    filename = str(rom.get("name") or Path(str(rom.get("path") or "")).name)
    return retrodeck.system_accepts_file(system, filename)


def build_games(
    combined_roms: list[dict],
    info: retrodeck.RetroDeckInfo,
    candidates: list[dict],
    installed: Optional[dict] = None,
) -> list[dict]:
    """Build stable, grouped RetroDECK emulation choices from known ROMs."""
    if not info.found or not info.systems:
        return []
    candidate_paths = _candidate_paths(candidates)
    installed_paths = _installed_paths(installed or {})
    groups: dict[tuple[str, tuple[str, ...]], list[dict]] = {}
    group_meta: dict[tuple[str, tuple[str, ...]], dict] = {}
    for rom in combined_roms:
        if not isinstance(rom, dict):
            continue
        canonical = str(rom.get("system") or "").strip().lower()
        es_name = rom.get("retrodeck_system")
        if not isinstance(es_name, str) or es_name not in info.systems:
            es_name = retrodeck.es_system_for_recomp(info, canonical)
        if not es_name or es_name not in info.systems:
            continue
        system = info.systems[es_name]
        if not _system_allows_rom(system, rom):
            continue
        title = roms.display_title(
            str(rom.get("title") or rom.get("name") or Path(str(rom.get("path") or "")).stem)
        )
        if not title:
            continue
        words = tuple(roms.words(title))
        key = (es_name, words or (title.casefold(),))
        groups.setdefault(key, []).append(rom)
        group_meta[key] = {"system": system, "title": title}

    out: list[dict] = []
    for key, rom_group in groups.items():
        meta = group_meta[key]
        system: retrodeck.RetroDeckSystem = meta["system"]
        public_matches: list[dict] = []
        seen_paths: set[str] = set()
        for rom in rom_group:
            public = _rom_public(rom)
            if public["path"] in seen_paths:
                continue
            seen_paths.add(public["path"])
            public_matches.append(public)
        if not public_matches:
            continue
        public_matches.sort(key=_match_sort_key)
        primary = public_matches[0]
        name = str(primary.get("title") or primary.get("name") or meta["title"]).strip() or meta["title"]
        recomp_entries: list[dict] = []
        installed_entries: list[dict] = []
        for match in public_matches:
            for entry in candidate_paths.get(match["path"], []):
                if all(existing["id"] != entry["id"] for existing in recomp_entries):
                    recomp_entries.append(entry)
            for entry in installed_paths.get(match["path"], []):
                if all(existing["id"] != entry["id"] for existing in installed_entries):
                    installed_entries.append(entry)
        recomp_entries.sort(key=lambda item: item["name"].casefold())
        installed_entries.sort(key=lambda item: item["name"].casefold())
        shortcut_id = retrodeck.shortcut_id(system.name, name)
        romm_ids: list[int] = []
        for match in public_matches:
            value = match.get("romm_id")
            if isinstance(value, int) and value > 0 and value not in romm_ids:
                romm_ids.append(value)
        out.append(
            {
                "id": shortcut_id,
                "name": name,
                "system": system.recomp_system,
                "retrodeck_system": system.name,
                "selected_path": primary["path"],
                "matches": public_matches,
                "romm_id": primary.get("romm_id") or (romm_ids[0] if romm_ids else None),
                "romm_ids": romm_ids,
                "has_recomp": bool(recomp_entries or installed_entries),
                "recomp_candidates": recomp_entries,
                "installed_recomps": installed_entries,
                "in_steam": False,
                "in_steam_via": None,
            }
        )
    out.sort(key=lambda item: (item["name"].casefold(), item["system"], item["id"]))
    return out


def ensure_extension_ok(system: retrodeck.RetroDeckSystem, filename: str) -> None:
    if not retrodeck.system_accepts_file(system, filename):
        allowed = ", ".join("." + ext for ext in system.extensions)
        raise RecompDeckError(
            f"'{filename}' is not a file type RetroDECK's '{system.name}' system accepts ({allowed})."
        )


def _candidate_romm_ids(candidate: dict) -> set[int]:
    ids: set[int] = set()
    entries: list[dict] = []
    inputs = candidate.get("inputs")
    if isinstance(inputs, list):
        for entry in inputs:
            if isinstance(entry, dict):
                for match in entry.get("matches") or []:
                    if isinstance(match, dict):
                        entries.append(match)
                if isinstance(entry.get("selected_path"), str):
                    entries.append({"path": entry["selected_path"]})
    for match in candidate.get("matches") or []:
        if isinstance(match, dict):
            entries.append(match)
    for match in entries:
        value = match.get("romm_id")
        try:
            number = int(value) if value is not None else 0
        except (TypeError, ValueError):
            number = 0
        if number > 0:
            ids.add(number)
        path = match.get("path")
        if isinstance(path, str) and path.startswith("romm://"):
            id_text = path[len("romm://") :].partition("/")[0]
            if id_text.isdigit():
                ids.add(int(id_text))
    return ids


def _installed_matches_game(
    installed: dict,
    *,
    canonical: str,
    title: str,
    matches: list[dict],
) -> bool:
    if not isinstance(installed, dict):
        return False
    paths = {str(match.get("path") or "") for match in matches if match.get("path")}
    names = {
        str(match.get("name") or Path(str(match.get("path") or "")).name).casefold()
        for match in matches
    }
    probe = {"title": title, "path": str((matches[0].get("path") if matches else "") or ""), "system": canonical}
    for entry in installed.values():
        if not isinstance(entry, dict):
            continue
        setup = entry.get("setup_inputs")
        if isinstance(setup, dict):
            for value in setup.values():
                if not isinstance(value, str) or not value:
                    continue
                if value in paths:
                    return True
                if Path(value).name.casefold() in names:
                    return True
        game_title = str(entry.get("game") or entry.get("name") or "").strip()
        if not game_title:
            continue
        origin = str(entry.get("origin") or "").strip().lower()
        if not roms.matches(game_title, probe):
            continue
        if not origin or roms.fits(probe, origin):
            return True
    return False


def _entry_is_romm(item: dict) -> bool:
    return item.get("source") == "romm" or str(item.get("path") or "").startswith("romm://")


def _install_match_sort_key(match: dict[str, Any]) -> tuple:
    region = str(match.get("region") or "")
    local = match.get("source") != "romm"
    return (
        0 if local else 1,
        0 if region == "US" else 1 if region == "Europe" else 2,
        str(match.get("path") or "").casefold(),
    )


def _release_timestamp(value: Any) -> float:
    text = str(value or "").strip()
    if not text:
        return 0.0
    normalised = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        moment = datetime.fromisoformat(normalised)
    except ValueError:
        try:
            moment = datetime.strptime(text[:10], "%Y-%m-%d")
        except ValueError:
            return 0.0
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.timestamp()


def _recommended_recomp_key(item: dict[str, Any]) -> tuple:
    supported = bool(item.get("supported", True))
    easy = supported and bool(item.get("easy_install"))
    score = item.get("play_score")
    has_score = isinstance(score, (int, float)) and not isinstance(score, bool)
    raw_downloads = item.get("downloads")
    try:
        downloads = max(0, int(raw_downloads)) if not isinstance(raw_downloads, bool) else 0
    except (TypeError, ValueError):
        downloads = 0
    released = _release_timestamp(item.get("released_at"))
    return (
        0 if easy else 1,
        0 if supported else 1,
        (0, -float(score)) if has_score else (1, 0.0),
        -downloads,
        -released,
        str(item.get("name") or "").casefold(),
    )


def _candidate_paths_all(candidate: dict[str, Any]) -> set[str]:
    paths: set[str] = set()
    inputs = candidate.get("inputs")
    if isinstance(inputs, list):
        for entry in inputs:
            if not isinstance(entry, dict):
                continue
            selected = entry.get("selected_path")
            if isinstance(selected, str) and selected:
                paths.add(selected)
            for match in entry.get("matches") or []:
                if isinstance(match, dict) and isinstance(match.get("path"), str):
                    paths.add(match["path"])
    for match in candidate.get("matches") or []:
        if isinstance(match, dict) and isinstance(match.get("path"), str):
            paths.add(match["path"])
    return paths


def build_install_games(
    romm_roms: list[dict],
    combined_roms: list[dict],
    info: retrodeck.RetroDeckInfo,
    candidates: list[dict],
    installed: Optional[dict] = None,
) -> list[dict]:
    """Group local and RomM ROMs into install choices with both play routes."""
    groups: dict[tuple[str, tuple[str, ...]], dict[str, Any]] = {}
    for rom in combined_roms:
        if not isinstance(rom, dict):
            continue
        path = str(rom.get("path") or "")
        if not path:
            continue
        system = str(rom.get("system") or "").strip().lower()
        if not system:
            system = roms._detect_system(Path(path))
        if not system:
            continue
        title = roms.display_title(
            str(rom.get("title") or rom.get("name") or Path(path).stem)
        )
        if not title:
            continue
        words = tuple(roms.words(title)) or (title.casefold(),)
        key = (system, words)
        bucket = groups.setdefault(
            key,
            {
                "system": system,
                "title": title,
                "entries": [],
                "romm_ids": set(),
                "seen_paths": set(),
            },
        )
        if path in bucket["seen_paths"]:
            continue
        bucket["seen_paths"].add(path)
        bucket["entries"].append(rom)
        try:
            rom_id = int(rom.get("romm_id") or 0)
        except (TypeError, ValueError):
            rom_id = 0
        if rom_id > 0:
            bucket["romm_ids"].add(rom_id)
        if path.startswith("romm://"):
            id_text = path[len("romm://") :].partition("/")[0]
            if id_text.isdigit():
                bucket["romm_ids"].add(int(id_text))

    candidate_info = []
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        candidate_id = str(candidate.get("id") or "")
        if not candidate_id:
            continue
        candidate_info.append(
            (
                candidate,
                _candidate_romm_ids(candidate),
                _candidate_paths_all(candidate),
            )
        )

    out: list[dict] = []
    for bucket in groups.values():
        canonical = bucket["system"]
        entries = bucket["entries"]
        romm_ids = sorted(bucket["romm_ids"])
        public_matches: list[dict] = []
        seen_public: set[str] = set()
        for rom in entries:
            public = _rom_public(rom)
            if public["path"] in seen_public:
                continue
            seen_public.add(public["path"])
            public_matches.append(public)
        if not public_matches:
            continue
        public_matches.sort(key=_install_match_sort_key)
        local_public = [m for m in public_matches if m.get("source") != "romm"]
        romm_public = [m for m in public_matches if m.get("source") == "romm"]
        primary = public_matches[0]
        title = roms.display_title(
            str(primary.get("title") or bucket["title"] or primary.get("name"))
        )
        romm_meta = next(
            (rom for rom in entries if _entry_is_romm(rom) and (rom.get("platform_name") or rom.get("platform_slug"))),
            None,
        )
        platform_name = str((romm_meta or {}).get("platform_name") or "").strip()
        platform_slug = str((romm_meta or {}).get("platform_slug") or "").strip()
        platform_fs_slug = str((romm_meta or {}).get("platform_fs_slug") or "").strip()
        es_name = retrodeck.es_system_for_recomp(info, canonical)
        system = info.systems.get(es_name) if es_name else None
        if not platform_name:
            platform_name = (
                (system.fullname if system else "")
                or local_library.SYSTEM_DISPLAY_NAMES.get(canonical, canonical)
                or canonical
            )
        emulator_available = False
        emulator_reason = "no_system"
        emulator_label = "Emulator not installed"
        if system is not None:
            if not system.emulator_available:
                emulator_reason = "not_installed"
                emulator_label = "Emulator not installed"
            else:
                filenames: list[str] = []
                for match in public_matches:
                    value = match.get("name") or Path(str(match.get("path") or "")).name
                    if value and value not in filenames:
                        filenames.append(str(value))
                accepted = not system.extensions or any(
                    retrodeck.system_accepts_file(system, filename)
                    for filename in filenames
                )
                if accepted:
                    emulator_available = True
                    emulator_reason = "available"
                    emulator_label = "RetroDECK ready"
                else:
                    emulator_reason = "unsupported_type"
                    emulator_label = "File type not supported"

        match_paths = {str(match.get("path") or "") for match in public_matches}
        matching_recomps: list[dict] = []
        for candidate, candidate_romm_ids, candidate_paths in candidate_info:
            if candidate_romm_ids & set(romm_ids) or candidate_paths & match_paths:
                matching_recomps.append(copy.deepcopy(candidate))
        matching_recomps.sort(key=_recommended_recomp_key)
        easy_count = sum(
            1 for item in matching_recomps if item.get("supported", True) and item.get("easy_install")
        )
        hidden_non_easy = len(matching_recomps) - easy_count
        installed_recomp = _installed_matches_game(
            installed or {},
            canonical=canonical,
            title=title,
            matches=public_matches,
        )
        if installed_recomp and any(
            isinstance(item, dict) and item.get("add_game") and item.get("supported", True)
            for item in matching_recomps
        ):
            installed_recomp = False
        shortcut_id = retrodeck.shortcut_id(es_name or canonical, title)
        sources = []
        if local_public:
            sources.append("local")
        if romm_public:
            sources.append("romm")
        first_romm_id = None
        if romm_public:
            try:
                first_romm_id = int(romm_public[0].get("romm_id") or 0) or None
            except (TypeError, ValueError):
                first_romm_id = None
        if first_romm_id is None and romm_ids:
            first_romm_id = romm_ids[0]
        out.append(
            {
                "id": shortcut_id,
                "name": title,
                "system": canonical,
                "retrodeck_system": es_name,
                "platform_name": platform_name,
                "platform_slug": platform_slug,
                "platform_fs_slug": platform_fs_slug,
                "romm_id": first_romm_id,
                "romm_ids": romm_ids,
                "selected_path": primary["path"],
                "matches": public_matches,
                "recomps_all": matching_recomps,
                "has_easy_recomp": easy_count > 0,
                "hidden_non_easy_recomps": hidden_non_easy,
                "installed_recomp": installed_recomp,
                "emulator_available": emulator_available,
                "emulator_reason": emulator_reason,
                "emulator_label": emulator_label,
                "has_local": bool(local_public),
                "has_romm": bool(romm_public),
                "sources": sources,
            }
        )
    out.sort(key=lambda item: (item["name"].casefold(), item["system"], item["id"]))
    return out
