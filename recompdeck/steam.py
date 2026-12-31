"""Add installed recomps to Steam's non-Steam games list and restart Steam."""

from __future__ import annotations

import difflib
import hashlib
import os
import pwd
import re
import shlex
import shutil
import signal
import struct
import subprocess
import time
import urllib.parse
import zlib
from pathlib import Path
from typing import Any, Optional

from .errors import SteamError
from .launcher import find_recomp_launcher
from .util import atomic_write_bytes

STEAM_TAG = "RecompDeck"
EMULATION_MARKER_PREFIX = "recompdeck-retrodeck:"
TENDER_LAUNCHER_SUFFIX = "/bin/tender-rom-launcher"
PLAY_ID_RE = re.compile(r"(?:^|\s)--play\s+['\"]?([^\s'\"]+)")
LAUNCHER_ENV_KEYS = (
    "HOME",
    "USER",
    "LOGNAME",
    "PATH",
    "DISPLAY",
    "WAYLAND_DISPLAY",
    "XAUTHORITY",
    "XDG_RUNTIME_DIR",
    "XDG_SESSION_TYPE",
    "XDG_CURRENT_DESKTOP",
    "DBUS_SESSION_BUS_ADDRESS",
    "PULSE_SERVER",
    "PIPEWIRE_RUNTIME_DIR",
    "SWAYSOCK",
    "WAYLAND_SOCKET",
    "STEAM_FRAME_FORCE_CLOSE",
)


class VdfU64(int):
    """Marker for 64-bit unsigned VDF integers."""


# ---------------------------------------------------------------------------
# Binary VDF (shortcuts.vdf)


def _read_cstr(data: bytes, pos: int) -> tuple[str, int]:
    end = data.find(b"\x00", pos)
    if end < 0:
        raise SteamError("Steam's shortcuts.vdf contains an unterminated string.")
    try:
        value = data[pos:end].decode("utf-8")
    except UnicodeDecodeError:
        value = data[pos:end].decode("utf-8", "replace")
    return value, end + 1


def _read_map(data: bytes, pos: int) -> tuple[list[tuple[str, Any]], int]:
    out: list[tuple[str, Any]] = []
    while pos < len(data):
        kind = data[pos]
        pos += 1
        if kind == 0x08:
            return out, pos
        key, pos = _read_cstr(data, pos)
        if kind == 0x00:
            value, pos = _read_map(data, pos)
        elif kind == 0x01:
            value, pos = _read_cstr(data, pos)
        elif kind == 0x02:
            if pos + 4 > len(data):
                raise SteamError("Steam's shortcuts.vdf is truncated.")
            value = struct.unpack_from("<i", data, pos)[0]
            pos += 4
        elif kind == 0x07:
            if pos + 8 > len(data):
                raise SteamError("Steam's shortcuts.vdf is truncated.")
            value = VdfU64(struct.unpack_from("<Q", data, pos)[0])
            pos += 8
        else:
            raise SteamError("Steam's shortcuts.vdf has an unsupported value type.")
        out.append((key, value))
    raise SteamError("Steam's shortcuts.vdf is truncated.")


def parse_vdf(data: bytes) -> list[tuple[str, Any]]:
    if not data:
        return []
    pos = 0
    top: list[tuple[str, Any]] = []
    while pos < len(data):
        kind = data[pos]
        pos += 1
        if kind == 0x08:
            break
        if kind != 0x00:
            raise SteamError("Steam's shortcuts.vdf has an unexpected format.")
        key, pos = _read_cstr(data, pos)
        value, pos = _read_map(data, pos)
        top.append((key, value))
    return top


def _write_map(out: bytearray, entries: list[tuple[str, Any]]) -> None:
    for key, value in entries:
        key_bytes = key.encode("utf-8") + b"\x00"
        if isinstance(value, list):
            out.append(0x00)
            out.extend(key_bytes)
            _write_map(out, value)
        elif isinstance(value, str):
            out.append(0x01)
            out.extend(key_bytes)
            out.extend(value.encode("utf-8"))
            out.append(0x00)
        elif isinstance(value, VdfU64):
            out.append(0x07)
            out.extend(key_bytes)
            out.extend(struct.pack("<Q", int(value)))
        elif isinstance(value, int):
            out.append(0x02)
            out.extend(key_bytes)
            out.extend(struct.pack("<i", int(value)))
        else:
            raise SteamError("Unsupported value in shortcuts.vdf.")
    out.append(0x08)


def write_vdf(top: list[tuple[str, Any]]) -> bytes:
    out = bytearray()
    _write_map(out, top)
    return bytes(out)


def _get(entries: list[tuple[str, Any]], key: str) -> Any:
    for k, v in entries:
        if k.lower() == key.lower():
            return v
    return None


def steam_app_id(exe_quoted: str, name: str) -> int:
    return (zlib.crc32(f"{exe_quoted}{name}".encode("utf-8")) & 0xFFFFFFFF) | 0x80000000


def _signed32(value: int) -> int:
    value &= 0xFFFFFFFF
    return value - 0x100000000 if value >= 0x80000000 else value


def played_id(launch_options: Any) -> Optional[str]:
    if not isinstance(launch_options, str):
        return None
    match = PLAY_ID_RE.search(launch_options)
    return match.group(1) if match else None


def _unquote_path(value: Any) -> Optional[Path]:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in ("\"", "'"):
        text = text[1:-1]
    return Path(text) if text else None


def _script_play_id(path: Path, data_dir: Optional[Path] = None) -> Optional[str]:
    """Read the --play id from a RecompLauncher launch script, never from arbitrary files."""
    try:
        if not path.is_file() or path.is_symlink() or path.suffix.lower() not in (".sh", ".desktop"):
            return None
        if path.stat().st_size > 16384:
            return None
        if data_dir is not None:
            scripts = (Path(data_dir) / "steam-launch").resolve()
            if path.resolve().parent != scripts:
                return None
        elif path.parent.name != "steam-launch":
            return None
        text = path.read_text(encoding="utf-8", errors="replace")
    except (OSError, ValueError):
        return None
    match = PLAY_ID_RE.search(text)
    return match.group(1) if match else None


