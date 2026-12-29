"""Suggest new recomps for ROMs already found by RecompLauncher."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

from . import roms
from .errors import UnsupportedProfile
from .manifest import InputSpec, manifest_from_catalog, parse_profile, prepare_options_public
from .releases import repo_ok


def _sort_key(rom: dict) -> tuple:
    path = Path(str(rom.get("path") or ""))
    part = roms.part_of_file(path)
    return (
        part["kind"] == "game",
        part["disc"] == 1 or part["disc"] is None,
        str(rom.get("region") or "") == "US",
    )


def _rom_public(rom: dict) -> dict:
    raw_path = str(rom.get("path") or "")
    is_remote = raw_path.startswith("romm://")
    path = raw_path if is_remote else str(Path(raw_path))
    fallback_name = Path(raw_path).name
    out = {
        "path": path,
        "name": str(rom.get("name") or fallback_name),
        "title": str(rom.get("title") or Path(raw_path).stem),
        "system": str(rom.get("system") or ""),
        "region": str(rom.get("region") or ""),
        "size": int(rom.get("size") or 0),
        "source": "romm" if rom.get("source") == "romm" else "local",
    }
    if rom.get("romm_id"):
        try:
            out["romm_id"] = int(rom.get("romm_id") or 0)
        except (TypeError, ValueError):
            pass
    if rom.get("source") == "romm":
        out["romm_id"] = int(rom.get("romm_id") or 0)
        out["downloadable"] = not bool(rom.get("romm_multi_file"))
    return out


def _aux_public(item: dict) -> dict:
    path = Path(str(item.get("path") or ""))
    return {
        "path": str(path),
        "name": path.name,
        "title": path.name,
        "system": "",
        "region": "",
        "size": int(item.get("size") or 0),
    }


def _hint_score(spec: InputSpec, name: str) -> int:
    low = name.lower()
    score = 0
    text = f"{spec.id} {spec.label}".lower()
    for token in re.findall(r"[a-z0-9]+", text):
        if len(token) >= 3 and token in low:
            score += 5
    if "prod" in text and "prod" in low:
        score += 20
    if "title" in text and "title" in low:
        score += 20
    if "keys.txt" in text and low == "keys.txt":
        score += 20
    return score


def _matches_for_input(
    spec: InputSpec,
    found: list[dict],
    aux_files: list[dict],
    used: set[str],
    *,
    main: bool = False,
) -> list[dict]:
    role = spec.role
    if role == "key":
        items = []
        for aux in aux_files:
            p = Path(str(aux.get("path") or ""))
            if str(p) in used:
                continue
            if spec.fits(p):
                items.append(aux)
        items.sort(key=lambda a: (-_hint_score(spec, str(a.get("name") or "")), str(a.get("name") or "").lower()))
        return [_aux_public(a) for a in items]
    if role in ("update", "dlc"):
        out = []
        for rom in found:
            path = Path(str(rom.get("path") or ""))
            if str(path) in used:
                continue
            if roms.part_of_file(path)["kind"] != role:
                continue
            if spec.fits(path):
                out.append(rom)
        out.sort(key=lambda r: str(r.get("path") or ""))
        return [_rom_public(r) for r in out]
    if role == "other":
        out = []
        for rom in found:
            path = Path(str(rom.get("path") or ""))
            if str(path) in used:
                continue
            if spec.fits(path):
                out.append(rom)
        for aux in aux_files:
            path = Path(str(aux.get("path") or ""))
            if str(path) in used:
                continue
            if spec.fits(path):
                out.append(aux)
        return [_rom_public(r) if "system" in r else _aux_public(r) for r in out]
    if role in ("game", "disc"):
        copies = []
        for rom in found:
            path = Path(str(rom.get("path") or ""))
            if str(path) in used:
                continue
            if roms.part_of_file(path)["kind"] != "game":
                continue
            if not spec.fits(path):
                continue
            copies.append(rom)
        if not copies:
            return []
        if role == "disc":
            target_disc = None
            if spec.id.startswith("disc") and spec.id[4:].isdigit():
                target_disc = int(spec.id[4:])
            if target_disc is not None:
                numbered = [r for r in copies if roms.part_of_file(Path(str(r["path"])))["disc"] is not None]
                exact = [r for r in copies if roms.part_of_file(Path(str(r["path"])))["disc"] == target_disc]
                if exact:
                    copies = exact
                elif not numbered:
                    ordered = sorted(copies, key=lambda r: str(r.get("path") or "").lower())
                    if 1 <= target_disc <= len(ordered):
                        picked = ordered[target_disc - 1]
                        copies = [picked] + [r for r in ordered if r is not picked]
                elif main and target_disc == 1:
                    pass
        copies.sort(key=_sort_key, reverse=True)
        if not main and role == "game":
            # Optional alternates/languages are not auto-selected; they remain available for manual choice.
            copies.sort(key=lambda r: str(r.get("path") or "").lower())
        return [_rom_public(r) for r in copies]
    return []


def find_candidates(
    catalog: dict,
    roms_list: list[dict],
    installed_ids: set[str],
    *,
    aux_files: Optional[list[dict]] = None,
) -> list[dict]:
    aux_files = aux_files or []
    out: list[dict] = []
    for app in catalog.get("apps", []):
        if not isinstance(app, dict):
            continue
        app_id = app.get("id")
        if not isinstance(app_id, str) or not app_id or app_id in installed_ids:
            continue
        game = app.get("game")
        origin = app.get("origin")
        repo = app.get("repo")
        if not isinstance(game, str) or not game or not isinstance(origin, str) or not repo_ok(str(repo or "")):
            continue
        systems = app.get("systems")
        if isinstance(systems, list) and "linux" not in systems:
            continue
        assets = app.get("assets")
        if isinstance(assets, dict) and assets and not assets.get("linux"):
            continue
        found = roms.files_of(app, roms_list)
        if not found:
            continue
        manifest = manifest_from_catalog(app, str(app.get("tag") or ""))
        profile = None
        supported = True
        reason: Optional[str] = None
        manifest_known = manifest is not None
        easy_install = False
        if manifest is not None:
            try:
                profile = parse_profile(manifest)
                blocker = profile.install_blocker()
                if blocker:
                    supported = False
                    reason = blocker
            except UnsupportedProfile as exc:
                supported = False
                reason = str(exc)
                profile = None

        main_spec: Optional[InputSpec] = None
        if profile is not None:
            main_spec = profile.main_input()
            easy_install = bool(manifest_known and supported and profile.easy_setup())

        if profile is None or main_spec is None:
            copies = [r for r in found if roms.part_of_file(Path(str(r.get("path") or "")))["kind"] == "game"]
            if not copies:
                copies = list(found)
            copies.sort(key=_sort_key, reverse=True)
            if not copies:
                continue
            selected = copies[0]
            main_matches = [_rom_public(r) for r in copies[:8]]
            label = f"ROM for {game}"
            inputs_entry = [
                {
                    "id": "game",
                    "label": label,
                    "role": "game",
                    "required": True,
                    "optional": False,
                    "selected_path": str(selected.get("path") or ""),
                    "matches": main_matches,
                }
            ]
            out.append(
                {
                    "id": app_id,
                    "name": str(app.get("name") or app_id),
                    "game": game,
                    "origin": origin,
                    "repo": repo,
                    "author": str(app.get("author") or ""),
                    "tag": str(app.get("tag") or ""),
                    "version": str(app.get("version") or ""),
                    "blurb": str(app.get("blurb") or ""),
                    "needs": str(app.get("needs") or ""),
                    "systems": systems if isinstance(systems, list) else [],
                    "supported": supported,
                    "unsupported_reason": reason,
                    "manifest_known": manifest_known,
                    "easy_install": False,
                    "input_id": "game",
                    "input_label": label,
                    "input_hint": "Will be checked after download." if not manifest_known else (main_spec.formats_text() if main_spec else ""),
                    "selected_path": str(selected.get("path") or ""),
                    "matches": main_matches,
                    "inputs": inputs_entry,
                    "prepare_options": [],
                }
            )
            continue

        used: set[str] = set()
        main_matches = _matches_for_input(main_spec, found, aux_files, used, main=True)
        chosen: dict[str, dict] = {}
        chosen_matches: dict[str, list[dict]] = {}
        if not main_matches:
            if supported:
                supported = False
                reason = "The found ROM does not match the file format this recomp requires."
            # Keep a display match so the unsupported card can still explain the problem.
            fallback = sorted(found, key=_sort_key, reverse=True)
            main_matches = [_rom_public(r) for r in fallback[:8]]
        if main_matches:
            main_public = main_matches[0]
            chosen[main_spec.id] = main_public
            chosen_matches[main_spec.id] = main_matches
            used.add(main_public["path"])

        # Fill active additional inputs (discs, updates, DLC, keys, other files).
        if main_matches:
            pending = [i for i in profile.inputs if i.id != main_spec.id and i.picked]
            for _ in range(len(pending) + 2):
                active = profile.active_input_ids(
                    {k: Path(v["path"]) for k, v in chosen.items() if isinstance(v.get("path"), str) and v["path"]}
                )
                changed = False
                for spec in pending:
                    if spec.id in chosen or spec.id not in active:
                        continue
                    options = _matches_for_input(spec, found, aux_files, used)
                    if options:
                        pick = options[0]
                        if not pick.get("path"):
                            continue
                        chosen[spec.id] = pick
                        chosen_matches[spec.id] = options
                        used.add(pick["path"])
                        changed = True
                    elif not spec.optional:
                        if supported:
                            supported = False
                            reason = f"No suitable input found for '{spec.label}'."
                if not changed:
                    break
            active = profile.active_input_ids(
                {k: Path(v["path"]) for k, v in chosen.items() if isinstance(v.get("path"), str) and v["path"]}
            )
            for spec in profile.inputs:
                if not spec.picked or spec.id not in active:
                    continue
                if spec.id not in chosen and not spec.optional:
                    if supported:
                        supported = False
                        reason = f"No suitable input found for '{spec.label}'."

        inputs_entry = []
        if profile is not None:
            active = profile.active_input_ids(
                {k: Path(v["path"]) for k, v in chosen.items() if isinstance(v.get("path"), str) and v["path"]}
            )
            for spec in profile.inputs:
                if not spec.picked or spec.id not in active:
                    continue
                if spec.id in chosen:
                    pick = chosen[spec.id]
                    matches = chosen_matches.get(spec.id, [pick])
                    inputs_entry.append(
                        {
                            "id": spec.id,
                            "label": spec.label,
                            "role": spec.role,
                            "required": not spec.optional,
                            "optional": spec.optional,
                            "selected_path": str(pick.get("path") or ""),
                            "matches": matches,
                        }
                    )
                elif not spec.optional:
                    inputs_entry.append(
                        {
                            "id": spec.id,
                            "label": spec.label,
                            "role": spec.role,
                            "required": True,
                            "optional": False,
                            "selected_path": "",
                            "matches": [],
                        }
                    )
        main_public = chosen.get(main_spec.id) or (main_matches[0] if main_matches else None)
        if main_public is None:
            continue
        if not inputs_entry:
            inputs_entry = [
                {
                    "id": main_spec.id,
                    "label": main_spec.label,
                    "role": main_spec.role,
                    "required": True,
                    "optional": False,
                    "selected_path": main_public["path"],
                    "matches": main_matches,
                }
            ]
        easy_install = bool(easy_install and supported and profile.easy_setup())
        out.append(
            {
                "id": app_id,
                "name": str(app.get("name") or app_id),
                "game": game,
                "origin": origin,
                "repo": repo,
                "author": str(app.get("author") or ""),
                "tag": str(app.get("tag") or ""),
                "version": str(app.get("version") or ""),
                "blurb": str(app.get("blurb") or ""),
                "needs": str(app.get("needs") or ""),
                "systems": systems if isinstance(systems, list) else [],
                "supported": supported,
                "unsupported_reason": reason,
                "manifest_known": manifest_known,
                "easy_install": easy_install,
                "input_id": main_spec.id,
                "input_label": main_spec.label,
                "input_hint": main_spec.formats_text(),
                "selected_path": str(main_public.get("path") or ""),
                "matches": main_matches,
                "inputs": inputs_entry,
                "prepare_options": prepare_options_public(profile),
            }
        )
    out.sort(key=lambda c: c["name"].casefold())
    return out
