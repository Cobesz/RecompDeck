"""Read the open `recomplauncher.json` setup manifest (format 1) and expand its arguments."""

from __future__ import annotations

import copy
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from .errors import UnsupportedProfile
from .util import inside, same_tag

VALID_ROLES = {"game", "disc", "dlc", "update", "key", "runtime", "other"}
ENV_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
PLACEHOLDER_INPUT = re.compile(r"\{input:([^}]+)\}")
GAME_ID = re.compile(r"^[a-z0-9]{1,16}$")


@dataclass
class InputFormat:
    kind: str = "file"
    extensions: list[str] = field(default_factory=list)
    requires: list[str] = field(default_factory=list)

    def matches(self, path: Path) -> bool:
        raw = str(path)
        # Path("romm://10/file.sfc") collapses the double slash to "romm:/10/...".
        if raw.startswith("romm://") or raw.startswith("romm:/"):
            # A RomM ROM is not on disk yet; match it by its virtual file name.
            # The real file is validated again after download.
            if self.kind != "file":
                return False
            if not self.extensions:
                return True
            ext = path.suffix.lower().lstrip(".")
            return any(ext == e.lower().lstrip(".") for e in self.extensions)
        if path.is_dir():
            return self.kind == "folder"
        if not path.is_file() or self.kind != "file":
            return False
        if not self.extensions:
            return True
        ext = path.suffix.lower().lstrip(".")
        return any(ext == e.lower().lstrip(".") for e in self.extensions)


@dataclass
class InputSpec:
    id: str
    label: str
    role: str = "game"
    optional: bool = False
    shared: str = ""
    shared_key: str = ""
    formats: list[InputFormat] = field(default_factory=list)
    check: dict = field(default_factory=dict)
    dumps: list[dict] = field(default_factory=list)
    contains: list[str] = field(default_factory=list)
    into: str = ""
    name: str = ""
    extract: str = ""
    sha256: str = ""
    destination: str = ""

    @property
    def picked(self) -> bool:
        return not self.shared and self.role != "runtime"

    def fits(self, path: Path) -> bool:
        return any(f.matches(path) for f in self.formats)

    def formats_text(self) -> str:
        pieces = []
        for f in self.formats:
            if f.kind == "folder":
                pieces.append("folder")
            else:
                pieces.extend("." + e.lstrip(".") for e in f.extensions)
        return ", ".join(pieces) if pieces else "file or folder"


@dataclass
class PrepareOption:
    id: str
    label: str
    note: str = ""
    args: list[str] = field(default_factory=list)
    os_list: list[str] = field(default_factory=list)
    gpu: str = ""
    license: Optional[dict] = None
    start_on: Optional[bool] = None
    required: bool = False

    def applies(self, os_name: str, gpu_brands: set[str]) -> bool:
        if self.os_list and os_name not in self.os_list:
            return False
        if not self.gpu:
            return True
        return self.gpu.lower() in gpu_brands

    def on(self, picked: dict[str, bool]) -> bool:
        if self.id in picked:
            return bool(picked[self.id])
        return self.license is None and (self.start_on if self.start_on is not None else True)


@dataclass
class PrepareSpec:
    program: list[str] = field(default_factory=list)
    args: list[str] = field(default_factory=list)
    label: str = ""
    options: list[PrepareOption] = field(default_factory=list)
    done: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    keeps_copy: bool = False


@dataclass
class StartSpec:
    program: list[str] = field(default_factory=list)
    args: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)


@dataclass
class GameSpec:
    id: str
    name: str
    args: list[str] = field(default_factory=list)
    inputs: list[str] = field(default_factory=list)
    saves: list[str] = field(default_factory=list)
    console: str = ""
    edition_of: str = ""
    title_id: str = ""

    @property
    def lead_id(self) -> str:
        return self.edition_of or self.id