def _entry_recomp_id(entry: Any, data_dir: Optional[Path] = None) -> Optional[str]:
    if not isinstance(entry, list):
        return None
    launch = played_id(_get(entry, "LaunchOptions"))
    if launch:
        return launch
    path = _unquote_path(_get(entry, "Exe"))
    if path is None:
        return None
    return _script_play_id(path, data_dir)


def shortcut_ids_in_bytes(data: bytes, *, data_dir: Optional[Path] = None) -> set[str]:
    try:
        top = parse_vdf(data)
    except SteamError:
        return set()
    ids: set[str] = set()
    for key, value in top:
        if key.lower() != "shortcuts" or not isinstance(value, list):
            continue
        for _slot, entry in value:
            found = _entry_recomp_id(entry, data_dir)
            if found:
                ids.add(found)
    return ids


def steam_shortcut_ids(
    steam_root: Optional[Path],
    *,
    data_dir: Optional[Path] = None,
) -> set[str]:
    """Return recomp ids that already have a Steam non-Steam shortcut."""
    if steam_root is None:
        return set()
    ids: set[str] = set()
    for account in steam_accounts(steam_root):
        path = account / "config" / "shortcuts.vdf"
        try:
            data = path.read_bytes()
        except OSError:
            continue
        ids.update(shortcut_ids_in_bytes(data, data_dir=data_dir))
    return ids


def remove_shortcut_bytes(
    old: Optional[bytes],
    *,
    recomp_id: str,
    data_dir: Optional[Path] = None,
    extra_ids: Optional[set[str]] = None,
) -> tuple[bytes, int]:
    """Remove shortcuts for one recomp (and any of its pack games)."""
    targets = {recomp_id}
    if extra_ids:
        targets.update(str(item) for item in extra_ids if item)
    top = parse_vdf(old or b"")
    removed = 0
    changed = False
    new_top: list[tuple[str, Any]] = []
    for key, value in top:
        if key.lower() == "shortcuts" and isinstance(value, list):
            kept: list[tuple[str, Any]] = []
            for slot, entry in value:
                if _entry_recomp_id(entry, data_dir) in targets:
                    removed += 1
                    changed = True
                else:
                    kept.append((slot, entry))
            new_top.append((key, kept))
        else:
            new_top.append((key, value))
    if not changed:
        return old or b"", 0
    return write_vdf(new_top), removed


def remove_shortcuts(
    steam_root: Path,
    recomp_id: str,
    *,
    data_dir: Optional[Path] = None,
    extra_ids: Optional[set[str]] = None,
) -> dict[str, Any]:
    planned: list[tuple[Path, bytes, bytes, int]] = []
    errors: list[str] = []
    for account in steam_accounts(steam_root):
        path = account / "config" / "shortcuts.vdf"
        if not path.exists():
            continue
        try:
            old = path.read_bytes()
            new, removed = remove_shortcut_bytes(
                old, recomp_id=recomp_id, data_dir=data_dir, extra_ids=extra_ids
            )
        except (OSError, SteamError) as exc:
            errors.append(f"{account.name}: {exc}")
            continue
        if removed:
            planned.append((path, old, new, removed))
    for path, old, new, _removed in planned:
        try:
            backup = path.with_name(path.name + ".recompdeck-backup")
            backup.write_bytes(old)
        except OSError:
            pass
        _atomic_write(path, new)
    return {
        "accounts": len(planned),
        "removed": sum(item[3] for item in planned),
        "errors": errors,
    }


def _entry_is_ours(entry: Any, exe_quoted: str, name: str, launch: str, recomp_id: str) -> bool:
    if not isinstance(entry, list):
        return False
    entry_exe = _get(entry, "Exe")
    entry_launch = _get(entry, "LaunchOptions")
    if entry_exe == exe_quoted and entry_launch == launch:
        return True
    tags = _get(entry, "tags")
    has_tag = isinstance(tags, list) and any(v == STEAM_TAG for _, v in tags)
    # RecompDeck's RetroDECK shortcuts carry a unique marker in launch options;
    # the wrapper path may move with plugin settings, so the marker plus our tag
    # is what keeps the entry replaceable in place instead of duplicating it.
    if (
        launch.startswith(EMULATION_MARKER_PREFIX)
        and entry_launch == launch
        and (has_tag or (isinstance(entry_exe, str) and "recompdeck" in entry_exe.lower()))
    ):
        return True
    if played_id(entry_launch) == recomp_id and isinstance(entry_exe, str):
        if "recomplauncher" in entry_exe.lower():
            return True
        if has_tag:
            return True
    return False


def add_shortcut_bytes(
    old: Optional[bytes],
    *,
    recomp_id: str,
    name: str,
    exe: str,
    start_dir: str,
    launch: str,
    icon: str = "",
    tag: str = STEAM_TAG,
) -> tuple[bytes, int]:
    """Return new shortcuts.vdf bytes and the app id for one non-Steam game."""
    top = parse_vdf(old or b"")
    shortcuts_map: Optional[list[tuple[str, Any]]] = None
    for idx, (key, value) in enumerate(top):
        if key.lower() == "shortcuts" and isinstance(value, list):
            shortcuts_map = value
            break
    if shortcuts_map is None:
        shortcuts_map = []
        top = [("shortcuts", shortcuts_map)]

    quoted_exe = f'"{exe}"'
    app_id = steam_app_id(quoted_exe, name)
    entry: list[tuple[str, Any]] = [
        ("appid", _signed32(app_id)),
        ("AppName", name),
        ("Exe", quoted_exe),
        ("StartDir", f'"{start_dir}"'),
        ("icon", icon),
        ("ShortcutPath", ""),
        ("LaunchOptions", launch),
        ("IsHidden", 0),
        ("AllowDesktopConfig", 1),
        ("AllowOverlay", 1),
        ("OpenVR", 0),
        ("Devkit", 0),
        ("DevkitGameID", ""),
        ("DevkitOverrideAppID", 0),
        ("LastPlayTime", 0),
        ("FlatpakAppID", ""),
        ("tags", [("0", tag)]),
    ]

    replaced = False
    kept: list[tuple[str, Any]] = []
    for key, value in shortcuts_map:
        if isinstance(value, list) and _entry_is_ours(value, quoted_exe, name, launch, recomp_id):
            if not replaced:
                kept.append((key, entry))
                replaced = True
            continue
        kept.append((key, value))
    if not replaced:
        next_key = 0
        for key, _value in kept:
            if key.isdigit():
                next_key = max(next_key, int(key) + 1)
        kept.append((str(next_key), entry))
    shortcuts_map[:] = kept
    return write_vdf(top), app_id


