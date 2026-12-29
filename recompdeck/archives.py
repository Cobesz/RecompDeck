"""Safe extraction of release archives and AppImages (read-only, never executing an AppImage)."""

from __future__ import annotations

import contextlib
import fnmatch
import json
import mmap
import os
import re
import shutil
import stat
import struct
import subprocess
import tarfile
import threading
import zipfile
from pathlib import Path
from typing import Callable, Optional

from .errors import ArchiveError, Cancelled
from .util import inside, remove_path, safe_relative

ARCHIVE_SUFFIXES = (".tar.gz", ".tgz", ".tar.xz", ".txz", ".tar.zst", ".tzst", ".zip", ".7z")
MAX_TOTAL_BYTES = 16 * 1024 * 1024 * 1024
MAX_ENTRIES = 300_000


def _check_cancel(cancel: Optional[threading.Event]) -> None:
    if cancel is not None and cancel.is_set():
        raise Cancelled("Extraction cancelled.")


def _report(progress: Optional[Callable[[int, int], None]], done: int, total: int) -> None:
    if progress is not None:
        progress(done, max(total, 1))


def _safe_rel(name: str) -> Optional[Path]:
    if not name or "\x00" in name:
        return None
    name = name.replace("\\", "/")
    while name.startswith("./"):
        name = name[2:]
    if name in ("", "."):
        return Path(".")
    if name.startswith("/") or re.match(r"^[A-Za-z]:", name):
        return None
    parts = [p for p in name.split("/") if p not in ("", ".")]
    if any(p == ".." for p in parts):
        return None
    if not parts:
        return Path(".")
    return Path(*parts)


def _link_target_ok(base: Path, link: Path, target: str) -> bool:
    if not target or target.startswith("/") or "\\" in target:
        return False
    depth = len(link.relative_to(base).parts) - 1
    for part in target.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            depth -= 1
            if depth < 0:
                return False
        else:
            depth += 1
    return True


def _validate_links(root: Path, *, remove_dangling: bool = True) -> None:
    keep_root = root
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        base = Path(dirpath)
        for name in list(filenames) + list(dirnames):
            p = base / name
            if not p.is_symlink():
                continue
            try:
                target = os.readlink(p)
            except OSError:
                continue
            if not _link_target_ok(keep_root, p, target):
                raise ArchiveError("The archive contains a link that points outside the install folder.")
            resolved = p.resolve(strict=False)
            if not inside(resolved, keep_root):
                raise ArchiveError("The archive contains a link that points outside the install folder.")
            if remove_dangling and not p.exists():
                try:
                    p.unlink()
                except OSError:
                    pass


def _mark_executable(path: Path) -> None:
    try:
        mode = path.stat().st_mode
        os.chmod(path, mode | 0o111)
    except OSError:
        pass


def _maybe_mark_program(path: Path) -> None:
    try:
        with open(path, "rb") as f:
            head = f.read(4)
        if head == b"\x7fELF" or head[:2] == b"#!":
            _mark_executable(path)
    except OSError:
        pass


def _extract_zip(
    archive: Path,
    dest: Path,
    progress: Optional[Callable[[int, int], None]],
    cancel: Optional[threading.Event],
) -> None:
    try:
        zf = zipfile.ZipFile(archive)
    except (zipfile.BadZipFile, OSError) as exc:
        raise ArchiveError(f"Cannot open the ZIP file: {exc}") from exc
    with zf:
        infos = zf.infolist()
        if len(infos) > MAX_ENTRIES:
            raise ArchiveError("The archive contains too many files.")
        total = sum(max(0, i.file_size) for i in infos)
        if total > MAX_TOTAL_BYTES:
            raise ArchiveError("The extracted archive is too large.")
        done = 0
        for info in infos:
            _check_cancel(cancel)
            rel = _safe_rel(info.filename)
            if rel is None:
                raise ArchiveError("The archive contains an unsafe path.")
            if rel == Path("."):
                continue
            target = dest / rel
            mode = (info.external_attr >> 16) & 0xFFFF
            if info.is_dir() or stat.S_ISDIR(mode):
                target.mkdir(parents=True, exist_ok=True)
                continue
            if stat.S_ISLNK(mode):
                raw = zf.read(info)
                try:
                    link_target = raw.decode("utf-8")
                except UnicodeDecodeError as exc:
                    raise ArchiveError("Unsafe symlink in ZIP file.") from exc
                if not _link_target_ok(dest, target, link_target):
                    raise ArchiveError("The archive contains a link that points outside the install folder.")
                target.parent.mkdir(parents=True, exist_ok=True)
                if target.exists() or target.is_symlink():
                    target.unlink()
                os.symlink(link_target, target)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists() or target.is_symlink():
                if target.is_dir() and not target.is_symlink():
                    raise ArchiveError("File and folder conflict in the archive.")
                target.unlink()
            with zf.open(info, "r") as src, open(target, "wb") as dst:
                while True:
                    _check_cancel(cancel)
                    chunk = src.read(1024 * 1024)
                    if not chunk:
                        break
                    dst.write(chunk)
                    done += len(chunk)
                    _report(progress, done, total)
            if mode & 0o777:
                with contextlib.suppress(OSError):
                    os.chmod(target, (mode & 0o777) | 0o600)
            _maybe_mark_program(target)