@dataclass
class Profile:
    raw: dict
    inputs: list[InputSpec]
    prepare: Optional[PrepareSpec]
    start: Optional[StartSpec]
    format: int = 1
    games: list[GameSpec] = field(default_factory=list)

    def main_input(self) -> Optional[InputSpec]:
        for item in self.inputs:
            if item.role == "game":
                return item
        for item in self.inputs:
            if item.role == "disc":
                return item
        return None

    def game(self, game_id: str) -> Optional[GameSpec]:
        for item in self.games:
            if item.id == game_id:
                return item
        return None

    def game_groups(self) -> list[list[GameSpec]]:
        """Games grouped by lead entry; editions of one game stay together."""
        groups: dict[str, list[GameSpec]] = {}
        order: list[str] = []
        for item in self.games:
            lead = item.lead_id
            if lead not in groups:
                groups[lead] = []
                order.append(lead)
            groups[lead].append(item)
        out: list[list[GameSpec]] = []
        for lead in order:
            group = groups[lead]
            group.sort(key=lambda g: 0 if g.id == lead else 1)
            out.append(group)
        return out

    def is_pack(self) -> bool:
        return len(self.game_groups()) > 1

    def game_input_ids(self, game: GameSpec) -> list[str]:
        listed = {input_id for item in self.games for input_id in item.inputs}
        kept = set(game.inputs) | {item.id for item in self.inputs if item.id not in listed}
        # Inputs required conditionally by a kept input's format are part of the set too.
        changed = True
        while changed:
            changed = False
            for item in self.inputs:
                if item.id not in kept:
                    continue
                for fmt in item.formats:
                    for dep in fmt.requires:
                        if dep not in kept:
                            kept.add(dep)
                            changed = True
        return [item.id for item in self.inputs if item.id in kept]

    def inputs_for_game(self, game: GameSpec) -> list[InputSpec]:
        kept = set(self.game_input_ids(game))
        return [item for item in self.inputs if item.id in kept]

    def scoped_for_game(self, game_id: str) -> Optional["Profile"]:
        game = self.game(game_id)
        if game is None:
            return None
        kept = set(self.game_input_ids(game))
        listed = set(game.inputs)
        clone = copy.copy(self)
        scoped_inputs: list[InputSpec] = []
        for item in self.inputs:
            if item.id not in kept:
                continue
            copied = copy.copy(item)
            if copied.id in listed:
                copied.optional = False
            scoped_inputs.append(copied)
        clone.inputs = scoped_inputs
        return clone

    def main_input_for_game(self, game_id: str) -> Optional[InputSpec]:
        game = self.game(game_id)
        if game is None:
            return self.main_input()
        scoped = self.scoped_for_game(game_id)
        return scoped.main_input() if scoped is not None else None

    def game_start_args(self, game: GameSpec) -> list[str]:
        args = list(self.start.args) if self.start is not None else []
        args.extend(game.args)
        return args

    def input(self, input_id: str) -> Optional[InputSpec]:
        return next((i for i in self.inputs if i.id == input_id), None)

    def picked_inputs(self) -> list[InputSpec]:
        return [i for i in self.inputs if i.picked and i.shared == ""]

    def required_inputs(self) -> list[InputSpec]:
        return [i for i in self.picked_inputs() if not i.optional]

    def active_input_ids(self, setup_inputs: dict[str, Any]) -> set[str]:
        paths: dict[str, Path] = {}
        for key, value in (setup_inputs or {}).items():
            if isinstance(value, (str, Path)) and str(value).strip():
                paths[str(key)] = Path(value)
        referenced = {
            dep for item in self.inputs for fmt in item.formats for dep in fmt.requires
        }
        counted = {item.id for item in self.inputs if item.id not in referenced}
        while True:
            asked: set[str] = set()
            for item in self.inputs:
                if item.id not in counted:
                    continue
                picked = paths.get(item.id)
                if picked is None:
                    continue
                for fmt in item.formats:
                    if fmt.matches(picked):
                        asked.update(fmt.requires)
            extra = asked - counted
            if not extra:
                break
            counted |= extra
        return counted

    def active_required(self, setup_inputs: dict[str, Any]) -> list[InputSpec]:
        active = self.active_input_ids(setup_inputs)
        return [i for i in self.inputs if i.id in active and i.picked and not i.optional]

    def needs_setup(self) -> bool:
        return (
            self.prepare is not None
            or any(i.picked and (i.extract or i.destination or i.into) for i in self.inputs)
        )

    def easy_setup(self) -> bool:
        """Mirror RecompLauncher's Easy Setup rule: a start program and a required copy."""
        if self.start is None:
            return False
        return any(
            not item.optional
            and not item.shared
            and item.role in ("game", "disc")
            for item in self.inputs
        )

    def missing_required_options(
        self,
        picked: Optional[dict[str, bool]] = None,
        *,
        os_name: str = "linux",
        brands: Optional[set[str]] = None,
    ) -> list[PrepareOption]:
        """Required prepare.options on this system that are switched off."""
        if self.prepare is None:
            return []
        brands = gpu_brands() if brands is None else brands
        picked = picked if isinstance(picked, dict) else {}
        return [
            option
            for option in self.prepare.options
            if option.applies(os_name, brands) and option.required and not option.on(picked)
        ]

    def install_blocker(self) -> Optional[str]:
        """Return why an install/profile is not supported by this version, or None."""
        main = self.main_input()
        for item in self.inputs:
            if item.shared and item.role != "runtime":
                return f"Input '{item.id}' uses a shared key; this is not supported yet."
            if item.role == "runtime" and not item.shared:
                return f"Input '{item.id}' has an unknown runtime role."
            if item.role == "runtime":
                if not item.optional:
                    return f"Input '{item.id}' requires a runtime download (for example DLSS); this is not supported yet."
                continue
            if not item.id or not item.label:
                return "The profile has an input without an id or label."
            if not item.formats:
                return f"Input '{item.id}' has no supported file formats."
            for f in item.formats:
                if f.kind not in ("file", "folder"):
                    return f"Input '{item.id}' uses an unknown format type."
            if item.extract and item.extract.strip().lower() not in ("xdvdfs", "iso9660"):
                return f"Input '{item.id}' uses an unknown extraction type: {item.extract}."
            if item.destination.strip():
                dest = item.destination.strip().replace("\\", "/")
                if dest.startswith("/") or ".." in Path(dest).parts or not dest.strip("/"):
                    return f"Input '{item.id}' has an unsafe destination path."
            if item.into.strip():
                into = item.into.strip().replace("\\", "/").strip("/")
                if into.startswith("/") or ":" in into or ".." in Path(into).parts:
                    return f"Input '{item.id}' has an unsafe into folder."
            if item.name.strip():
                name = item.name.strip()
                if "/" in name or "\\" in name or name in (".", ".."):
                    return f"Input '{item.id}' has an unsafe file name."
        if self.inputs and main is None:
            return "The profile has no main input (game or disc)."
        if self.prepare is not None and not self.prepare.program:
            return "The setup step does not name a program."
        return None