# ---------------------------------------------------------------------------
# RetroDECK emulation shortcuts


def emulation_marker(shortcut_id: str) -> str:
    return f"{EMULATION_MARKER_PREFIX}{shortcut_id}"


def normalise_shortcut_name(name: str) -> str:
    return " ".join(str(name or "").split()).casefold()


def _shortcut_entries(steam_root: Optional[Path]):
    if steam_root is None:
        return
    for account in steam_accounts(steam_root):
        path = account / "config" / "shortcuts.vdf"
        try:
            data = path.read_bytes()
        except OSError:
            continue
        try:
            top = parse_vdf(data)
        except SteamError:
            continue
        for key, value in top:
            if key.lower() != "shortcuts" or not isinstance(value, list):
                continue
            for _slot, entry in value:
                if isinstance(entry, list):
                    yield entry


def _has_recompdeck_tag(entry: Any) -> bool:
    if not isinstance(entry, list):
        return False
    tags = _get(entry, "tags")
    return isinstance(tags, list) and any(v == STEAM_TAG for _, v in tags)


LAUNCHER_SHORTCUT_NAME = "RecompLauncher"
STEAM_SHORTCUT_GAME_ID_LOW = 0x02000000
STEAM_ADD_MARKER = Path("/tmp/addnonsteamgamefile")


def _steam_game_id(app_id: int) -> str:
    """Steam's 64-bit GameID string for a non-Steam shortcut app id."""
    return str(((int(app_id) & 0xFFFFFFFF) << 32) | STEAM_SHORTCUT_GAME_ID_LOW)


def _launcher_shortcut(root: Optional[Path]) -> tuple[int, dict] | None:
    """Find RecompLauncher's own non-Steam shortcut (not a --play recomp entry)."""
    if root is None:
        return None
    for entry in _shortcut_entries(root):
        name = _get(entry, "AppName")
        launch = _get(entry, "LaunchOptions")
        if not isinstance(name, str) or normalise_shortcut_name(name) != "recomplauncher":
            continue
        if isinstance(launch, str) and played_id(launch):
            continue
        app_id = _get(entry, "appid")
        if isinstance(app_id, int):
            return int(app_id) & 0xFFFFFFFF, entry
    return None


def _steam_launcher_processes(app_id: int) -> list[tuple[int, str]]:
    """Processes in a non-Steam shortcut's Steam cgroup, launcher binary first.

    An AppImage launch briefly has only the AppImage runtime wrapper before the
    mounted ``recomplauncher`` binary appears. The wrapper does not reliably
    forward SIGTERM, so callers closing onboarding prefer the real binary.
    """
    token = f"app-steam-app{int(app_id)}-"
    proc = Path("/proc")
    try:
        entries = list(proc.iterdir())
    except OSError:
        return []
    preferred: list[tuple[int, str]] = []
    wrappers: list[tuple[int, str]] = []
    other: list[tuple[int, str]] = []
    for entry in entries:
        if not entry.name.isdigit():
            continue
        if _process_state(entry.name) in ("", "Z", "X"):
            continue
        try:
            cgroup = (entry / "cgroup").read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if token not in cgroup:
            continue
        try:
            comm = (entry / "comm").read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            comm = ""
        pid = int(entry.name)
        lowered = comm.lower()
        if comm == "recomplauncher":
            preferred.append((pid, comm))
        elif lowered.startswith("recomplauncher"):
            wrappers.append((pid, comm))
        else:
            other.append((pid, comm))
    return preferred + wrappers + other


def _steam_launcher_pids(app_id: int) -> list[int]:
    return [pid for pid, _comm in _steam_launcher_processes(int(app_id))]


def launcher_running_in_steam(app_id: int) -> bool:
    """Whether any process in the RecompLauncher shortcut scope is still alive."""
    try:
        app_id_int = int(app_id)
    except (TypeError, ValueError):
        return False
    return bool(app_id_int > 0 and _steam_launcher_processes(app_id_int))


def close_launcher_in_steam(app_id: int, *, fallback_pid: Optional[int] = None) -> bool:
    """Stop a RecompLauncher started through Steam without signalling Steam.

    Look up the current process again because the initially reported PID can be
    the AppImage wrapper from before the real binary finished starting. Only
    RecompLauncher processes are signalled, never Steam's reaper or supervisor.
    """
    try:
        app_id_int = int(app_id)
    except (TypeError, ValueError):
        app_id_int = 0
    processes = _steam_launcher_processes(app_id_int) if app_id_int > 0 else []
    targets = [pid for pid, comm in processes if comm == "recomplauncher"]
    if not targets:
        targets = [
            pid
            for pid, comm in processes
            if comm.lower().startswith("recomplauncher")
        ]
    if not targets and isinstance(fallback_pid, int) and fallback_pid > 1:
        targets = [fallback_pid]
    if not targets:
        return False
    signaled = False
    for pid in dict.fromkeys(targets):
        try:
            os.kill(pid, signal.SIGTERM)
            signaled = True
        except ProcessLookupError:
            signaled = True
        except OSError:
            continue
    return signaled


def _write_launcher_shortcut_files(
    command,
    settings_dir: Path,
) -> Path:
    shortcuts_dir = Path(settings_dir) / "steam-shortcuts"
    shortcuts_dir.mkdir(parents=True, exist_ok=True)
    script = shortcuts_dir / "RecompLauncher.sh"
    desktop = shortcuts_dir / "RecompLauncher.desktop"
    args = [str(command.path), *list(command.prefix_args), "--bigpicture"]
    script_text = "#!/bin/sh\nexec " + " ".join(shlex.quote(part) for part in args) + ' "$@"\n'
    atomic_write_bytes(script, script_text.encode("utf-8"), mode=0o700)
    icon = str(command.path).replace("\n", " ")
    exec_line = str(script).replace("\n", " ")
    path_line = str(shortcuts_dir).replace("\n", " ")
    desktop_text = (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=RecompLauncher\n"
        f'Exec="{exec_line}"\n'
        f"Path={path_line}\n"
        f"Icon={icon}\n"
        "Categories=Game;\n"
        "Terminal=false\n"
    )
    atomic_write_bytes(desktop, desktop_text.encode("utf-8"), mode=0o600)
    return desktop


