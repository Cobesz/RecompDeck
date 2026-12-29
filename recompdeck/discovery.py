"""Find the installed RecompLauncher's data folder and whether it is running."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping, Optional

from .util import _proc_entries, process_running_named


@dataclass
class LauncherDiscovery:
    found: bool
    data_dir: Optional[Path]
    library_path: Optional[Path]
    source: str = ""
    candidates: list[dict] = field(default_factory=list)
    launcher_running: bool = False
    error: Optional[str] = None


def _home(env: Mapping[str, str], home: Optional[Path]) -> Path:
    if home is not None:
        return Path(home)
    return Path(env.get("HOME") or os.path.expanduser("~"))


def _portable_from_processes() -> list[Path]:
    found: list[Path] = []
    own = os.getpid()
    for pid, exe, _args in _proc_entries():
        if pid == own or exe is None:
            continue
        if "recomplauncher" not in exe.name.lower():
            continue
        folder = exe.parent
        if (folder / "portable").is_file() or (folder / "portable.txt").is_file():
            data = folder / "data"
            if data not in found:
                found.append(data)
    return found


def candidate_data_dirs(
    *,
    settings_override: str = "",
    env: Optional[Mapping[str, str]] = None,
    home: Optional[Path] = None,
) -> list[tuple[Path, str]]:
    env = dict(os.environ if env is None else env)
    h = _home(env, home)
    out: list[tuple[Path, str]] = []

    def add(path: Path, source: str) -> None:
        try:
            normalized = path.expanduser()
        except RuntimeError:
            return
        if all(normalized != p for p, _ in out):
            out.append((normalized, source))

    if settings_override.strip():
        add(Path(settings_override.strip()), "setting")
    if env.get("RECOMPDECK_DATA_DIR", "").strip():
        add(Path(env["RECOMPDECK_DATA_DIR"].strip()), "environment")
    for portable in _portable_from_processes():
        add(portable, "portable")
    xdg_data = env.get("XDG_DATA_HOME", "").strip()
    if xdg_data:
        add(Path(xdg_data) / "com.recomplauncher.app", "XDG_DATA_HOME")
    add(h / ".local" / "share" / "com.recomplauncher.app", "default")
    add(
        h / ".var" / "app" / "com.recomplauncher.RecompLauncher" / "data" / "com.recomplauncher.app",
        "flatpak",
    )
    return out


def launcher_is_running() -> bool:
    return process_running_named("recomplauncher")


def discover(
    *,
    settings_override: str = "",
    env: Optional[Mapping[str, str]] = None,
    home: Optional[Path] = None,
    running_check=launcher_is_running,
) -> LauncherDiscovery:
    candidates = candidate_data_dirs(settings_override=settings_override, env=env, home=home)
    described: list[dict] = []
    chosen: Optional[tuple[Path, str]] = None
    for path, source in candidates:
        library = path / "library.json"
        exists = path.is_dir()
        has_library = library.is_file()
        described.append(
            {
                "path": str(path),
                "source": source,
                "exists": exists,
                "has_library": has_library,
            }
        )
        if chosen is None and has_library:
            chosen = (path, source)
    try:
        running = bool(running_check())
    except Exception:
        running = False
    if chosen is None:
        return LauncherDiscovery(
            found=False,
            data_dir=None,
            library_path=None,
            candidates=described,
            launcher_running=running,
            error="No RecompLauncher data folder with library.json found.",
        )
    path, source = chosen
    return LauncherDiscovery(
        found=True,
        data_dir=path,
        library_path=path / "library.json",
        source=source,
        candidates=described,
        launcher_running=running,
    )