def _parse_formats(value: Any) -> list[InputFormat]:
    out: list[InputFormat] = []
    if not isinstance(value, list):
        return out
    for raw in value:
        if not isinstance(raw, dict):
            continue
        kind = raw.get("type")
        if kind not in ("file", "folder"):
            continue
        exts = raw.get("extensions")
        requires = raw.get("requires")
        out.append(
            InputFormat(
                kind=kind,
                extensions=[str(x) for x in exts if isinstance(x, str)] if isinstance(exts, list) else [],
                requires=[str(x) for x in requires if isinstance(x, str)] if isinstance(requires, list) else [],
            )
        )
    return out


def _parse_input(raw: dict) -> InputSpec:
    spec = InputSpec(
        id=str(raw.get("id") or ""),
        label=str(raw.get("label") or ""),
        role=str(raw.get("role") or "game"),
        optional=bool(raw.get("optional", False)),
        shared=str(raw.get("shared") or ""),
        formats=_parse_formats(raw.get("formats")),
        check=raw.get("check") if isinstance(raw.get("check"), dict) else {},
        dumps=raw.get("dumps") if isinstance(raw.get("dumps"), list) else [],
        contains=[str(x) for x in raw.get("contains", [])] if isinstance(raw.get("contains"), list) else [],
        into=str(raw.get("into") or ""),
        name=str(raw.get("name") or ""),
        extract=str(raw.get("extract") or ""),
        sha256=str(raw.get("sha256") or ""),
        destination=str(raw.get("destination") or ""),
    )
    return _normalize_shared_input(spec)


