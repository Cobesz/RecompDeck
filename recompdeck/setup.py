"""Run a recomp's `prepare` step safely, with progress, logging and cancellation."""

from __future__ import annotations

import os
import pwd
import queue
import re
import shutil
import signal
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from . import __version__
from .errors import Cancelled, SetupError, UnsupportedProfile
from .manifest import (
    PrepareSpec,
    Profile,
    done_paths,
    expand_args,
    expand_env,
    fill_text,
    option_args,
    program_path,
)
from .util import inside, remove_path

ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
SAFE_ENV_KEYS = {
    "PATH", "HOME", "USER", "LOGNAME", "SHELL", "LANG", "LC_ALL", "LC_CTYPE", "LANGUAGE",
    "TZ", "DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "XDG_RUNTIME_DIR", "XDG_DATA_HOME",
    "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME", "DBUS_SESSION_BUS_ADDRESS",
    "PULSE_SERVER", "PIPEWIRE_RUNTIME_DIR", "SSL_CERT_FILE", "SSL_CERT_DIR", "HTTP_PROXY",
    "HTTPS_PROXY", "NO_PROXY", "http_proxy", "https_proxy", "no_proxy", "STEAM_COMPAT_DATA_PATH",
    "STEAM_COMPAT_CLIENT_INSTALL_PATH", "SteamOS", "SteamDeck", "CHASSIS",
}
APPIMAGE_LIB_DIRS = ("lib", "lib64", "usr/lib", "usr/lib64", "usr/lib/x86_64-linux-gnu")
KEEP_LOG_TAIL = 40


@dataclass
class SetupResult:
    exit_code: int
    log_file: Path
    skipped: bool = False
    message: str = ""


class _LineCollector:
    def __init__(self, log_file: Path, on_progress: Optional[Callable[[float, str], None]], on_log: Optional[Callable[[str], None]]):
        self.lines: list[str] = []
        self.last_said: list[str] = []
        self.progress = 0.0
        self.wrong_input: Optional[tuple[str, str]] = None
        self.last_output = time.monotonic()
        self._lock = threading.Lock()
        self._log = open(log_file, "a", encoding="utf-8", errors="replace")
        self._on_progress = on_progress
        self._on_log = on_log

    def close(self) -> None:
        with self._lock:
            self._log.close()

    def write(self, raw: str) -> None:
        line = ANSI_RE.sub("", raw.rstrip("\r\n"))
        with self._lock:
            self._log.write(raw if raw.endswith("\n") else raw + "\n")
            self._log.flush()
            self.last_output = time.monotonic()
            if line.strip():
                self.lines.append(line)
                if len(self.lines) > KEEP_LOG_TAIL:
                    del self.lines[: -KEEP_LOG_TAIL]
                self.last_said.append(line)
                if len(self.last_said) > 12:
                    del self.last_said[: -12]
                parts = line.split(" ", 2)
                if parts[0] == "progress" and len(parts) >= 2:
                    try:
                        self.progress = max(0.0, min(1.0, float(parts[1])))
                    except ValueError:
                        pass
                    if self._on_progress:
                        self._on_progress(self.progress, parts[2].strip() if len(parts) > 2 else "")
                elif parts[0] == "wrong-input" and len(parts) >= 3:
                    self.wrong_input = (parts[1].strip(), parts[2].strip())
        if self._on_log:
            self._on_log(line)

    def tail(self, n: int = 8) -> str:
        with self._lock:
            return " | ".join(self.lines[-n:])


def _pump(stream, collector: _LineCollector) -> None:
    try:
        for raw in iter(stream.readline, ""):
            collector.write(raw)
    except (OSError, ValueError):
        pass
    finally:
        try:
            stream.close()
        except OSError:
            pass


def _safe_env(install: Path, owner_uid: Optional[int]) -> dict[str, str]:
    env: dict[str, str] = {}
    for key, value in os.environ.items():
        if key in SAFE_ENV_KEYS:
            env[key] = value
    if owner_uid is not None and os.geteuid() == 0:
        try:
            pw = pwd.getpwuid(owner_uid)
            env["HOME"] = pw.pw_dir
            env["USER"] = pw.pw_name
            env["LOGNAME"] = pw.pw_name
        except KeyError:
            pass
    env.setdefault("HOME", os.path.expanduser("~"))
    env.setdefault("LANG", "C.UTF-8")
    env["PATH"] = env.get("PATH") or "/usr/local/bin:/usr/bin:/bin"
    env["RECOMPLAUNCHER"] = "1"
    env["RECOMPLAUNCHER_VERSION"] = __version__
    env["RECOMPLAUNCHER_DATA"] = str(install / "recompdata")
    for key in list(env):
        if key.startswith("DECKY_") or key in ("RECOMPLAUNCHER_TEST_CONTROL", "RECOMPLAUNCHER_TEST_CONTROL_PORT"):
            env.pop(key, None)
    return env


