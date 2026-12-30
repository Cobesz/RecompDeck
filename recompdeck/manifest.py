"""Read the open `recomplauncher.json` setup manifest (format 1) and expand its arguments."""

from __future__ import annotations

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
class Profile:
    raw: dict
    inputs: list[InputSpec]
    prepare: Optional[PrepareSpec]
    start: Optional[StartSpec]
    format: int = 1

    def main_input(self) -> Optional[InputSpec]:
        for item in self.inputs:
            if item.role == "game":
                return item
        for item in self.inputs:
            if item.role == "disc":
                return item
        return None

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
        return self.prepare is not None or any(i.picked and i.extract for i in self.inputs)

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
            if item is main:
                if item.into.strip() and not item.extract:
                    return "This recomp expects its file inside the install folder (into); this is not supported yet."
                if item.destination.strip():
                    return "This recomp places input inside the install folder (destination); this is not supported yet."
        if self.inputs and main is None:
            return "The profile has no main input (game or disc)."
        if self.prepare is not None:
            if not self.prepare.program:
                return "The setup step does not name a program."
            for option in self.prepare.options:
                if option.required:
                    return f"Setup option '{option.id}' is required; this is not supported yet."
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
    return InputSpec(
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
        if isinstance(game.get("update"), dict):
            raise UnsupportedProfile("The legacy game.update input is not supported.")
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


def manifest_from_catalog(entry: dict, tag: str = "") -> Optional[dict]:
    entry_tag = str(entry.get("tag") or "")
    launcher = _usable_manifest(entry.get("launcher"))
    if launcher is not None:
        if not tag or not entry_tag or same_tag(tag, entry_tag) or not entry.get("launcher_from"):
            return launcher
    per_os = entry.get("launcher_for")
    if isinstance(per_os, dict):
        linux = _usable_manifest(per_os.get("linux"))
        if linux is not None:
            return linux
    ours = entry.get("ours")
    if isinstance(ours, dict):
        profile = _usable_manifest(ours.get("profile"))
        if profile is not None:
            ours_tag = str(ours.get("tag") or "")
            if not tag or not ours_tag or same_tag(tag, ours_tag) or same_tag(tag, entry_tag):
                return profile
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