SWITCH_SHARED_KEYS = ("switch.prod-keys", "switch.title-keys")
WIIU_SHARED_KEY = "wiiu.common-key"


def _normalize_shared_input(spec: InputSpec) -> InputSpec:
    """Mirror RecompLauncher's handling of the legacy shared key values.

    Switch keys stopped being shared: old manifests are read as a plain .keys
    file picked for that game. The Wii U common key stays shared in
    RecompLauncher; RecompDeck asks for that file per game and writes the
    launcher's shared-keys copy so both launchers can rebuild the game.
    """
    if spec.role != "key":
        return spec
    if spec.shared in SWITCH_SHARED_KEYS:
        spec.shared = ""
        if not spec.formats:
            spec.formats = [InputFormat(kind="file", extensions=["keys"])]
    elif spec.shared == WIIU_SHARED_KEY:
        spec.shared_key = WIIU_SHARED_KEY
        spec.shared = ""
        if not spec.formats:
            spec.formats = [InputFormat(kind="file", extensions=["key", "keys", "txt"])]
    return spec


def _parse_prepare(raw: Any) -> Optional[PrepareSpec]:
    if not isinstance(raw, dict):
        return None
    options: list[PrepareOption] = []
    for o in raw.get("options", []) if isinstance(raw.get("options"), list) else []:
        if not isinstance(o, dict):
            continue
        option = PrepareOption(
            id=str(o.get("id") or ""),
            label=str(o.get("label") or ""),
            note=str(o.get("note") or ""),
            args=[str(a) for a in o.get("args", [])] if isinstance(o.get("args"), list) else [],
            os_list=[str(a) for a in o.get("os", [])] if isinstance(o.get("os"), list) else [],
            gpu=str(o.get("gpu") or ""),
            license=o.get("license") if isinstance(o.get("license"), dict) else None,
            start_on=o.get("default") if isinstance(o.get("default"), bool) else None,
            required=bool(o.get("required", False)),
        )
        if option.id and option.label:
            options.append(option)
    program = raw.get("program")
    done = raw.get("done")
    done_list: list[str] = []
    if isinstance(done, str) and done.strip():
        done_list = [done]
    elif isinstance(done, list):
        done_list = [str(x) for x in done if isinstance(x, str) and x.strip()]
    env = raw.get("env") if isinstance(raw.get("env"), dict) else {}
    return PrepareSpec(
        program=[str(x) for x in program if isinstance(x, str)] if isinstance(program, list) else [],
        args=[str(a) for a in raw.get("args", [])] if isinstance(raw.get("args"), list) else [],
        label=str(raw.get("label") or ""),
        options=options,
        done=done_list,
        env={str(k): str(v) for k, v in env.items()},
        keeps_copy=bool(raw.get("keeps_copy", False)),
    )


def _parse_start(raw: Any) -> Optional[StartSpec]:
    if not isinstance(raw, dict):
        return None
    program = raw.get("program")
    args = raw.get("args")
    env = raw.get("env") if isinstance(raw.get("env"), dict) else {}
    return StartSpec(
        program=[str(x) for x in program if isinstance(x, str)] if isinstance(program, list) else [],
        args=[str(a) for a in args] if isinstance(args, list) else [],
        env={str(k): str(v) for k, v in env.items()},
    )


