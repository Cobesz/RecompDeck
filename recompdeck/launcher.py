"""Install, locate and open the RecompLauncher desktop app."""

from __future__ import annotations

import os
import pwd
import re
import shutil
import signal
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import urlparse

from .errors import LauncherNotFound, NetworkError, RecompDeckError

LAUNCHER_REPO = "elripalda/RecompLauncher"
LAUNCHER_VERSION_PATH = "/launcher/version.json"
LAUNCHER_APPIMAGE_NAME = "RecompLauncher.AppImage"


@dataclass
class LauncherCommand:
    path: Path
    prefix_args: list[str]
    kind: str


def _home(env: Optional[dict[str, str]] = None) -> Path:
    env = os.environ if env is None else env
    if env.get("HOME"):
        return Path(env["HOME"])
    try:
        return Path(pwd.getpwuid(os.getuid()).pw_dir)
    except KeyError:
        return Path.home()


def _path_is_launcher(path: Path) -> bool:
    if not path.is_file():
        return False
    low = path.name.lower()
    if "recomplauncher" in low or "recomp-launcher" in low:
        return path.suffix.lower() == ".appimage" or os.access(path, os.X_OK)
    return False


def _flatpak_command(env: dict[str, str], home: Path) -> Optional[LauncherCommand]:
    flatpak = shutil.which("flatpak", path=env.get("PATH")) or (
        "/usr/bin/flatpak" if Path("/usr/bin/flatpak").is_file() else None
    )
    if not flatpak:
        return None
    app_dirs = (
        home / ".local" / "share" / "flatpak" / "app" / "com.recomplauncher.RecompLauncher",
        Path("/var/lib/flatpak/app/com.recomplauncher.RecompLauncher"),
    )
    if any(path.is_dir() for path in app_dirs):
        return LauncherCommand(Path(flatpak), ["run", "com.recomplauncher.RecompLauncher"], "flatpak")
    return None


def find_recomp_launcher(
    env: Optional[dict[str, str]] = None,
    data_dir: Optional[Path] = None,
) -> Optional[LauncherCommand]:
    env = os.environ if env is None else env
    home = _home(env)
    override = str(env.get("RECOMPDECK_RECOMPLAUNCHER_PATH") or "").strip()
    if override:
        path = Path(override).expanduser()
        if path.is_file():
            kind = "flatpak" if path.name == "flatpak" else "appimage" if path.suffix.lower() == ".appimage" else "binary"
            return LauncherCommand(path, ["run", "com.recomplauncher.RecompLauncher"] if kind == "flatpak" else [], kind)

    if data_dir and ".var/app/com.recomplauncher.RecompLauncher" in str(data_dir):
        flatpak = _flatpak_command(env, home)
        if flatpak:
            return flatpak

    # A running RecompLauncher exposes its original AppImage path in APPIMAGE.
    # Only match a process owned by the same HOME so isolated/test homes do not
    # pick up the desktop user's running launcher.
    expected_home = _home(env)
    try:
        expected_home_resolved = expected_home.resolve()
    except OSError:
        expected_home_resolved = expected_home
    proc = Path("/proc")
    try:
        for entry in proc.iterdir():
            if not entry.name.isdigit():
                continue
            try:
                raw = (entry / "environ").read_bytes()
            except OSError:
                continue
            appimage = ""
            proc_home = ""
            for item in raw.split(b"\0"):
                if item.startswith(b"APPIMAGE="):
                    appimage = item[len(b"APPIMAGE=") :].decode("utf-8", "replace").strip()
                elif item.startswith(b"HOME="):
                    proc_home = item[len(b"HOME=") :].decode("utf-8", "replace").strip()
            if not appimage:
                continue
            if proc_home:
                try:
                    if Path(proc_home).resolve() != expected_home_resolved:
                        continue
                except OSError:
                    continue
            path = Path(appimage)
            if _path_is_launcher(path):
                return LauncherCommand(path, [], "appimage" if path.suffix.lower() == ".appimage" else "binary")
    except OSError:
        pass

    flatpak = _flatpak_command(env, home)
    if flatpak:
        return flatpak

    directories = [
        home / "Applications",
        home / "Downloads",
        home / "Desktop",
        home / "bin",
        home / ".local" / "bin",
        Path("/opt"),
        Path("/usr/local/bin"),
        Path("/usr/bin"),
    ]
    found: list[Path] = []
    for directory in directories:
        try:
            items = list(directory.iterdir())
        except OSError:
            continue
        for path in items:
            if _path_is_launcher(path):
                found.append(path)
    if not found:
        return None

    def rank(path: Path) -> tuple:
        low = path.name.lower()
        return (
            0 if low == "recomplauncher.appimage" else 1,
            0 if path.suffix.lower() == ".appimage" else 1,
            len(str(path)),
            str(path).lower(),
        )

    found.sort(key=rank)
    chosen = found[0]
    return LauncherCommand(chosen, [], "appimage" if chosen.suffix.lower() == ".appimage" else "binary")