def _extract_tar(
    archive: Path,
    dest: Path,
    suffix: str,
    progress: Optional[Callable[[int, int], None]],
    cancel: Optional[threading.Event],
) -> None:
    if suffix in (".tar.zst", ".tzst"):
        zstd = shutil.which("zstd")
        if not zstd:
            raise ArchiveError("zstd is required to extract this .tar.zst archive.")
        proc = subprocess.Popen(
            [zstd, "-dc", str(archive)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        assert proc.stdout is not None
        try:
            tf = tarfile.open(fileobj=proc.stdout, mode="r|")
            _extract_tar_obj(tf, dest, progress, cancel)
        except (tarfile.TarError, OSError) as exc:
            raise ArchiveError(f"Cannot extract the tar archive: {exc}") from exc
        finally:
            with contextlib.suppress(Exception):
                proc.stdout.close()
            err = proc.stderr.read() if proc.stderr else b""
            rc = proc.wait()
        if rc != 0:
            raise ArchiveError(f"zstd could not decompress the archive: {err.decode('utf-8', 'replace')[:120]}")
        return
    mode = "r:gz" if suffix in (".tar.gz", ".tgz") else "r:xz"
    try:
        with tarfile.open(archive, mode) as tf:
            _extract_tar_obj(tf, dest, progress, cancel)
    except (tarfile.TarError, OSError) as exc:
        raise ArchiveError(f"Cannot extract the tar archive: {exc}") from exc


def _extract_tar_obj(
    tf: tarfile.TarFile,
    dest: Path,
    progress: Optional[Callable[[int, int], None]],
    cancel: Optional[threading.Event],
) -> None:
    members = tf.getmembers()
    if len(members) > MAX_ENTRIES:
        raise ArchiveError("The archive contains too many files.")
    total = sum(max(0, m.size) for m in members if m.isfile())
    if total > MAX_TOTAL_BYTES:
        raise ArchiveError("The extracted archive is too large.")
    done = 0
    for member in members:
        _check_cancel(cancel)
        rel = _safe_rel(member.name)
        if rel is None:
            raise ArchiveError("The archive contains an unsafe path.")
        if rel == Path("."):
            continue
        target = dest / rel
        if member.isdir():
            target.mkdir(parents=True, exist_ok=True)
        elif member.isfile():
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists() or target.is_symlink():
                if target.is_dir() and not target.is_symlink():
                    raise ArchiveError("File and folder conflict in the archive.")
                target.unlink()
            src = tf.extractfile(member)
            if src is None:
                continue
            with src, open(target, "wb") as dst:
                while True:
                    _check_cancel(cancel)
                    chunk = src.read(1024 * 1024)
                    if not chunk:
                        break
                    dst.write(chunk)
                    done += len(chunk)
                    _report(progress, done, total)
            if member.mode:
                with contextlib.suppress(OSError):
                    os.chmod(target, (member.mode & 0o777) | 0o600)
            _maybe_mark_program(target)
        elif member.issym():
            if not _link_target_ok(dest, target, member.linkname):
                raise ArchiveError("The archive contains a link that points outside the install folder.")
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists() or target.is_symlink():
                target.unlink()
            os.symlink(member.linkname, target)
        elif member.islnk():
            rel_target = _safe_rel(member.linkname)
            if rel_target is None or not inside(dest / rel_target, dest):
                raise ArchiveError("The archive contains an unsafe hardlink.")
            source = dest / rel_target
            if not source.is_file():
                raise ArchiveError("The archive contains a hardlink to a missing file.")
            target.parent.mkdir(parents=True, exist_ok=True)
            with contextlib.suppress(FileNotFoundError):
                target.unlink()
            try:
                os.link(source, target)
            except OSError:
                shutil.copy2(source, target)
        else:
            raise ArchiveError("The archive contains an unsupported file type.")


def _extract_7z(
    archive: Path,
    dest: Path,
    progress: Optional[Callable[[int, int], None]],
    cancel: Optional[threading.Event],
) -> None:
    seven = shutil.which("7z") or shutil.which("7zz") or shutil.which("7za")
    if not seven:
        raise ArchiveError("7z is required to extract this .7z archive.")
    _check_cancel(cancel)
    try:
        listing = subprocess.run(
            [seven, "l", "-slt", str(archive)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=120,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ArchiveError(f"Cannot read the 7z archive: {exc}") from exc
    if listing.returncode != 0:
        raise ArchiveError("Cannot read the 7z archive.")
    for line in listing.stdout.splitlines():
        if line.startswith("Path = "):
            rel = _safe_rel(line[len("Path = ") :])
            if rel is None:
                raise ArchiveError("The archive contains an unsafe path.")
    _check_cancel(cancel)
    try:
        proc = subprocess.run(
            [seven, "x", "-y", "-bd", f"-o{dest}", str(archive)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=3600,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ArchiveError(f"Cannot extract the 7z archive: {exc}") from exc
    if proc.returncode != 0:
        raise ArchiveError("Cannot extract the 7z archive.")
    _report(progress, 1, 1)
    _validate_links(dest)
    _mark_linux_programs(dest)


def _mark_linux_programs(root: Path) -> None:
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        for name in filenames:
            p = Path(dirpath) / name
            if not p.is_symlink():
                _maybe_mark_program(p)


def _strip_top(root: Path) -> Path:
    current = root
    for _ in range(10):
        try:
            items = list(current.iterdir())
        except OSError:
            break
        if len(items) == 1 and items[0].is_dir() and not items[0].is_symlink():
            current = items[0]
        else:
            break
    return current


def find_squashfs_offset(path: Path) -> Optional[int]:
    size = path.stat().st_size
    with open(path, "rb") as f:
        with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
            pos = 0
            while True:
                pos = mm.find(b"hsqs", pos)
                if pos < 0:
                    return None
                if pos + 96 <= size:
                    try:
                        block_size, _fragments, compression, block_log, _flags, _no_ids, major, minor = struct.unpack_from(
                            "<IIHHHHHH", mm, pos + 12
                        )
                        bytes_used = struct.unpack_from("<Q", mm, pos + 40)[0]
                    except struct.error:
                        bytes_used = 0
                    if (
                        major == 4
                        and minor == 0
                        and block_size >= 4096
                        and block_size <= (1 << 20)
                        and block_size & (block_size - 1) == 0
                        and block_log == block_size.bit_length() - 1
                        and 1 <= compression <= 6
                        and 0 < bytes_used <= size - pos + 4096
                    ):
                        return pos
                pos += 1
    return None


def is_appimage(path: Path) -> bool:
    if path.suffix.lower() != ".appimage" or not path.is_file():
        return False
    try:
        with open(path, "rb") as f:
            head = f.read(4)
        return head == b"\x7fELF"
    except OSError:
        return False


def unpack_appimage(image: Path, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    offset = find_squashfs_offset(image)
    if offset is None:
        dwarfs = shutil.which("dwarfsextract")
        if dwarfs:
            proc = subprocess.run(
                [dwarfs, "-i", str(image), "-o", str(dest)],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            if proc.returncode != 0:
                raise ArchiveError("Cannot extract this DwarFS AppImage.")
            return
        raise ArchiveError(
            "This AppImage is not a supported SquashFS AppImage (DwarFS or an older format)."
        )
    unsquashfs = shutil.which("unsquashfs")
    if not unsquashfs:
        raise ArchiveError("unsquashfs (squashfs-tools) is required to extract AppImages.")
    work = dest.parent / (dest.name + ".unsquash")
    if work.exists():
        shutil.rmtree(work, ignore_errors=True)
    try:
        cmd = [unsquashfs, "-no-xattrs", "-d", str(work), "-o", str(offset), str(image)]
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=1800)
        if proc.returncode != 0:
            cmd = [unsquashfs, "-d", str(work), "-o", str(offset), str(image)]
            proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=1800)
        if proc.returncode != 0:
            err = proc.stderr.decode("utf-8", "replace").strip()[:300]
            raise ArchiveError(f"Cannot extract the AppImage: {err or 'unsquashfs failed'}")
        if not (work / "AppRun").is_file():
            raise ArchiveError("The extracted AppImage has no AppRun.")
        dest.mkdir(parents=True, exist_ok=True)
        for item in work.iterdir():
            target = dest / item.name
            if target.exists() or target.is_symlink():
                remove_path(target)
            shutil.move(str(item), str(target))
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _unpack_appimages_in(root: Path, staging: Path) -> None:
    images: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        for name in filenames:
            p = Path(dirpath) / name
            if p.is_symlink():
                continue
            if is_appimage(p):
                images.append(p)
    images.sort()
    if not images:
        return
    top_only = len(images) == 1 and images[0].parent == root
    for image in images:
        if top_only:
            unpack_appimage(image, root)
            with contextlib.suppress(FileNotFoundError):
                image.unlink()
        else:
            into = image.with_suffix("")
            unpack_appimage(image, into)
            with contextlib.suppress(FileNotFoundError):
                image.unlink()


def _unwrap_inner(root: Path, staging: Path) -> Path:
    for _ in range(2):
        try:
            items = list(root.iterdir())
        except OSError:
            break
        if len(items) != 1 or not items[0].is_file() or items[0].is_symlink():
            break
        name = items[0].name.lower()
        if not any(name.endswith(suf) for suf in ARCHIVE_SUFFIXES):
            break
        inner = items[0]
        dest = staging / f".inner-{len(list(staging.iterdir()))}"
        if dest.exists():
            shutil.rmtree(dest, ignore_errors=True)
        dest.mkdir(parents=True, exist_ok=True)
        _extract_by_suffix(inner, dest, name, None, None)
        _validate_links(dest)
        with contextlib.suppress(OSError):
            inner.unlink()
        root = _strip_top(dest)
    return root


def _extract_by_suffix(
    archive: Path,
    dest: Path,
    lower_name: str,
    progress: Optional[Callable[[int, int], None]],
    cancel: Optional[threading.Event],
) -> None:
    if lower_name.endswith(".zip"):
        _extract_zip(archive, dest, progress, cancel)
    elif lower_name.endswith((".tar.gz", ".tgz")):
        _extract_tar(archive, dest, ".tar.gz", progress, cancel)
    elif lower_name.endswith((".tar.xz", ".txz")):
        _extract_tar(archive, dest, ".tar.xz", progress, cancel)
    elif lower_name.endswith((".tar.zst", ".tzst")):
        _extract_tar(archive, dest, ".tar.zst", progress, cancel)
    elif lower_name.endswith(".7z"):
        _extract_7z(archive, dest, progress, cancel)
    else:
        raise ArchiveError("This file type is not supported.")


def staged_files(root: Path) -> list[str]:
    files: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        base = Path(dirpath)
        for name in dirnames:
            p = base / name
            if p.is_symlink():
                files.append(p.relative_to(root).as_posix())
        for name in filenames:
            p = base / name
            files.append(p.relative_to(root).as_posix())
    files.sort()
    return files


def extract_release_archive(
    archive: Path,
    staging: Path,
    *,
    progress: Optional[Callable[[int, int], None]] = None,
    cancel: Optional[threading.Event] = None,
) -> tuple[Path, list[str]]:
    """Unpack a downloaded release into staging and return (root, relative files)."""
    archive = Path(archive)
    staging = Path(staging)
    if staging.exists():
        shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True, exist_ok=True)
    lower = archive.name.lower()
    if lower.endswith(".appimage"):
        # A bare downloaded AppImage: copy into staging and unpack it in place.
        image = staging / archive.name
        shutil.copy2(archive, image)
        _unpack_appimages_in(staging, staging)
    elif any(lower.endswith(s) for s in ARCHIVE_SUFFIXES):
        _extract_by_suffix(archive, staging, lower, progress, cancel)
    else:
        raise ArchiveError("This release file is not supported on Linux.")
    root = _strip_top(staging)
    # Validate archive links before and after unwrapping.
    _validate_links(root)
    root = _unwrap_inner(root, staging)
    _unpack_appimages_in(root, staging)
    _validate_links(root)
    _mark_linux_programs(root)
    files = staged_files(root)
    if not files:
        raise ArchiveError("The archive contains no files.")
    if len(files) > MAX_ENTRIES:
        raise ArchiveError("The archive contains too many files.")
    return root, files