def ensure_launcher_shortcut(command, env: Optional[dict[str, str]], settings_dir: Path) -> dict:
    """Ensure RecompLauncher has a Steam shortcut and return its app id.

    In Steam Game Mode, gamescope only focuses windows Steam launched (its
    baselayer app list), so a direct AppImage launched by Decky is invisible
    behind Steam. Adding RecompLauncher as a non-Steam shortcut while Steam is
    open works in Gaming Mode without restarting Steam.
    """
    root = steam_dir(env)
    if root is None:
        raise SteamError("Steam's userdata folder was not found. Sign in to Steam once on this PC first.")
    existing = _launcher_shortcut(root)
    if existing is not None:
        app_id, _entry = existing
        return {"app_id": app_id, "game_id": _steam_game_id(app_id), "created": False}
    steam_env = _steam_env(env)
    kind, steam_bin, label = _steam_command(root, steam_env)
    if kind != "steam" or not steam_bin:
        raise SteamError("Steam is not available to open RecompLauncher in Game Mode.")
    desktop = _write_launcher_shortcut_files(command, Path(settings_dir))
    try:
        with open(STEAM_ADD_MARKER, "a", encoding="utf-8"):
            pass
        os.utime(STEAM_ADD_MARKER, None)
    except OSError:
        pass
    url = "steam://addnonsteamgame/" + urllib.parse.quote(str(desktop), safe="")
    _spawn_detached([steam_bin, url], steam_env)
    if not _wait_for(lambda: _launcher_shortcut(root) is not None, 10.0, 0.25):
        raise SteamError(
            "Steam did not add RecompLauncher to its library. Make sure Steam is signed in and try again."
        )
    found = _launcher_shortcut(root)
    if found is None:
        raise SteamError("Steam's RecompLauncher shortcut could not be found after adding it.")
    app_id, _entry = found
    return {"app_id": app_id, "game_id": _steam_game_id(app_id), "created": True}


def open_launcher_in_steam(
    command,
    env: Optional[dict[str, str]],
    settings_dir: Path,
    *,
    onboarding: bool,
) -> dict:
    """Open RecompLauncher through Steam so gamescope can show and focus it."""
    root = steam_dir(env)
    if root is None:
        raise SteamError("Steam's userdata folder was not found. Sign in to Steam once on this PC first.")
    shortcut = ensure_launcher_shortcut(command, env, settings_dir)
    app_id = int(shortcut["app_id"])
    steam_env = _steam_env(env)
    kind, steam_bin, label = _steam_command(root, steam_env)
    if kind != "steam" or not steam_bin:
        raise SteamError("Steam is not available to open RecompLauncher in Game Mode.")
    url = f"steam://rungameid/{shortcut['game_id']}"
    _spawn_detached([steam_bin, url], steam_env)
    deadline = time.monotonic() + 8.0
    pid: Optional[int] = None
    while time.monotonic() < deadline:
        pids = _steam_launcher_pids(app_id)
        if pids:
            pid = pids[0]
            break
        time.sleep(0.2)
    if pid is None:
        raise SteamError("Steam did not start RecompLauncher. Check Steam's library and try again.")
    return {
        "launched": True,
        "path": str(command.path),
        "kind": command.kind,
        "gaming_mode": True,
        "onboarding": bool(onboarding),
        "via": "steam",
        "steam_app_id": app_id,
        "pid": pid,
    }


def tender_shortcut_names(steam_root: Optional[Path]) -> set[str]:
    """Display names of non-Steam shortcuts owned by Tender."""
    names: set[str] = set()
    for entry in _shortcut_entries(steam_root):
        exe = _unquote_path(_get(entry, "Exe"))
        if exe is None or not str(exe).endswith(TENDER_LAUNCHER_SUFFIX):
            continue
        app_name = _get(entry, "AppName")
        if isinstance(app_name, str) and app_name.strip():
            names.add(normalise_shortcut_name(app_name))
    return names


def emulation_marker_ids(steam_root: Optional[Path]) -> set[str]:
    """Shortcut ids of RecompDeck's own RetroDECK shortcuts present in Steam."""
    ids: set[str] = set()
    for entry in _shortcut_entries(steam_root):
        launch = _get(entry, "LaunchOptions")
        if not isinstance(launch, str) or not launch.startswith(EMULATION_MARKER_PREFIX):
            continue
        if not _has_recompdeck_tag(entry):
            continue
        shortcut_id = launch[len(EMULATION_MARKER_PREFIX) :]
        if shortcut_id:
            ids.add(shortcut_id)
    return ids


def preflight_emulation_shortcut(
    name: str,
    *,
    env: Optional[dict[str, str]] = None,
    steam_root: Optional[Path] = None,
) -> Path:
    """Check Steam readiness and refuse to duplicate a Tender shortcut."""
    env = os.environ if env is None else env
    root = steam_root or steam_dir(env)
    if root is None:
        raise SteamError("Steam's userdata folder was not found. Sign in to Steam once on this PC first.")
    if not steam_accounts(root):
        raise SteamError("Sign in to Steam once on this PC first.")
    from .roms import display_title

    normalised = normalise_shortcut_name(display_title(name))
    tender_names = {
        normalise_shortcut_name(display_title(value))
        for value in tender_shortcut_names(root)
    }
    if normalised and normalised in tender_names:
        raise SteamError(
            f"Tender already has a Steam shortcut named '{name}'. RecompDeck will not add a duplicate."
        )
    return root