def _parse_games(value: Any) -> list[GameSpec]:
    if not isinstance(value, list):
        return []
    out: list[GameSpec] = []
    seen: set[str] = set()
    for raw in value:
        if not isinstance(raw, dict):
            continue
        game_id = str(raw.get("id") or "")
        name = str(raw.get("name") or "").strip()
        if not GAME_ID.match(game_id) or not name or game_id in seen:
            continue
        seen.add(game_id)
        out.append(
            GameSpec(
                id=game_id,
                name=name,
                args=[str(x) for x in raw.get("args", []) if isinstance(x, str)]
                if isinstance(raw.get("args"), list)
                else [],
                inputs=[str(x) for x in raw.get("inputs", []) if isinstance(x, str)]
                if isinstance(raw.get("inputs"), list)
                else [],
                saves=[str(x) for x in raw.get("saves", []) if isinstance(x, str) and x.strip()]
                if isinstance(raw.get("saves"), list)
                else [],
                console=str(raw.get("console") or raw.get("origin") or ""),
                edition_of=str(raw.get("edition_of") or ""),
                title_id=str(raw.get("title_id") or ""),
            )
        )
    if len(out) < 2:
        return []
    # Match RecompLauncher: an edition_of that doesn't fit is ignored and
    # the entry becomes a game of its own.
    by_id = {g.id: g for g in out}
    taken: dict[str, set[str]] = {}
    for game in out:
        if not game.edition_of:
            continue
        lead = by_id.get(game.edition_of)
        used = taken.setdefault(game.edition_of, set())
        fits = bool(
            lead
            and game.edition_of != game.id
            and not lead.edition_of
            and lead.console
            and game.console
            and lead.console != game.console
            and game.console not in used
        )
        if fits:
            used.add(game.console)
        else:
            game.edition_of = ""
    return out


def _trim_catalog_games(value: Any) -> list[dict]:
    out: list[dict] = []
    if not isinstance(value, list):
        return out
    for raw in value:
        if not isinstance(raw, dict):
            continue
        item: dict[str, Any] = {}
        for key in ("id", "name", "args", "inputs", "saves", "console", "origin", "edition_of", "title_id"):
            if key in raw:
                item[key] = raw[key]
        out.append(item)
    return out


def profile_from_catalog(entry: dict, tag: str = "") -> Optional[Profile]:
    manifest = manifest_from_catalog(entry, tag)
    if manifest is None:
        return None
    return parse_profile(manifest)