def _valid_sha256(value: object) -> Optional[str]:
    if not isinstance(value, str):
        return None
    text = value.strip().lower()
    if len(text) == 64 and all(c in "0123456789abcdef" for c in text):
        return text
    return None


def launcher_release_info(http, api_base: str) -> dict:
    """Read the official Linux AppImage URL and SHA-256 from the launcher feed."""
    url = api_base.rstrip("/") + LAUNCHER_VERSION_PATH
    data = http.request_json(url)
    if not isinstance(data, dict):
        raise NetworkError("RecompLauncher's release feed has an unexpected format.")
    linux = data.get("linux")
    if not isinstance(linux, dict):
        raise NetworkError("RecompLauncher has no Linux build in its release feed.")
    download_url = str(linux.get("url") or "").strip()
    sha256 = _valid_sha256(linux.get("sha256"))
    version = str(linux.get("version") or data.get("version") or "").strip()
    size_value = linux.get("size")
    size = int(size_value) if isinstance(size_value, int) and size_value >= 0 else 0
    parsed = urlparse(download_url)
    loopback = parsed.hostname in ("localhost", "127.0.0.1", "::1")
    if not download_url or not (
        parsed.scheme == "https" or (parsed.scheme == "http" and loopback)
    ):
        raise NetworkError("RecompLauncher's Linux download URL is missing or not HTTPS.")
    if not sha256:
        raise NetworkError("RecompLauncher's Linux download has no valid SHA-256 checksum.")
    if not version:
        raise NetworkError("RecompLauncher's release feed has no version.")
    return {"url": download_url, "sha256": sha256, "version": version, "size": size}


def install_launcher(
    http,
    env: Optional[dict[str, str]],
    info: dict,
    *,
    progress: Optional[Callable[[int, int], None]] = None,
    cancel=None,
) -> dict:
    """Download the official Linux AppImage into ~/Applications without root."""
    home = _home(env)
    target = home / "Applications" / LAUNCHER_APPIMAGE_NAME
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise RecompDeckError(f"Could not create {target.parent}: {exc}") from exc
    try:
        sha256, size = http.download(
            str(info["url"]),
            target,
            repo=LAUNCHER_REPO,
            expected_sha256=str(info["sha256"]),
            expected_size=int(info.get("size") or 0),
            progress=progress,
            cancel=cancel,
        )
        os.chmod(target, 0o755)
    except NetworkError:
        raise
    except OSError as exc:
        raise RecompDeckError(f"Could not install RecompLauncher: {exc}") from exc
    return {
        "path": str(target),
        "version": str(info["version"]),
        "sha256": sha256,
        "size": int(size),
    }