def remove_emulation_shortcut_bytes(
    old: Optional[bytes],
    *,
    shortcut_id: str,
    wrapper_exe: str,
) -> tuple[bytes, int]:
    top = parse_vdf(old or b"")
    marker = emulation_marker(shortcut_id)
    removed = 0
    changed = False
    new_top: list[tuple[str, Any]] = []
    for key, value in top:
        if key.lower() == "shortcuts" and isinstance(value, list):
            kept: list[tuple[str, Any]] = []
            for slot, entry in value:
                remove = False
                if isinstance(entry, list) and _get(entry, "LaunchOptions") == marker:
                    exe = _unquote_path(_get(entry, "Exe"))
                    if (exe is not None and str(exe) == str(wrapper_exe)) or _has_recompdeck_tag(entry):
                        remove = True
                if remove:
                    removed += 1
                    changed = True
                else:
                    kept.append((slot, entry))
            new_top.append((key, kept))
        else:
            new_top.append((key, value))
    if not changed:
        return old or b"", 0
    return write_vdf(new_top), removed


def remove_emulation_shortcuts(
    steam_root: Optional[Path],
    shortcut_id: str,
    wrapper_exe: str,
) -> dict[str, Any]:
    planned: list[tuple[Path, bytes, bytes, int]] = []
    errors: list[str] = []
    if steam_root is None:
        return {"accounts": 0, "removed": 0, "errors": []}
    for account in steam_accounts(steam_root):
        path = account / "config" / "shortcuts.vdf"
        if not path.exists():
            continue
        try:
            old = path.read_bytes()
            new, removed = remove_emulation_shortcut_bytes(
                old, shortcut_id=shortcut_id, wrapper_exe=wrapper_exe
            )
        except (OSError, SteamError) as exc:
            errors.append(f"{account.name}: {exc}")
            continue
        if removed:
            planned.append((path, old, new, removed))
    for path, old, new, _removed in planned:
        try:
            backup = path.with_name(path.name + ".recompdeck-backup")
            backup.write_bytes(old)
        except OSError:
            pass
        _atomic_write(path, new)
    return {
        "accounts": len(planned),
        "removed": sum(item[3] for item in planned),
        "errors": errors,
    }


def add_emulation_to_steam(
    shortcut_id: str,
    name: str,
    wrapper_exe: str,
    *,
    env: Optional[dict[str, str]] = None,
    steam_root: Optional[Path] = None,
    restart: bool = True,
) -> dict[str, Any]:
    """Add or update RecompDeck's RetroDECK shortcut and restart Steam."""
    env = os.environ if env is None else env
    root = preflight_emulation_shortcut(name, env=env, steam_root=steam_root)
    marker = emulation_marker(shortcut_id)
    accounts, app_id = write_shortcuts(
        root,
        recomp_id=shortcut_id,
        name=name,
        exe=str(wrapper_exe),
        start_dir=str(Path(wrapper_exe).parent),
        launch=marker,
        icon="",
    )
    restart_info: dict[str, Any] = {}
    restart_error: Optional[str] = None
    if restart:
        try:
            restart_info = restart_steam(env=env, steam_root=root)
        except SteamError as exc:
            restart_error = str(exc)
    result: dict[str, Any] = {
        "accounts": accounts,
        "app_id": app_id,
        "name": name,
        "shortcut_id": shortcut_id,
        "marker": marker,
        "wrapper": str(wrapper_exe),
        "restarted": bool(restart_info.get("restarted", True)) if isinstance(restart_info, dict) and restart_info else False,
    }
    if restart_error:
        result["restart_error"] = restart_error
    return result


def remove_emulation_from_steam(
    shortcut_id: str,
    wrapper_exe: str,
    *,
    env: Optional[dict[str, str]] = None,
    steam_root: Optional[Path] = None,
    restart: bool = True,
) -> dict[str, Any]:
    env = os.environ if env is None else env
    root = steam_root or steam_dir(env)
    result = remove_emulation_shortcuts(root, shortcut_id, wrapper_exe)
    result["restarted"] = False
    if result["removed"] > 0 and restart and steam_running(env):
        try:
            info = restart_steam(env=env, steam_root=root)
            result["restarted"] = bool(info.get("restarted", True))
        except SteamError as exc:
            result["restart_error"] = str(exc)
    return result


# ---------------------------------------------------------------------------
# Discovery and files


def _home(env: Optional[dict[str, str]] = None) -> Path:
    env = os.environ if env is None else env
    if env.get("HOME"):
        return Path(env["HOME"])
    try:
        return Path(pwd.getpwuid(os.getuid()).pw_dir)
    except KeyError:
        return Path.home()


def steam_dir(env: Optional[dict[str, str]] = None) -> Optional[Path]:
    env = os.environ if env is None else env
    override = str(env.get("RECOMPDECK_STEAM_DIR") or "").strip()
    if override:
        path = Path(override)
        return path if path.is_dir() else None
    home = _home(env)
    for candidate in (
        home / ".steam" / "steam",
        home / ".local" / "share" / "Steam",
        home / ".var" / "app" / "com.valvesoftware.Steam" / "data" / "Steam",
    ):
        if (candidate / "userdata").is_dir():
            return candidate
    return None


def steam_accounts(steam_root: Path) -> list[Path]:
    userdata = steam_root / "userdata"
    if not userdata.is_dir():
        return []
    accounts = []
    for entry in userdata.iterdir():
        if entry.is_dir() and entry.name.isdigit() and entry.name != "0":
            accounts.append(entry)
    return sorted(accounts)


def _quote_arg(value: str) -> str:
    if value and not any(c.isspace() or c in "\"'" for c in value):
        return value
    return '"' + value.replace('"', "") + '"'


def _shortcut_name_key(value: str) -> str:
    text = str(value or "").casefold()
    text = re.sub(r"['\u2019]s\b", "", text)
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


def _single_shortcut_name(game: str, recomp: str) -> Optional[str]:
    """Return one display name when game and recomp are the same or very similar."""
    a = _shortcut_name_key(game)
    b = _shortcut_name_key(recomp)
    if not a or not b:
        return None
    if a == b:
        return game
    if f" {a} " in f" {b} ":
        return recomp
    if f" {b} " in f" {a} ":
        return game
    words_a = set(a.split())
    words_b = set(b.split())
    if words_a and words_b:
        shared = words_a & words_b
        overlap = len(shared) / min(len(words_a), len(words_b))
        last_a = a.split()[-1]
        if overlap >= 0.8 or (len(last_a) >= 4 and last_a in shared and overlap >= 0.5):
            return recomp if len(b) >= len(a) else game
    if difflib.SequenceMatcher(None, a, b).ratio() >= 0.82:
        return recomp if len(b) >= len(a) else game
    return None