def parse_profile(raw: Any) -> Profile:
    if not isinstance(raw, dict):
        raise UnsupportedProfile("recomplauncher.json is not an object.")
    fmt = raw.get("format")
    if fmt not in (None, 1):
        raise UnsupportedProfile(f"recomplauncher.json format {fmt!r} is not supported.")
    inputs_raw = raw.get("inputs")
    inputs: list[InputSpec] = []
    if isinstance(inputs_raw, list):
        inputs = [_parse_input(x) for x in inputs_raw if isinstance(x, dict)]
    game = raw.get("game")
    if isinstance(game, dict) and not any(i.id == "game" for i in inputs):
        kind = str(game.get("kind") or "iso")
        if kind == "folder":
            formats = [InputFormat(kind="folder")]
        elif kind == "iso_or_folder":
            formats = [InputFormat(kind="file"), InputFormat(kind="folder")]
        else:
            formats = [InputFormat(kind="file")]
        inputs.append(
            InputSpec(
                id="game",
                label=str(game.get("label") or "Your game file"),
                role="game",
                formats=formats,
                check=game.get("check") if isinstance(game.get("check"), dict) else {},
                dumps=game.get("dumps") if isinstance(game.get("dumps"), list) else [],
                contains=[str(x) for x in game.get("contains", [])] if isinstance(game.get("contains"), list) else [],
                into=str(game.get("into") or ""),
                name=str(game.get("name") or ""),
                extract=str(game.get("extract") or ""),
            )
        )
        update = game.get("update")
        if isinstance(update, dict) and not any(i.id == "update" for i in inputs):
            accepts = str(update.get("accepts") or "").lower()
            wants_file = not accepts or "file" in accepts
            wants_folder = "folder" in accepts
            update_formats: list[InputFormat] = []
            if wants_file:
                update_formats.append(InputFormat(kind="file"))
            if wants_folder:
                update_formats.append(InputFormat(kind="folder"))
            inputs.append(
                InputSpec(
                    id="update",
                    label=str(update.get("label") or "Your game update"),
                    role="update",
                    optional=bool(update.get("optional", False)),
                    formats=update_formats,
                    into=str(update.get("into") or ""),
                    name=str(update.get("name") or ""),
                    sha256=str(update.get("sha256") or ""),
                )
            )
    seen: set[str] = set()
    for item in inputs:
        if not item.id or item.id in seen:
            raise UnsupportedProfile("The profile has duplicate or empty input IDs.")
        seen.add(item.id)
    return Profile(
        raw=raw,
        inputs=inputs,
        prepare=_parse_prepare(raw.get("prepare")),
        start=_parse_start(raw.get("start")),
        format=1,
        games=_parse_games(raw.get("games")),
    )


def _usable_manifest(value: object) -> Optional[dict]:
    if not isinstance(value, dict) or not value:
        return None
    if value.get("format") not in (None, 1):
        return None
    # Empty launcher objects sometimes appear in the catalog next to a valid
    # ``ours.profile``. Treat a manifest as usable when it carries any real
    # setting beyond the schema marker and format number.
    if not any(
        key not in ("$schema", "format") and item not in (None, "", [], {})
        for key, item in value.items()
    ):
        return None
    return value


def _with_catalog_games(manifest: Optional[dict], entry: dict) -> Optional[dict]:
    if manifest is None:
        return None
    if _parse_games(manifest.get("games")):
        return manifest
    catalog_games = _trim_catalog_games(entry.get("games"))
    if not _parse_games(catalog_games):
        return manifest
    merged = copy.deepcopy(manifest)
    merged["games"] = catalog_games
    return merged


def manifest_from_catalog(entry: dict, tag: str = "") -> Optional[dict]:
    entry_tag = str(entry.get("tag") or "")
    launcher = _usable_manifest(entry.get("launcher"))
    if launcher is not None:
        if not tag or not entry_tag or same_tag(tag, entry_tag) or not entry.get("launcher_from"):
            return _with_catalog_games(launcher, entry)
    per_os = entry.get("launcher_for")
    if isinstance(per_os, dict):
        linux = _usable_manifest(per_os.get("linux"))
        if linux is not None:
            return _with_catalog_games(linux, entry)
    ours = entry.get("ours")
    if isinstance(ours, dict):
        profile = _usable_manifest(ours.get("profile"))
        if profile is not None:
            ours_tag = str(ours.get("tag") or "")
            if not tag or not ours_tag or same_tag(tag, ours_tag) or same_tag(tag, entry_tag):
                return _with_catalog_games(profile, entry)
    from .builtin_profiles import profile_for

    builtin = profile_for(entry)
    if builtin is not None:
        return _with_catalog_games(builtin, entry)
    return None


def load_manifest_file(path: Path) -> Optional[dict]:
    import json

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def home_paths(env: Optional[dict] = None) -> dict[str, str]:
    env = dict(os.environ if env is None else env)
    home = Path(env.get("HOME") or os.path.expanduser("~"))
    local = Path(env.get("XDG_DATA_HOME") or home / ".local" / "share")
    config = Path(env.get("XDG_CONFIG_HOME") or home / ".config")
    return {
        "home": str(home),
        "local": str(local),
        "config": str(config),
        "appdata": str(local),
        "documents": str(home / "Documents"),
    }