def session_env(env: Optional[dict[str, str]] = None) -> dict[str, str]:
    """Complete the desktop-session variables Decky's service environment lacks.

    Decky runs the plugin from a systemd service whose environment usually has no
    DISPLAY, WAYLAND_DISPLAY, XDG_RUNTIME_DIR or D-Bus address. GUI apps such as
    RecompLauncher's GTK/Tauri window and RetroDECK need those to connect to the
    active desktop or Steam Game Mode session.
    """
    out = dict(os.environ if env is None else env)
    uid = os.getuid()
    try:
        account = pwd.getpwuid(uid)
    except KeyError:
        account = None
    if not out.get("HOME") and account is not None:
        out["HOME"] = account.pw_dir
    if not out.get("USER") and account is not None:
        out["USER"] = account.pw_name
    if not out.get("LOGNAME") and out.get("USER"):
        out["LOGNAME"] = out["USER"]
    if not out.get("PATH"):
        out["PATH"] = "/usr/local/bin:/usr/bin:/bin"
    runtime = Path(out.get("XDG_RUNTIME_DIR") or f"/run/user/{uid}")
    if runtime.is_dir():
        out["XDG_RUNTIME_DIR"] = str(runtime)
    bus = runtime / "bus"
    if not out.get("DBUS_SESSION_BUS_ADDRESS") and bus.exists():
        out["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={bus}"
    if not out.get("WAYLAND_DISPLAY"):
        for pattern in ("wayland-*", "gamescope-*"):
            try:
                candidates = sorted(runtime.glob(pattern))
            except OSError:
                candidates = []
            for candidate in candidates:
                if candidate.name.endswith(".lock"):
                    continue
                try:
                    is_socket = candidate.is_socket()
                except OSError:
                    is_socket = False
                if is_socket:
                    out["WAYLAND_DISPLAY"] = candidate.name
                    break
            if out.get("WAYLAND_DISPLAY"):
                break
    if not out.get("DISPLAY"):
        x11 = Path("/tmp/.X11-unix")
        try:
            sockets = sorted(x11.glob("X*"))
        except OSError:
            sockets = []
        out["DISPLAY"] = f":{sockets[0].name[1:]}" if sockets else ":0"
    if not out.get("XDG_SESSION_TYPE"):
        out["XDG_SESSION_TYPE"] = "wayland" if out.get("WAYLAND_DISPLAY") else "x11"
    if not out.get("XAUTHORITY"):
        try:
            candidates = sorted(runtime.glob("xauth_*"))
        except OSError:
            candidates = []
        for candidate in candidates:
            if candidate.is_file():
                out["XAUTHORITY"] = str(candidate)
                break
    if not out.get("XAUTHORITY") and out.get("HOME"):
        xauthority = Path(out["HOME"]) / ".Xauthority"
        if xauthority.is_file():
            out["XAUTHORITY"] = str(xauthority)
    return out


def _check_started(process: subprocess.Popen, label: str) -> None:
    """Surface an immediate display/GTK crash instead of claiming success."""
    time.sleep(0.4)
    code = process.poll()
    if isinstance(code, int) and code != 0:
        raise RecompDeckError(
            f"{label} closed immediately after starting (exit code {code}). "
            "Make sure a desktop or Game Mode session is available."
        )


def open_launcher(env: Optional[dict[str, str]], data_dir: Optional[Path] = None) -> dict:
    """Start the installed RecompLauncher so the player can finish its onboarding."""
    base_env = dict(os.environ if env is None else env)
    command = find_recomp_launcher(base_env, data_dir)
    if command is None:
        raise LauncherNotFound("RecompLauncher is not installed.")
    argv = [str(command.path), *command.prefix_args]
    try:
        process = subprocess.Popen(
            argv,
            env=session_env(base_env),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            close_fds=True,
        )
    except OSError as exc:
        raise RecompDeckError(f"Could not open RecompLauncher: {exc}") from exc
    _check_started(process, "RecompLauncher")
    pid = getattr(process, "pid", None)
    return {
        "launched": True,
        "path": str(command.path),
        "kind": command.kind,
        "pid": pid if isinstance(pid, int) and pid > 1 else None,
    }


def close_launcher(pid: Optional[int]) -> bool:
    """Ask a RecompLauncher process we started to close after onboarding."""
    if not isinstance(pid, int) or pid <= 1:
        return False
    try:
        os.killpg(pid, signal.SIGTERM)
    except ProcessLookupError:
        return True
    except OSError:
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            return True
        except OSError:
            return False
    return True


def open_folder(path: Path, env: Optional[dict[str, str]] = None) -> dict:
    """Create the folder if needed and open it in the desktop file manager."""
    base_env = dict(os.environ if env is None else env)
    target = Path(path).expanduser()
    try:
        target.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise RecompDeckError(f"Could not create the ROM folder: {exc}") from exc
    if not target.is_dir():
        raise RecompDeckError(f"ROM folder is not a directory: {target}")
    opener = None
    for name in ("dolphin", "nautilus", "nemo", "thunar", "pcmanfm", "caja"):
        found = shutil.which(name, path=base_env.get("PATH"))
        if found:
            opener = found
            break
    if not opener:
        opener = shutil.which("xdg-open", path=base_env.get("PATH")) or (
            "/usr/bin/xdg-open" if Path("/usr/bin/xdg-open").is_file() else None
        )
    if not opener:
        raise RecompDeckError("No file manager or xdg-open was found.")
    child_env = session_env(base_env)
    # The Decky plugin runtime injects library/Qt paths for its own interpreter;
    # those must not leak into desktop file-manager processes.
    for key in list(child_env):
        if key.startswith(("LD_", "PYTHON", "QT_", "GIO_", "GTK_")) or key in (
            "GI_TYPELIB_PATH",
            "GSETTINGS_SCHEMA_DIR",
        ):
            child_env.pop(key, None)
    child_env["PATH"] = "/usr/local/bin:/usr/bin:/bin"
    opener_name = Path(opener).name.lower()
    if opener_name == "dolphin" and child_env.get("DISPLAY"):
        # XWayland makes it possible to raise Dolphin above fullscreen Steam.
        child_env.setdefault("QT_QPA_PLATFORM", "xcb")
    try:
        process = subprocess.Popen(
            [opener, str(target)],
            env=child_env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            close_fds=True,
        )
    except OSError as exc:
        raise RecompDeckError(f"Could not open the ROM folder: {exc}") from exc
    _check_started(process, "File manager")
    _activate_file_manager(opener_name, child_env)
    return {"opened": True, "path": str(target)}


def _activate_file_manager(app: str, env: dict[str, str]) -> None:
    """Bring the opened file manager window to the front when a WM helper exists."""
    classes = {
        "dolphin": "dolphin",
        "nautilus": "org.gnome.Nautilus",
        "nemo": "nemo",
        "thunar": "thunar",
        "pcmanfm": "pcmanfm",
        "caja": "caja",
    }
    window_class = classes.get(app)
    if not window_class or not env.get("DISPLAY"):
        return
    wmctrl = shutil.which("wmctrl", path=env.get("PATH"))
    if not wmctrl:
        return
    for _ in range(5):
        try:
            result = subprocess.run(
                [wmctrl, "-x", "-a", window_class],
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=1,
            )
        except (OSError, subprocess.TimeoutExpired):
            return
        if result.returncode == 0:
            return
        time.sleep(0.15)