def _appimage_env(exe: Path, install: Path, env: dict[str, str]) -> dict[str, str]:
    if exe.suffix.lower() == ".exe":
        return {}
    root: Optional[Path] = None
    if exe.name == "AppRun":
        root = exe.parent
    else:
        cur = exe.parent
        try:
            install_real = install.resolve()
            while cur == install_real or inside(cur, install_real):
                if (cur / "AppRun").is_file():
                    root = cur
                    break
                if cur.parent == cur:
                    break
                cur = cur.parent
        except OSError:
            root = None
    if root is None:
        return {}
    out = {"APPDIR": str(root), "OWD": str(exe.parent)}
    if exe.name == "AppRun":
        out["ARGV0"] = str(exe)
    else:
        libs = [str(root / d) for d in APPIMAGE_LIB_DIRS if (root / d).is_dir()]
        if libs:
            existing = env.get("LD_LIBRARY_PATH", "")
            if existing:
                libs.append(existing)
            out["LD_LIBRARY_PATH"] = os.pathsep.join(libs)
    return out


def _group_alive(pgid: int) -> bool:
    try:
        os.killpg(pgid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _kill_group(proc: subprocess.Popen) -> None:
    if proc.poll() is not None and not _group_alive(proc.pid):
        return
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        pass
    deadline = time.monotonic() + 2.5
    while time.monotonic() < deadline:
        if proc.poll() is not None and not _group_alive(proc.pid):
            return
        time.sleep(0.05)
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
    try:
        proc.wait(timeout=2)
    except (subprocess.TimeoutExpired, OSError):
        pass


def run_prepare(
    profile: Profile,
    install: Path,
    *,
    game_path: Optional[Path] = None,
    input_paths: Optional[dict[str, Path]] = None,
    prepare_opts: Optional[dict[str, bool]] = None,
    cancel_event: Optional[threading.Event] = None,
    log_file: Optional[Path] = None,
    on_progress: Optional[Callable[[float, str], None]] = None,
    on_log: Optional[Callable[[str], None]] = None,
    os_name: str = "linux",
) -> SetupResult:
    prepare = profile.prepare
    if prepare is None:
        return SetupResult(exit_code=0, log_file=log_file or Path(os.devnull), skipped=True)
    install = Path(install)
    exe = program_path(install, prepare.program)
    if exe is None:
        raise SetupError("The setup program for this recomp is missing from the install folder.")
    if exe.suffix.lower() == ".appimage":
        raise SetupError("An AppImage setup step is not executed directly; the AppImage must be unpacked first.")
    if cancel_event is not None and cancel_event.is_set():
        raise Cancelled("Setup cancelled.")
    owner_uid: Optional[int] = None
    owner_gid: Optional[int] = None
    try:
        st = install.stat()
        owner_uid, owner_gid = st.st_uid, st.st_gid
    except OSError:
        pass
    install.mkdir(parents=True, exist_ok=True)
    data_dir = install / "recompdata"
    data_existed = data_dir.exists()
    data_dir.mkdir(parents=True, exist_ok=True)
    temp_dir = install.parent / f".recompdeck-tmp-{uuid.uuid4().hex[:10]}"
    temp_dir.mkdir(parents=True, exist_ok=True)
    if os.geteuid() == 0 and owner_uid not in (None, 0):
        try:
            if not data_existed:
                os.chown(data_dir, owner_uid, owner_gid if owner_gid is not None else -1)
            os.chown(temp_dir, owner_uid, owner_gid if owner_gid is not None else -1)
            os.chmod(temp_dir, 0o700)
        except OSError:
            pass
    if log_file is None:
        log_file = temp_dir / "setup.log"
    else:
        log_file = Path(log_file)
        log_file.parent.mkdir(parents=True, exist_ok=True)
    env = _safe_env(install, owner_uid)
    env.update(_appimage_env(exe, install, env))
    inputs = {k: Path(v) for k, v in (input_paths or {}).items() if Path(v).exists()}
    main_id = profile.main_input().id if profile.main_input() else "game"
    game = Path(game_path) if game_path and Path(game_path).exists() else inputs.get(main_id)
    if game is not None:
        inputs.setdefault(main_id, game)
    args = expand_args(prepare.args, install=install, game=game, inputs=inputs, env=env)
    opts = prepare_opts if isinstance(prepare_opts, dict) else {}
    args.extend(option_args(prepare, opts, os_name=os_name))
    env.update(expand_env(prepare.env, install=install, game=game, inputs=inputs, env=env))
    env["TMPDIR"] = str(temp_dir)
    env["TMP"] = str(temp_dir)
    env["TEMP"] = str(temp_dir)
    cwd = exe.parent if exe.parent.is_dir() else install
    run_kwargs: dict = {}
    if os.geteuid() == 0 and owner_uid not in (None, 0):
        run_kwargs["user"] = owner_uid
        if owner_gid is not None:
            run_kwargs["group"] = owner_gid
        run_kwargs["extra_groups"] = []
    done_before: dict[Path, tuple[int, int]] = {}
    for dp in done_paths(prepare, install, env):
        try:
            st = dp.stat()
            done_before[dp] = (st.st_mtime_ns, st.st_size)
        except OSError:
            pass
    started_ns = time.time_ns()
    collector = _LineCollector(log_file, on_progress, on_log)
    proc: Optional[subprocess.Popen] = None
    try:
        try:
            proc = subprocess.Popen(
                [str(exe), *args],
                cwd=str(cwd),
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                start_new_session=True,
                **run_kwargs,
            )
        except OSError as exc:
            raise SetupError(f"The setup program could not start: {exc}") from exc
        threads = []
        for stream in (proc.stdout, proc.stderr):
            if stream is not None:
                t = threading.Thread(target=_pump, args=(stream, collector), daemon=True)
                t.start()
                threads.append(t)
        handoff = False
        handoff_started = 0.0
        while True:
            if cancel_event is not None and cancel_event.is_set():
                _kill_group(proc)
                raise Cancelled("Setup cancelled.")
            rc = proc.poll()
            if rc is not None:
                if rc == 0 and prepare.done:
                    missing = [p for p in done_paths(prepare, install, env) if not p.exists()]
                    if missing:
                        # The setup program may have handed a build to a child process.
                        if not handoff:
                            handoff = True
                            handoff_started = time.monotonic()
                        if _group_alive(proc.pid) and time.monotonic() - handoff_started < 3600:
                            if time.monotonic() - collector.last_output > 45:
                                _kill_group(proc)
                                raise SetupError("The setup step stopped building and made no further progress.")
                            time.sleep(0.15)
                            continue
                        raise SetupError(
                            "The setup step finished, but the expected files are missing: "
                            + ", ".join(str(p) for p in missing)
                        )
                for t in threads:
                    t.join(timeout=2)
                break
            if time.monotonic() - collector.last_output > 900 and not prepare.done:
                # Long builds can be quiet; only stop when the caller cancels.
                pass
            time.sleep(0.1)
        rc = proc.returncode if proc.returncode is not None else -1
        if rc != 0:
            said = collector.tail()
            wrong = ""
            if collector.wrong_input:
                wrong = f" ({collector.wrong_input[0]}: {collector.wrong_input[1]})"
            raise SetupError(
                f"The setup step failed with exit code {rc}{wrong}."
                + (f" Last output: {said}" if said else "")
            )
        if prepare.done:
            for dp in done_paths(prepare, install, env):
                if not dp.exists():
                    raise SetupError(f"The setup step finished, but {dp} is missing.")
                prev = done_before.get(dp)
                try:
                    st = dp.stat()
                except OSError:
                    raise SetupError(f"The setup step finished, but {dp} is missing.")
                if prev is not None and (st.st_mtime_ns, st.st_size) == prev:
                    raise SetupError(
                        f"The setup step did not rewrite {dp}; the build did not complete."
                    )
        return SetupResult(exit_code=0, log_file=log_file, message="Setup complete.")
    finally:
        if proc is not None and proc.poll() is None:
            _kill_group(proc)
        collector.close()
        remove_path(temp_dir)