def fill_text(
    text: str,
    *,
    install: Path,
    game: Optional[Path] = None,
    inputs: Optional[dict[str, Path]] = None,
    env: Optional[dict] = None,
) -> str:
    if "{" not in text:
        return text
    hp = home_paths(env)
    out = text
    replacements = {
        "{install}": str(install),
        "{data}": str(install / "recompdata"),
        "{pad}": "",
        "{documents}": hp["documents"],
        "{appdata}": hp["appdata"],
        "{local}": hp["local"],
        "{config}": hp["config"],
        "{home}": hp["home"],
        "{game}": str(game) if game is not None else "",
    }
    for key, value in replacements.items():
        out = out.replace(key, value)
    for input_id, path in (inputs or {}).items():
        out = out.replace(f"{{input:{input_id}}}", str(path))
    return out


def expand_args(
    args: list[str],
    *,
    install: Path,
    game: Optional[Path],
    inputs: dict[str, Path],
    optional_ids: set[str] | None = None,
    env: Optional[dict] = None,
) -> list[str]:
    out = []
    for arg in args:
        expanded = fill_text(arg, install=install, game=game, inputs=inputs, env=env)
        # An argument naming an input that wasn't picked is left out as a whole.
        if "{input:" in expanded:
            continue
        out.append(expanded)
    return out


def expand_env(
    values: dict[str, str],
    *,
    install: Path,
    game: Optional[Path],
    inputs: dict[str, Path],
    env: Optional[dict] = None,
) -> dict[str, str]:
    out: dict[str, str] = {}
    for key, value in values.items():
        if not ENV_NAME.match(key):
            continue
        expanded = fill_text(value, install=install, game=game, inputs=inputs, env=env)
        if "{input:" in expanded:
            continue
        out[key] = expanded
    return out


def done_paths(prepare: Optional[PrepareSpec], install: Path, env: Optional[dict] = None) -> list[Path]:
    if prepare is None:
        return []
    return [Path(fill_text(item, install=install, env=env)) for item in prepare.done]


def program_path(install: Path, candidates: list[str]) -> Optional[Path]:
    for name in candidates:
        if not name or name.startswith("/") or ".." in Path(name).parts:
            continue
        candidate = install / name
        if candidate.is_file() and inside(candidate, install):
            return candidate
    return None


def gpu_brands() -> set[str]:
    brands: set[str] = set()
    try:
        if Path("/sys/module/nvidia").exists():
            brands.add("nvidia")
        if Path("/sys/module/amdgpu").exists():
            brands.add("amd")
    except OSError:
        pass
    return brands


def prepare_options_public(
    profile: Optional[Profile],
    *,
    os_name: str = "linux",
    brands: Optional[set[str]] = None,
) -> list[dict]:
    """List the prepare.options offered on this system for the QAM/API."""
    if profile is None or profile.prepare is None:
        return []
    brands = gpu_brands() if brands is None else brands
    out: list[dict] = []
    for option in profile.prepare.options:
        if not option.applies(os_name, brands):
            continue
        out.append(
            {
                "id": option.id,
                "label": option.label,
                "note": option.note,
                "default": option.on({}),
                "license": dict(option.license) if isinstance(option.license, dict) else None,
                "gpu": option.gpu,
                "os": list(option.os_list),
                "required": option.required,
            }
        )
    return out


def option_args(
    prepare: PrepareSpec,
    picked: dict[str, bool],
    *,
    os_name: str = "linux",
    brands: Optional[set[str]] = None,
) -> list[str]:
    brands = gpu_brands() if brands is None else brands
    args: list[str] = []
    for option in prepare.options:
        if not option.applies(os_name, brands):
            continue
        if option.on(picked):
            args.extend(option.args)
    return args