def shortcut_game_name(
    entry: dict,
    catalog_entry: Optional[dict] = None,
    *,
    game_name: Optional[str] = None,
) -> str:
    """Display original game plus the recomp name, e.g. Game (Recomp)."""
    catalog = catalog_entry if isinstance(catalog_entry, dict) else {}

    def text(value: object) -> str:
        return str(value or "").strip()

    recomp = (
        text(entry.get("name"))
        or text(catalog.get("name"))
        or text(entry.get("id"))
    )
    game = text(game_name)
    if not game:
        game = text(entry.get("game"))
    if not game:
        game = text(catalog.get("game"))
    if not game:
        about = catalog.get("about")
        if isinstance(about, dict):
            game = text(about.get("name"))
    if not game:
        game = text(catalog.get("name"))
    if game and recomp:
        single = _single_shortcut_name(game, recomp)
        if single is not None:
            return single
        return f"{game} ({recomp})"
    return game or recomp


ART_SLOTS: tuple[tuple[str, str], ...] = (
    ("cover", "p"),
    ("grid", ""),
    ("hero", "_hero"),
    ("logo", "_logo"),
    ("icon", "_icon"),
)
IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp")


def steam_art_urls(catalog_entry: Optional[dict]) -> dict[str, str]:
    if not isinstance(catalog_entry, dict):
        return {}
    urls: dict[str, str] = {}
    cover = catalog_entry.get("cover")
    if isinstance(cover, str) and cover.strip():
        urls["cover"] = cover.strip()
    grid = catalog_entry.get("project_grid") or catalog_entry.get("grid")
    if isinstance(grid, str) and grid.strip():
        urls["grid"] = grid.strip()
    hero = catalog_entry.get("hero") or catalog_entry.get("hero_4k")
    if isinstance(hero, str) and hero.strip():
        urls["hero"] = hero.strip()
    logo = catalog_entry.get("logo") or catalog_entry.get("project_logo")
    if isinstance(logo, str) and logo.strip():
        urls["logo"] = logo.strip()
    icon = catalog_entry.get("icon") or catalog_entry.get("project_icon")
    if isinstance(icon, str) and icon.strip():
        urls["icon"] = icon.strip()
    return urls


def _image_valid(path: Path) -> bool:
    try:
        with open(path, "rb") as handle:
            head = handle.read(16)
    except OSError:
        return False
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return True
    if head.startswith(b"\xff\xd8\xff"):
        return True
    if len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return True
    return False


def _cached_steam_asset(
    http,
    cache_dir: Path,
    url: str,
    *,
    errors: Optional[list[str]] = None,
) -> Optional[Path]:
    raw = str(url or "").strip()
    if not raw or http is None:
        return None
    clean_path = raw.split("?", 1)[0].split("#", 1)[0]
    ext = Path(clean_path).suffix.lower()
    if ext == ".jpeg":
        ext = ".jpg"
    if ext not in (".jpg", ".png", ".webp"):
        if errors is not None:
            errors.append("Unsupported shortcut art format.")
        return None
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        if errors is not None:
            errors.append(f"Could not create shortcut art cache: {exc}")
        return None
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]
    target = cache_dir / f"{digest}{ext}"
    if target.is_file() and _image_valid(target):
        return target
    if target.exists():
        try:
            target.unlink()
        except OSError:
            pass
    try:
        http.download_public_asset(raw, target)
    except Exception as exc:
        if errors is not None:
            errors.append(f"Could not download shortcut art: {exc}")
        return None
    if not _image_valid(target):
        try:
            target.unlink()
        except OSError:
            pass
        if errors is not None:
            errors.append("Downloaded shortcut art was not a valid image.")
        return None
    return target


def _write_shortcut_grid_art(
    steam_root: Path,
    app_id: int,
    art: dict[str, Path],
) -> None:
    if not art or not app_id:
        return
    for account in steam_accounts(steam_root):
        grid = account / "config" / "grid"
        try:
            grid.mkdir(parents=True, exist_ok=True)
        except OSError:
            continue
        for slot, suffix in ART_SLOTS:
            source = art.get(slot)
            if source is None or not source.is_file():
                continue
            ext = source.suffix.lower()
            if ext == ".jpeg":
                ext = ".jpg"
            if ext not in IMAGE_EXTENSIONS:
                continue
            base = f"{app_id}{suffix}"
            dest = grid / f"{base}{ext}"
            try:
                _atomic_write(dest, source.read_bytes())
            except OSError:
                continue
            for other in IMAGE_EXTENSIONS:
                if other != ext:
                    try:
                        (grid / f"{base}{other}").unlink(missing_ok=True)
                    except OSError:
                        pass


