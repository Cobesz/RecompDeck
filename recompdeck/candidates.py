"""Suggest new recomps for ROMs already found by RecompLauncher."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

from . import dumpcheck, roms
from .errors import UnsupportedProfile
from .manifest import GameSpec, InputSpec, Profile, manifest_from_catalog, parse_profile, prepare_options_public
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
        "title": roms.display_title(str(rom.get("title") or Path(raw_path).stem)),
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


def _int_value(value: Any) -> int:
    if isinstance(value, bool):
        return 0
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return 0


def _candidate_stats(app: dict, play_scores: Optional[dict]) -> dict[str, Any]:
    app_id = str(app.get("id") or "")
    downloads = _int_value(app.get("downloads"))
    raw = play_scores.get(app_id) if isinstance(play_scores, dict) else None
    score: Optional[int] = None
    count = 0
    if isinstance(raw, dict):
        for key in ("score", "all"):
            value = raw.get(key)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                score = int(value)
                break
        current = raw.get("cur")
        if score is None and isinstance(current, dict):
            value = current.get("score")
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                score = int(value)
        count = _int_value(raw.get("score_n")) or _int_value(raw.get("n"))
        if score is None:
            count = 0
    released_at = app.get("released_at") or app.get("released") or ""
    if not isinstance(released_at, str):
        released_at = ""
    return {
        "downloads": downloads,
        "play_score": score,
        "play_score_count": count,
        "released_at": released_at.strip(),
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


_LABEL_NOISE = {
    "a", "an", "and", "backup", "bin", "cd", "copy", "disc", "disk", "dvd",
    "english", "europe", "file", "files", "for", "from", "game", "games",
    "gba", "gb", "gbc", "image", "images", "in", "iso", "japan", "jp", "n64",
    "nintendo", "of", "on", "or", "optional", "pal", "playstation", "region",
    "release", "required", "rom", "sfc", "snes", "switch", "the", "to", "usa",
    "version", "with", "xbox", "your", "zip", "7z",
}


def _input_label_words(spec: InputSpec) -> set[str]:
    text = f"{spec.id.replace('-', ' ').replace('_', ' ')} {spec.label}".lower()
    return {
        token
        for token in re.findall(r"[a-z0-9]+", text)
        if token and token not in _LABEL_NOISE
    }


def _input_title_score(spec: InputSpec, rom: dict) -> float:
    """How well a ROM title fits the label/id of one named input."""
    target = _input_label_words(spec)
    if not target:
        return 0.0
    best = 0.0
    for have in _rom_word_sets(rom):
        if have == target:
            return 2.0
        if have and have <= target:
            score = 1.0 + len(have) / len(target)
        elif target <= have:
            score = 1.0 + len(target) / len(have)
        else:
            shared = len(target & have)
            score = (shared / len(target | have)) if shared else 0.0
        if score > best:
            best = score
    return best


def _dump_result_for_item(spec: InputSpec, item: dict) -> Optional[dumpcheck.DumpResult]:
    if not spec.dumps or not isinstance(item, dict):
        return None
    raw_path = str(item.get("path") or "")
    if raw_path.startswith("romm://"):
        return dumpcheck.check_romm_entry(item, spec.dumps)
    path = Path(raw_path)
    if path.is_file():
        return dumpcheck.check_local(path, spec.dumps)
    return dumpcheck.DumpResult(
        status="unknown",
        dumps=dumpcheck.normalise_dumps(spec.dumps),
        error="The ROM file no longer exists.",
    )


def _filter_dump_items(
    spec: InputSpec, items: list[dict]
) -> tuple[list[dict], list[tuple[dict, dumpcheck.DumpResult]]]:
    if not spec.dumps:
        return list(items), []
    kept: list[dict] = []
    rejected: list[tuple[dict, dumpcheck.DumpResult]] = []
    for item in items:
        result = _dump_result_for_item(spec, item)
        if result is not None and result.status == "mismatch":
            rejected.append((item, result))
        else:
            kept.append(item)
    return kept, rejected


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
        out, _rejected = _filter_dump_items(spec, out)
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
        out, _rejected = _filter_dump_items(spec, out)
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
        copies, _rejected = _filter_dump_items(spec, copies)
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
        if main or not spec.optional:
            copies.sort(
                key=lambda r: (_input_title_score(spec, r), _sort_key(r)),
                reverse=True,
            )
        else:
            copies.sort(key=_sort_key, reverse=True)
        if not main and role == "game" and spec.optional:
            # Optional alternates/languages are not auto-selected; they remain available for manual choice.
            copies.sort(key=lambda r: str(r.get("path") or "").lower())
        return [_rom_public(r) for r in copies]
    return []


def _configured_game_ids(entry: Optional[dict]) -> set[str]:
    if not isinstance(entry, dict):
        return set()
    games = entry.get("games")
    if isinstance(games, dict):
        return {str(key) for key in games if isinstance(key, str) and key}
    return set()


def _rom_word_sets(rom: dict) -> list[set[str]]:
    return roms.identity_word_sets(rom)


# Metadata suffixes that do not turn a ROM into another game. Subtitle words
# or sequel numbers are deliberately not in this set: "Golden Sun" must not
# claim "Golden Sun: The Lost Age".
_PACK_ROM_METADATA = {
    "cd", "disc", "disk", "part", "side", "track", "vol", "volume",
    "rev", "revision", "ver", "version", "edition",
}


def _game_rom_score(game_name: str, rom: dict) -> float:
    target = set(roms.words(game_name))
    if not target:
        return 0.0
    best = 0.0
    for have in _rom_word_sets(rom):
        if have == target:
            return 2.0
        if target <= have and (have - target) <= _PACK_ROM_METADATA:
            score = 1.0 + len(target) / len(have)
            if score > best:
                best = score
    return best


def _game_title_matches(game_name: str, rom: dict) -> bool:
    """Exact title matching for pack games, so 'Golden Sun' does not own The Lost Age."""
    target = set(roms.words(game_name))
    if not target:
        return False
    return any(have == target for have in _rom_word_sets(rom))


def _origin_roms(app: dict, roms_list: list[dict]) -> list[dict]:
    origin = str(app.get("origin") or "")
    out: list[dict] = []
    for rom in roms_list:
        path = Path(str(rom.get("path") or ""))
        if not roms.fits(rom, origin):
            continue
        ok, _ = roms.fits_copy_ids(app, path)
        if ok:
            out.append(rom)
    return out


def configurable_pack_candidate(profile: Profile, configured_games: set[str]) -> bool:
    """Whether an installed pack still has a game that can be added."""
    groups = profile.game_groups()
    if len(groups) < 2:
        return False
    return any(group[0].id not in configured_games for group in groups)


def _pack_candidates(
    app: dict,
    roms_list: list[dict],
    aux_files: list[dict],
    profile: Profile,
    *,
    stats: dict,
    manifest_known: bool,
    initial_supported: bool,
    initial_reason: Optional[str],
    installed_entry: Optional[dict],
    configured_games: set[str],
) -> list[dict]:
    app_id = str(app.get("id") or "")
    origin = str(app.get("origin") or "")
    origin_roms = _origin_roms(app, roms_list)
    if not origin_roms:
        return []
    groups = profile.game_groups()
    if not groups:
        return []
    # Match each ROM to the pack game whose title fits best. Exact title
    # matches win; the older fuzzy matcher is only a fallback for ROM names
    # carrying extra edition words.
    assigned: dict[str, list[dict]] = {g[0].id: [] for g in groups}
    exact_assigned: set[str] = set()
    # Exact title matches claim a ROM first (e.g. The Lost Age's ROM cannot belong
    # to the first game merely because both begin with "Golden Sun").
    for rom in origin_roms:
        path_key = str(rom.get("path") or "")
        exact = [g[0].id for g in groups if _game_title_matches(g[0].name, rom)]
        if exact:
            exact_assigned.add(path_key)
            for game_id in exact:
                assigned[game_id].append(rom)
    for rom in origin_roms:
        if str(rom.get("path") or "") in exact_assigned:
            continue
        scores = [(_game_rom_score(g[0].name, rom), g[0].id) for g in groups]
        best = max((score for score, _gid in scores), default=0.0)
        if best >= 0.5:
            chosen_id = next(gid for score, gid in scores if abs(score - best) < 1e-9)
            assigned[chosen_id].append(rom)
    app_found = roms.files_of(app, roms_list)
    outputs: list[dict] = []
    for group in groups:
        candidates_for_group: list[tuple[GameSpec, list[dict]]] = []
        for entry_spec in group:
            matched = assigned.get(group[0].id, [])
            unique_ids = {i for i in entry_spec.inputs if profile.input(i) is not None}
            if matched:
                candidates_for_group.append((entry_spec, matched))
            elif not unique_ids and app_found:
                # A shared-input pack game without its own title match may only
                # use ROMs that match the release's own title, never every ROM
                # of the same console/origin.
                candidates_for_group.append((entry_spec, app_found))
        if not candidates_for_group:
            continue
        chosen_game, game_found = candidates_for_group[0]
        lead_game = group[0]
        full_game_id = lead_game.id
        if installed_entry is not None and full_game_id in configured_games:
            continue
        scoped = profile.scoped_for_game(chosen_game.id)
        if scoped is None:
            continue
        main_spec = scoped.main_input()
        supported = bool(initial_supported)
        reason = initial_reason
        manifest_known_local = manifest_known
        dump_mismatch = False
        if main_spec is None:
            continue
        unique_game_inputs = {i for i in chosen_game.inputs if profile.input(i) is not None}
        source_for_main = game_found
        available_found, rejected_found = _filter_dump_items(main_spec, source_for_main)
        used: set[str] = set()
        main_matches = _matches_for_input(main_spec, available_found, aux_files, used, main=True)
        chosen: dict[str, dict] = {}
        chosen_matches: dict[str, list[dict]] = {}
        if not main_matches:
            if game_found:
                fallback = sorted(game_found, key=_sort_key, reverse=True)
                main_matches = [_rom_public(r) for r in fallback[:8]]
            if not main_matches:
                continue
            if supported:
                supported = False
                if main_spec.dumps and rejected_found and not available_found:
                    rom, dump_result = rejected_found[0]
                    label_name = str(rom.get("name") or rom.get("path") or "ROM")
                    reason = dumpcheck.mismatch_message(label_name, dump_result)
                    dump_mismatch = True
                else:
                    reason = "The found ROM does not match the file format this recomp requires."
        if main_matches:
            main_public = main_matches[0]
            chosen[main_spec.id] = main_public
            chosen_matches[main_spec.id] = main_matches
            used.add(main_public["path"])
        if main_matches:
            pending = [
                i
                for i in scoped.inputs
                if i.id != main_spec.id and i.picked
            ]
            for _ in range(len(pending) + 2):
                active = scoped.active_input_ids(
                    {k: Path(v["path"]) for k, v in chosen.items() if isinstance(v.get("path"), str) and v["path"]}
                )
                changed = False
                for spec in pending:
                    if spec.id in chosen or spec.id not in active:
                        continue
                    src = game_found if spec.id in unique_game_inputs else origin_roms
                    options = _matches_for_input(spec, src, aux_files, used)
                    if options:
                        pick = options[0]
                        if not pick.get("path"):
                            continue
                        chosen[spec.id] = pick
                        chosen_matches[spec.id] = options
                        used.add(pick["path"])
                        changed = True
                    elif not spec.optional or spec.id in chosen_game.inputs:
                        if supported:
                            supported = False
                            reason = f"No suitable input found for '{spec.label}'."
                if not changed:
                    break
        inputs_entry: list[dict] = []
        active = scoped.active_input_ids(
            {k: Path(v["path"]) for k, v in chosen.items() if isinstance(v.get("path"), str) and v["path"]}
        )
        for spec in scoped.inputs:
            if not spec.picked or spec.id not in active:
                continue
            required = (not spec.optional) or (spec.id in chosen_game.inputs)
            if spec.id in chosen:
                pick = chosen[spec.id]
                matches = chosen_matches.get(spec.id, [pick])
                inputs_entry.append(
                    {
                        "id": spec.id,
                        "label": spec.label,
                        "role": spec.role,
                        "required": required,
                        "optional": not required,
                        "selected_path": str(pick.get("path") or ""),
                        "matches": matches,
                    }
                )
            elif required and supported:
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
        already_installed = installed_entry is not None
        easy_install = bool(manifest_known_local and supported and scoped.easy_setup())
        outputs.append(
            {
                "id": app_id,
                "uid": f"{app_id}--{full_game_id}",
                "name": str(app.get("name") or app_id),
                "game": chosen_game.name,
                "game_id": full_game_id,
                "game_name": chosen_game.name,
                "game_entry_id": chosen_game.id,
                "full_id": f"{app_id}--{full_game_id}",
                "is_multi_game": True,
                "game_count": len(groups),
                "release_game": str(app.get("game") or ""),
                "origin": origin,
                "repo": str(app.get("repo") or ""),
                "author": str(app.get("author") or ""),
                "tag": str(app.get("tag") or ""),
                "version": str(app.get("version") or ""),
                "blurb": str(app.get("blurb") or ""),
                "needs": str(app.get("needs") or ""),
                "systems": app.get("systems") if isinstance(app.get("systems"), list) else [],
                "supported": supported,
                "unsupported_reason": reason,
                "manifest_known": manifest_known_local,
                "dump_mismatch": dump_mismatch,
                "easy_install": easy_install,
                "already_installed": already_installed,
                "add_game": already_installed,
                "input_id": main_spec.id,
                "input_label": main_spec.label,
                "input_hint": main_spec.formats_text(),
                "selected_path": str(main_public.get("path") or ""),
                "matches": main_matches,
                "inputs": inputs_entry,
                "prepare_options": prepare_options_public(profile),
                **stats,
            }
        )
    return outputs


def find_candidates(
    catalog: dict,
    roms_list: list[dict],
    installed_ids: set[str],
    *,
    aux_files: Optional[list[dict]] = None,
    play_scores: Optional[dict] = None,
    installed_entries: Optional[dict] = None,
) -> list[dict]:
    aux_files = aux_files or []
    out: list[dict] = []
    for app in catalog.get("apps", []):
        if not isinstance(app, dict):
            continue
        app_id = app.get("id")
        if not isinstance(app_id, str) or not app_id:
            continue
        if app_id in installed_ids and not isinstance(installed_entries, dict):
            continue
        stats = _candidate_stats(app, play_scores)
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
        manifest = manifest_from_catalog(app, str(app.get("tag") or ""))
        profile = None
        supported = True
        reason: Optional[str] = None
        manifest_known = manifest is not None
        easy_install = False
        dump_mismatch = False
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

        installed_entry = (
            installed_entries.get(app_id)
            if isinstance(installed_entries, dict)
            else None
        )
        configured_games = _configured_game_ids(installed_entry)
        if profile is not None and profile.games and profile.is_pack():
            if installed_entry is not None and not configurable_pack_candidate(
                profile, configured_games
            ):
                continue
            out.extend(
                _pack_candidates(
                    app,
                    roms_list,
                    aux_files,
                    profile,
                    stats=stats,
                    manifest_known=manifest_known,
                    initial_supported=supported,
                    initial_reason=reason,
                    installed_entry=installed_entry,
                    configured_games=configured_games,
                )
            )
            continue
        if app_id in installed_ids:
            continue
        found = roms.files_of(app, roms_list)
        if not found:
            continue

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
                    "dump_mismatch": False,
                    "easy_install": False,
                    "input_id": "game",
                    "input_label": label,
                    "input_hint": "Will be checked after download." if not manifest_known else (main_spec.formats_text() if main_spec else ""),
                    "selected_path": str(selected.get("path") or ""),
                    "matches": main_matches,
                    "inputs": inputs_entry,
                    "prepare_options": [],
                    **stats,
                }
            )
            continue

        used: set[str] = set()
        available_found, rejected_found = _filter_dump_items(main_spec, found)
        main_matches = _matches_for_input(main_spec, available_found, aux_files, used, main=True)
        chosen: dict[str, dict] = {}
        chosen_matches: dict[str, list[dict]] = {}
        if not main_matches:
            if supported:
                supported = False
                if main_spec.dumps and rejected_found and not available_found:
                    rom, dump_result = rejected_found[0]
                    label_name = str(rom.get("name") or rom.get("path") or "ROM")
                    reason = dumpcheck.mismatch_message(label_name, dump_result)
                    dump_mismatch = True
                else:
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
                "dump_mismatch": dump_mismatch,
                "easy_install": easy_install,
                "input_id": main_spec.id,
                "input_label": main_spec.label,
                "input_hint": main_spec.formats_text(),
                "selected_path": str(main_public.get("path") or ""),
                "matches": main_matches,
                "inputs": inputs_entry,
                "prepare_options": prepare_options_public(profile),
                **stats,
            }
        )
    out.sort(key=lambda c: c["name"].casefold())
    return out
