"""Small shared helpers: atomic files, hashing, versions and process checks."""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
import re
import shutil
import threading
import time
from pathlib import Path
from typing import Any, Callable, Iterator, Optional


def now() -> int:
    return int(time.time())


def human_size(n: int) -> str:
    value = float(max(0, int(n)))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            if unit == "B":
                return f"{int(value)} {unit}"
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} TB"


def folder_name(recomp_id: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", recomp_id).strip(".-")
    if not cleaned or cleaned in (".", ".."):
        return "recomp"
    return cleaned


def read_json(path: Path) -> Any:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def atomic_write_bytes(
    path: Path,
    data: bytes,
    *,
    mode: Optional[int] = None,
    owner: Optional[tuple[int, int]] = None,
) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.recompdeck-{os.getpid()}-{threading.get_ident()}.tmp"
    try:
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if mode is not None:
            os.chmod(tmp, mode)
        if owner is not None and hasattr(os, "chown") and os.geteuid() == 0:
            try:
                os.chown(tmp, owner[0], owner[1])
            except OSError:
                pass
        os.replace(tmp, path)
        try:
            dir_fd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
        except OSError:
            pass
    finally:
        with contextlib.suppress(FileNotFoundError):
            tmp.unlink()


def atomic_write_json(
    path: Path,
    obj: Any,
    *,
    mode: Optional[int] = None,
    owner: Optional[tuple[int, int]] = None,
) -> None:
    data = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    atomic_write_bytes(path, data, mode=mode, owner=owner)


def sha256_file(
    path: Path,
    *,
    progress: Optional[Callable[[int, int], None]] = None,
    cancel: Optional[threading.Event] = None,
) -> str:
    total = path.stat().st_size
    done = 0
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            if cancel is not None and cancel.is_set():
                from .errors import Cancelled

                raise Cancelled("Cancelled.")
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
            done += len(chunk)
            if progress is not None:
                progress(done, total)
    return digest.hexdigest()


def clean_sha256(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    value = value.strip().lower()
    if value.startswith("sha256:"):
        value = value[len("sha256:") :]
    if len(value) == 64 and all(c in "0123456789abcdef" for c in value):
        return value
    return ""


def _norm_tag(value: str) -> str:
    return value.strip().lstrip("vV").lstrip(".").lower()


def same_tag(a: str, b: str) -> bool:
    if not a.strip() or not b.strip():
        return False
    return _norm_tag(a) == _norm_tag(b)


def is_version_tag(tag: str) -> bool:
    t = tag.strip().lstrip("vV")
    return bool(t) and t[0].isdigit()


def version_key(value: str) -> tuple:
    """Compare version-like tags, treating a release as newer than its betas."""
    value = value.strip().lstrip("vV")
    main, _, pre = value.partition("-")
    main = main.split("+", 1)[0]
    parts: list[int] = []
    for part in main.split("."):
        digits = "".join(ch for ch in part if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    while len(parts) < 3:
        parts.append(0)
    pre_key: tuple = (1, 0) if not pre else (0, 0)
    if pre:
        tail = pre.rsplit(".", 1)[-1]
        numbers = "".join(ch for ch in tail if ch.isdigit())
        pre_key = (0, int(numbers) if numbers else 0)
    return tuple(parts[:4]) + pre_key


def version_greater(a: str, b: str) -> bool:
    return version_key(a) > version_key(b)


def inside(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except (ValueError, OSError):
        return False


def safe_relative(rel: str) -> bool:
    if not rel or rel.startswith(("/", "\\")) or "\\" in rel:
        return False
    parts = Path(rel).parts
    return all(p not in ("", ".", "..") for p in parts) and ":" not in rel


def parse_iso_time(value: Any) -> Optional[int]:
    if not isinstance(value, str) or not value:
        return None
    text = value.strip()
    try:
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        from datetime import datetime

        dt = datetime.fromisoformat(text)
        if dt.tzinfo is None:
            from datetime import timezone

            dt = dt.replace(tzinfo=timezone.utc)
        return int(dt.timestamp())
    except (ValueError, OverflowError):
        return None


def _proc_entries() -> Iterator[tuple[int, Optional[Path], list[str]]]:
    proc = Path("/proc")
    if not proc.is_dir():
        return
    for entry in proc.iterdir():
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        try:
            exe = Path(os.readlink(entry / "exe"))
        except OSError:
            exe = None
        try:
            raw = (entry / "cmdline").read_bytes()
            args = [a.decode("utf-8", "replace") for a in raw.split(b"\0") if a]
        except OSError:
            args = []
        yield pid, exe, args


def process_running_named(name_part: str, *, exclude_pid: Optional[int] = None) -> bool:
    needle = name_part.lower()
    own = os.getpid() if exclude_pid is None else exclude_pid
    for pid, exe, args in _proc_entries():
        if pid == own:
            continue
        if exe is not None and needle in exe.name.lower():
            return True
        if any(needle in Path(a).name.lower() for a in args[:1]):
            return True
    return False


def path_in_use(path: Path) -> bool:
    """Whether a process runs from inside path (or has path in its command line)."""
    target = path.resolve()
    own = os.getpid()
    target_str = str(target)
    for pid, exe, args in _proc_entries():
        if pid == own:
            continue
        if exe is not None:
            try:
                real = Path(os.path.realpath(exe))
                if real == target or target in real.parents:
                    return True
            except OSError:
                pass
        for arg in args:
            if not arg.startswith("/"):
                continue
            if arg == target_str or arg.startswith(target_str + os.sep):
                return True
        try:
            cwd = Path(os.readlink(f"/proc/{pid}/cwd"))
            if cwd == target or target in cwd.parents:
                return True
        except OSError:
            pass
    return False


@contextlib.contextmanager
def file_lock(path: Path, *, blocking: bool = False) -> Iterator[None]:
    """Advisory flock. Raises BusyError when non-blocking and already held."""
    from .errors import BusyError

    path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(path, "a+")
    try:
        flags = fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB)
        try:
            fcntl.flock(handle.fileno(), flags)
        except BlockingIOError as exc:
            raise BusyError("A job or write operation is already running.") from exc
        yield
    finally:
        with contextlib.suppress(OSError):
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        handle.close()


def copy_file(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst, follow_symlinks=False)


def remove_path(path: Path) -> None:
    if path.is_symlink() or path.is_file():
        path.unlink(missing_ok=True)
    elif path.is_dir():
        shutil.rmtree(path, ignore_errors=True)


def cleanup_dir(path: Path) -> None:
    shutil.rmtree(path, ignore_errors=True)