def _icon_for(entry: dict) -> str:
    cover = entry.get("cover_file")
    if isinstance(cover, str) and cover and Path(cover).is_file():
        return cover
    folder = entry.get("path")
    if isinstance(folder, str) and Path(folder).is_dir():
        root = Path(folder)
        for candidate in (root / "icon.png", root / ".DirIcon"):
            if candidate.is_file() and candidate.suffix.lower() in (".png", ".ico"):
                return str(candidate)
        try:
            for candidate in sorted(root.glob("*.png")):
                if candidate.is_file():
                    return str(candidate)
        except OSError:
            pass
    return ""


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = None
    try:
        mode = path.stat().st_mode & 0o777
    except OSError:
        pass
    temp = path.with_name(f".{path.name}.recompdeck-{os.getpid()}.tmp")
    try:
        with open(temp, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        if mode is not None:
            try:
                os.chmod(temp, mode)
            except OSError:
                pass
        os.replace(temp, path)
    except OSError as exc:
        try:
            temp.unlink()
        except OSError:
            pass
        raise SteamError(f"Could not write Steam shortcuts.vdf: {exc}") from exc


def write_shortcuts(
    steam_root: Path,
    *,
    recomp_id: str,
    name: str,
    exe: str,
    start_dir: str,
    launch: str,
    icon: str = "",
) -> tuple[int, int]:
    """Update every signed-in Steam account's shortcuts.vdf atomically."""
    accounts = steam_accounts(steam_root)
    if not accounts:
        raise SteamError("Sign in to Steam once on this PC first.")
    planned: list[tuple[Path, bytes, bytes | None]] = []
    failures: list[str] = []
    app_id = 0
    for account in accounts:
        config = account / "config"
        path = config / "shortcuts.vdf"
        try:
            old = path.read_bytes() if path.exists() else None
        except OSError as exc:
            failures.append(f"{account.name}: {exc}")
            continue
        try:
            new, app_id = add_shortcut_bytes(
                old,
                recomp_id=recomp_id,
                name=name,
                exe=exe,
                start_dir=start_dir,
                launch=launch,
                icon=icon,
            )
        except SteamError as exc:
            failures.append(f"{account.name}: {exc}")
            continue
        planned.append((path, new, old))
    if not planned:
        detail = failures[0] if failures else "no readable Steam account"
        raise SteamError(
            "Steam's list of non-Steam games could not be read, so it was left unchanged. "
            f"Add the game from Steam instead ({detail})."
        )
    for path, new, old in planned:
        if old is not None:
            try:
                backup = path.with_name(path.name + ".recompdeck-backup")
                backup.write_bytes(old)
            except OSError:
                pass
        _atomic_write(path, new)
    return len(planned), app_id


# ---------------------------------------------------------------------------
# Steam process control


def _process_state(pid: str) -> str:
    try:
        stat = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    # pid (comm) state ...; comm can contain spaces/parentheses.
    after = stat.rsplit(")", 1)
    if len(after) != 2:
        return ""
    parts = after[1].split()
    return parts[0] if parts else ""


def _proc_process_is_steam(pid: str) -> bool:
    if _process_state(pid) in ("", "Z", "X"):
        return False
    try:
        comm = Path(f"/proc/{pid}/comm").read_text(encoding="utf-8", errors="replace").strip()
        raw = Path(f"/proc/{pid}/cmdline").read_bytes()
    except OSError:
        return False
    args = [a.decode("utf-8", "replace") for a in raw.split(b"\0") if a]
    prog = args[0] if args else ""
    if comm == "steam":
        return True
    if prog.endswith("/steam/steam") and "steam-runtime" not in prog:
        return True
    return False


def steam_processes() -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []
    proc = Path("/proc")
    try:
        entries = list(proc.iterdir())
    except OSError:
        return out
    for entry in entries:
        if not entry.name.isdigit():
            continue
        if _proc_process_is_steam(entry.name):
            try:
                comm = (entry / "comm").read_text(encoding="utf-8", errors="replace").strip()
            except OSError:
                comm = "steam"
            out.append((int(entry.name), comm))
    return out


def steam_running(env: Optional[dict[str, str]] = None) -> bool:
    return bool(steam_processes())


def _steam_pids() -> set[int]:
    return {int(pid) for pid, _comm in steam_processes()}


def _alive_pids(pids: set[int]) -> list[int]:
    return [pid for pid in pids if _process_state(str(pid)) not in ("", "Z", "X")]


def _steam_env(env: Optional[dict[str, str]] = None) -> dict[str, str]:
    base = dict(os.environ if env is None else env)
    for pid, _comm in steam_processes():
        try:
            raw = Path(f"/proc/{pid}/environ").read_bytes()
        except OSError:
            continue
        found: dict[str, str] = {}
        for item in raw.split(b"\0"):
            if b"=" not in item:
                continue
            key, value = item.split(b"=", 1)
            name = key.decode("utf-8", "replace")
            if name in LAUNCHER_ENV_KEYS:
                found[name] = value.decode("utf-8", "replace")
        for key, value in found.items():
            if value:
                base[key] = value
        break
    try:
        pw = pwd.getpwuid(os.getuid())
        base.setdefault("HOME", pw.pw_dir)
        base.setdefault("USER", pw.pw_name)
        base.setdefault("LOGNAME", pw.pw_name)
    except KeyError:
        base.setdefault("HOME", str(_home(base)))
    runtime = base.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    if Path(runtime).is_dir():
        base.setdefault("XDG_RUNTIME_DIR", runtime)
        bus = Path(runtime) / "bus"
        if bus.exists():
            base.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path={bus}")
    base["PATH"] = base.get("PATH") or "/usr/local/bin:/usr/bin:/bin"
    return base


def _steam_command(steam_root: Optional[Path], env: dict[str, str]) -> tuple[str, list[str], str]:
    """Return (kind, command, label) for the Steam client."""
    flatpak = bool(
        steam_root
        and ".var/app/com.valvesoftware.Steam" in str(steam_root)
    )
    if flatpak:
        flatpak_bin = shutil.which("flatpak", path=env.get("PATH")) or "/usr/bin/flatpak"
        return "flatpak", flatpak_bin, "flatpak"
    steam_bin = shutil.which("steam", path=env.get("PATH")) or (
        "/usr/bin/steam" if Path("/usr/bin/steam").is_file() else ""
    )
    if not steam_bin:
        return "", "", ""
    return "steam", steam_bin, steam_bin


def _scoped_start_command(command: str, env: dict[str, str]) -> Optional[list[str]]:
    """Run Steam in its own user scope so portals see it as Steam and it survives plugin restarts."""
    runtime = env.get("XDG_RUNTIME_DIR") or ""
    if not runtime or not env.get("DBUS_SESSION_BUS_ADDRESS"):
        return None
    if not (Path(runtime) / "systemd" / "private").exists():
        return None
    systemd_run = shutil.which("systemd-run", path=env.get("PATH"))
    if not systemd_run:
        return None
    unit = f"app-steam-{os.getpid()}-{time.time_ns():x}.scope"
    return [systemd_run, "--user", "--scope", "--quiet", "--collect", f"--unit={unit}", command]


def _spawn_detached(command: list[str], env: dict[str, str]) -> None:
    try:
        subprocess.Popen(
            command,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            close_fds=True,
        )
    except OSError as exc:
        raise SteamError(f"Could not run {' '.join(command)}: {exc}") from exc


def _wait_for(predicate, timeout: float, interval: float = 0.25) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return bool(predicate())


def restart_steam(
    *,
    env: Optional[dict[str, str]] = None,
    steam_root: Optional[Path] = None,
    timeout: float = 180.0,
    settle: float = 2.0,
) -> dict:
    """Close Steam if needed, then start it again so new shortcuts are loaded.

    Tracks the Steam processes that existed before shutdown instead of waiting
    until no process named Steam exists. This avoids false failures when a
    helper lingers or Steam is already restarted by the session while we wait.
    """
    env = _steam_env(env)
    kind, command, _label = _steam_command(steam_root, env)
    if not command:
        raise SteamError("Steam is not installed or could not be found.")
    old_pids = _steam_pids()
    was_running = bool(old_pids)
    if was_running:
        if kind == "flatpak":
            shutdown = [command, "run", "com.valvesoftware.Steam", "-shutdown"]
        else:
            shutdown = [command, "-shutdown"]
        _spawn_detached(shutdown, env)
        if timeout <= 0:
            gone = not _alive_pids(old_pids)
        else:
            gone = _wait_for(lambda: not _alive_pids(old_pids), timeout)
        if not gone:
            raise SteamError(
                "Steam is still shutting down. Wait a moment and try again, or restart Steam yourself. "
                "The shortcut is already saved."
            )
        if settle > 0:
            time.sleep(settle)
    current_pids = _steam_pids()
    if current_pids:
        return {
            "was_running": was_running,
            "stopped": was_running,
            "already_restarted": was_running,
            "already_running": True,
            "started_by_plugin": False,
            "restarted": True,
        }
    if kind == "flatpak":
        start = [command, "run", "com.valvesoftware.Steam"]
    else:
        start = [command]
    scoped = _scoped_start_command(command, env) if kind == "steam" else None
    if scoped:
        _spawn_detached(scoped, env)
        if not _wait_for(lambda: bool(_steam_pids()), min(timeout, 15.0)):
            # The user manager may be unavailable or refuse a scope; fall back to a plain start.
            _spawn_detached(start, env)
    else:
        _spawn_detached(start, env)
    if not _wait_for(lambda: bool(_steam_pids()), timeout):
        raise SteamError(
            "Steam did not start again. The shortcut is already saved; start Steam yourself and try again."
        )
    return {
        "was_running": was_running,
        "stopped": was_running,
        "already_restarted": False,
        "already_running": False,
        "started_by_plugin": True,
        "restarted": True,
    }


def add_game_to_steam(
    recomp_id: str,
    entry: dict,
    *,
    env: Optional[dict[str, str]] = None,
    data_dir: Optional[Path] = None,
    steam_root: Optional[Path] = None,
    restart: bool = True,
    catalog_entry: Optional[dict] = None,
    http=None,
    asset_cache_dir: Optional[Path] = None,
    shortcut_id: Optional[str] = None,
    game_name: Optional[str] = None,
) -> dict[str, Any]:
    """Add one installed recomp (or one game of a pack) to Steam's Non-Steam Games."""
    env = os.environ if env is None else env
    launcher = find_recomp_launcher(env, data_dir)
    if launcher is None:
        raise SteamError(
            "RecompLauncher could not be found. Open RecompLauncher once or install it in a standard location."
        )
    root = steam_root or steam_dir(env)
    if root is None:
        raise SteamError("Steam's userdata folder was not found. Sign in to Steam once on this PC first.")
    play_id = shortcut_id or recomp_id
    name = shortcut_game_name(entry, catalog_entry, game_name=game_name) or play_id
    launch_parts = list(launcher.prefix_args) + ["--play", play_id]
    launch = " ".join(_quote_arg(part) for part in launch_parts)
    exe_str = str(launcher.path)
    start_dir = str(launcher.path.parent)
    art_errors: list[str] = []
    art: dict[str, Path] = {}
    if asset_cache_dir is not None:
        for slot, url in steam_art_urls(catalog_entry).items():
            cached = _cached_steam_asset(
                http, Path(asset_cache_dir), url, errors=art_errors
            )
            if cached is not None:
                art[slot] = cached
    icon = str(art.get("icon")) if art.get("icon") is not None else _icon_for(entry)
    app_id = steam_app_id(f'"{exe_str}"', name)
    _write_shortcut_grid_art(root, app_id, art)
    accounts, app_id = write_shortcuts(
        root,
        recomp_id=play_id,
        name=name,
        exe=exe_str,
        start_dir=start_dir,
        launch=launch,
        icon=icon,
    )
    restart_info: dict[str, Any] = {}
    restart_error: Optional[str] = None
    if restart:
        try:
            restart_info = restart_steam(env=env, steam_root=root)
        except SteamError as exc:
            restart_error = str(exc)
    result: dict[str, Any] = {
        "accounts": accounts,
        "app_id": app_id,
        "shortcut_id": play_id,
        "name": name,
        "exe": exe_str,
        "launch": launch,
        "art": sorted(art),
        "restarted": bool(restart_info.get("restarted", True)) if isinstance(restart_info, dict) and restart_info else False,
    }
    if art_errors:
        result["art_errors"] = art_errors
    if restart_error:
        result["restart_error"] = restart_error
    return result


def remove_game_from_steam(
    recomp_id: str,
    *,
    env: Optional[dict[str, str]] = None,
    data_dir: Optional[Path] = None,
    steam_root: Optional[Path] = None,
    restart: bool = True,
    extra_ids: Optional[set[str]] = None,
) -> dict[str, Any]:
    """Remove one recomp's Steam shortcuts and restart Steam if one was removed."""
    env = os.environ if env is None else env
    root = steam_root or steam_dir(env)
    if root is None:
        return {"accounts": 0, "removed": 0, "restarted": False, "errors": []}
    result = remove_shortcuts(root, recomp_id, data_dir=data_dir, extra_ids=extra_ids)
    result["restarted"] = False
    if result["removed"] > 0 and restart and steam_running(env):
        try:
            info = restart_steam(env=env, steam_root=root)
            result["restarted"] = bool(info.get("restarted", True))
        except SteamError as exc:
            result["restart_error"] = str(exc)
    return result
