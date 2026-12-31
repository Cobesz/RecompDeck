"""Install and update engine for RecompLauncher-compatible recomps."""

from __future__ import annotations

import copy
import json
import os
import re
import shutil
import time
import uuid
import zipfile
from pathlib import Path
from typing import Any, Callable, Optional

from . import __version__
from . import checksums, dumpcheck, roms
from .archives import extract_release_archive
from .disc_extract import extract_disc
from .errors import (
    ArchiveError,
    BusyError,
    Cancelled,
    LibraryError,
    RecompDeckError,
    ReleaseError,
    SetupError,
    UnsupportedProfile,
)
from .library import (
    LibraryFile,
    apply_rebuild_after_update_defaults,
    library_dir_for,
    library_dirs_for,
    load_library,
    save_library,
)
from .manifest import (
    GameSpec,
    Profile,
    done_paths,
    manifest_from_catalog,
    option_args,
    parse_profile,
    program_path,
)
from .nup import build_id_of_input
from .releases import ReleaseService, repo_ok
from .setup import run_prepare
from .util import (
    clean_sha256,
    copy_file,
    file_lock,
    folder_name,
    inside,
    now,
    path_in_use,
    remove_path,
    safe_relative,
    same_tag,
    version_greater,
)

EXE_RULES = 23
TOOL_WORDS = {
    "server", "dedicated", "relay", "tool", "tools", "patcher", "extractor",
    "converter", "dumper", "packer", "shader", "translator", "compiler",
    "config", "settings", "options", "sdk", "setup", "install",
}


class FileTransaction:
    """Move old release files aside, place staged files, and roll back on any error."""

    def __init__(
        self,
        target: Path,
        staged_root: Path,
        files: list[str],
        dropped: list[str],
        rollback_dir: Path,
        *,
        target_existed: bool,
    ):
        self.target = target
        self.staged_root = staged_root
        self.files = files
        self.dropped = dropped
        self.rollback_dir = rollback_dir
        self.target_existed = target_existed
        self.placed: list[str] = []
        self.moved: list[str] = []
        self.created_target = False
        self.owner: Optional[tuple[int, int]] = None
        if os.geteuid() == 0:
            ref = target if target.exists() else target.parent
            try:
                st = ref.stat()
                self.owner = (st.st_uid, st.st_gid)
            except OSError:
                self.owner = None

    def _fix_owner(self, path: Path) -> None:
        if self.owner is None or os.geteuid() != 0:
            return
        try:
            if path.is_symlink():
                os.lchown(path, self.owner[0], self.owner[1])
            else:
                os.chown(path, self.owner[0], self.owner[1])
        except OSError:
            pass

    def _safe_parent(self, rel: str) -> Path:
        if not _safe_rel(rel):
            raise ArchiveError("Unsafe path in release.")
        current = self.target
        parts = Path(rel).parts
        for part in parts[:-1]:
            current = current / part
            if current.is_symlink():
                raise ArchiveError("Release path goes through a symlink.")
            if current.exists():
                if not current.is_dir():
                    raise ArchiveError("File and folder conflict in the install folder.")
            else:
                current.mkdir()
                self._fix_owner(current)
        return current

    def _move_to_rollback(self, rel: str) -> None:
        if not _safe_rel(rel):
            raise ArchiveError("Unsafe path in the existing installation.")
        src = self.target / rel
        if not (src.exists() or src.is_symlink()):
            return
        if src.is_dir() and not src.is_symlink():
            # A directory where a file will go: only allowed if it is empty.
            if any(src.iterdir()):
                raise ArchiveError("The new release conflicts with an existing folder in the installation.")
            src.rmdir()
            return
        dst = self.rollback_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        os.replace(src, dst)
        self.moved.append(rel)

    def _prune_empty(self, rel: str) -> None:
        current = (self.target / rel).parent
        while current != self.target and inside(current, self.target):
            try:
                current.rmdir()
            except OSError:
                break
            current = current.parent

    def apply(self) -> None:
        if self.rollback_dir.exists():
            shutil.rmtree(self.rollback_dir, ignore_errors=True)
        if not self.target.exists():
            if self.target_existed:
                raise ArchiveError("The install folder no longer exists.")
            self.target.mkdir(parents=True)
            self.created_target = True
            self._fix_owner(self.target)
        elif not self.target.is_dir():
            raise ArchiveError("The install path is not a folder.")
        try:
            remove_set = list(dict.fromkeys(list(self.files) + list(self.dropped)))
            for rel in remove_set:
                self._move_to_rollback(rel)
            for rel in self.dropped:
                if _safe_rel(rel):
                    self._prune_empty(rel)
            for rel in self.files:
                if not _safe_rel(rel):
                    raise ArchiveError("Unsafe path in release.")
                src = self.staged_root / rel
                if not (src.exists() or src.is_symlink()) or src.is_dir():
                    raise ArchiveError(f"File missing from staging: {rel}")
                parent = self._safe_parent(rel)
                dst = parent / Path(rel).name
                if dst.is_symlink() or dst.exists():
                    raise ArchiveError(f"Target file still exists: {rel}")
                if src.is_symlink():
                    os.symlink(os.readlink(src), dst)
                else:
                    try:
                        os.replace(src, dst)
                    except OSError:
                        copy_file(src, dst)
                        src.unlink()
                self._fix_owner(dst)
                self.placed.append(rel)
        except Exception:
            self.rollback()
            raise

    def rollback(self) -> None:
        for rel in reversed(self.placed):
            dst = self.target / rel
            try:
                if dst.is_symlink() or dst.is_file():
                    dst.unlink()
            except OSError:
                pass
            self._prune_empty(rel)
        if self.created_target:
            shutil.rmtree(self.target, ignore_errors=True)
            self.created_target = False
        elif self.rollback_dir.is_dir():
            for rel in reversed(self.moved):
                src = self.rollback_dir / rel
                if not (src.exists() or src.is_symlink()):
                    continue
                dst = self.target / rel
                try:
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    if dst.is_symlink() or dst.exists():
                        if dst.is_dir() and not dst.is_symlink():
                            shutil.rmtree(dst, ignore_errors=True)
                        else:
                            dst.unlink()
                    os.replace(src, dst)
                except OSError:
                    pass
            shutil.rmtree(self.rollback_dir, ignore_errors=True)
        self.moved = []
        self.placed = []

    def commit(self) -> None:
        shutil.rmtree(self.rollback_dir, ignore_errors=True)


def _safe_rel(rel: str) -> bool:
    if not isinstance(rel, str) or not rel or rel.startswith(("/", "\\")) or "\\" in rel:
        return False
    if re.match(r"^[A-Za-z]:", rel):
        return False
    return all(part not in ("", ".", "..") for part in rel.split("/"))


def _strip_v(tag: str) -> str:
    return tag.strip().lstrip("vV")


def _default_prepare_opts(profile: Optional[Profile]) -> dict[str, bool]:
    if profile is None or profile.prepare is None:
        return {}
    from .manifest import gpu_brands

    brands = gpu_brands()
    out: dict[str, bool] = {}
    for option in profile.prepare.options:
        if option.applies("linux", brands):
            out[option.id] = option.on({})
    return out


def _merge_prepare_opts(
    profile: Optional[Profile],
    *sources: Optional[dict[str, bool]],
) -> dict[str, bool]:
    if profile is None or profile.prepare is None:
        return {}
    from .manifest import gpu_brands

    brands = gpu_brands()
    applicable = {
        option.id: option for option in profile.prepare.options if option.applies("linux", brands)
    }
    out = _default_prepare_opts(profile)
    for source in sources:
        if not isinstance(source, dict):
            continue
        for key, value in source.items():
            if isinstance(key, str) and isinstance(value, bool) and key in applicable:
                out[key] = value
    return out


def _validate_required_prepare_options(profile: Optional[Profile], prepare_opts: Optional[dict[str, bool]]) -> None:
    if profile is None:
        return
    missing = profile.missing_required_options(prepare_opts or {}, os_name="linux")
    if missing:
        labels = ", ".join(f'"{option.label}"' for option in missing)
        verb = "is" if len(missing) == 1 else "are"
        raise SetupError(f"Turn on {labels} to set this game up; required setup option(s) {verb} not enabled.")


def _copy_missing_entry(source: Path, dest: Path) -> None:
    if source.is_dir():
        if dest.exists() and not dest.is_dir():
            raise SetupError(f"Could not place '{source.name}': a file is in the way.")
        dest.mkdir(parents=True, exist_ok=True)
        for child in source.iterdir():
            _copy_missing_entry(child, dest / child.name)
        return
    if dest.exists() or dest.is_symlink():
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(source, dest)
    except OSError:
        shutil.copy2(source, dest, follow_symlinks=False)


def _place_into_input(source: Path, install_dir: Path, spec, ctx) -> None:
    """Place an input in ``into`` like RecompLauncher does before setup/play."""
    into = spec.into.strip().replace("\\", "/").strip("/")
    if into.startswith("/") or ":" in into or ".." in Path(into).parts:
        raise SetupError(f"Invalid into folder for '{spec.label}' in recomplauncher.json.")
    dest_dir = install_dir if not into or into == "." else install_dir / into
    if not inside(dest_dir, install_dir):
        raise SetupError(f"Invalid into folder for '{spec.label}' in recomplauncher.json.")
    try:
        if source.resolve() == dest_dir.resolve():
            return
    except OSError:
        pass
    if source.is_dir():
        if dest_dir.exists() and not dest_dir.is_dir():
            raise SetupError(f"Could not place '{spec.label}': the destination is not a folder.")
        _copy_missing_entry(source, dest_dir)
        return
    if not source.is_file():
        raise SetupError(f"The file for '{spec.label}' no longer exists.")
    name = spec.name.strip() or source.name
    if "/" in name or "\\" in name or name in (".", ".."):
        raise SetupError(f"Invalid file name for '{spec.label}' in recomplauncher.json.")
    dest_dir.mkdir(parents=True, exist_ok=True)
    target = dest_dir / name
    try:
        if source.resolve() == target.resolve():
            return
    except OSError:
        pass
    if target.exists() or target.is_symlink():
        if target.is_dir() and not target.is_symlink():
            raise SetupError(f"Could not place '{spec.label}': a folder is in the way.")
        return
    try:
        os.link(source, target)
    except OSError:
        shutil.copy2(source, target, follow_symlinks=False)


def _store_shared_key(library_path: Optional[Path], spec, source: Path, ctx) -> None:
    if spec.shared_key != "wiiu.common-key" or library_path is None:
        return
    try:
        raw = source.read_bytes()
    except OSError as exc:
        raise SetupError(f"Could not read '{spec.label}': {exc}") from exc
    if len(raw) > 1024 * 1024:
        raise SetupError("The Wii U common key file is too large.")
    ok = len(raw) == 16
    if not ok:
        try:
            text = raw.decode("utf-8").strip()
        except UnicodeDecodeError:
            text = ""
        ok = len(text) == 32 and all(ch in "0123456789abcdefABCDEF" for ch in text)
    if not ok:
        raise SetupError("The Wii U common key must be 16 bytes or 32 hexadecimal digits.")
    target_dir = library_path.parent / "shared-keys" / "wiiu.common-key"
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        os.chmod(target_dir, 0o700)
        target = target_dir / "common.key"
        tmp = target_dir / ".common.key.recompdeck-part"
        tmp.write_bytes(raw)
        os.chmod(tmp, 0o600)
        os.replace(tmp, target)
        if ctx is not None:
            ctx.log("Stored the Wii U common key for RecompLauncher.")
    except OSError as exc:
        raise SetupError(f"Could not store the Wii U common key: {exc}") from exc


def _validate_input(spec, path: Path, ctx) -> None:
    if not path.exists() and not path.is_symlink():
        raise SetupError(f"Input file '{spec.label}' no longer exists: {path}")
    if not spec.fits(path):
        raise SetupError(
            f"'{path.name}' is not the kind of file this recomp requires ({spec.formats_text()})."
        )
    if spec.dumps:
        dump_result = dumpcheck.check_local(path, spec.dumps)
        if dump_result.status == "mismatch":
            raise SetupError(dumpcheck.mismatch_message(path.name, dump_result))
        if dump_result.status == "unknown":
            raise SetupError(dump_result.error or f"Could not verify the ROM dump '{path.name}'.")
        if dump_result.matched is not None:
            ctx.log(f"Verified ROM dump: {dump_result.matched.name}.")
    expected_sha256 = clean_sha256(spec.sha256)
    if expected_sha256:
        if not path.is_file():
            raise SetupError(f"'{path.name}' is not the file this recomp expects.")
        if checksums.sha256_file(path, cancel=getattr(ctx, "cancel_event", None)) != expected_sha256:
            raise SetupError(f"'{path.name}' is not the update this recomp needs.")
    check = spec.check or {}
    ids = check.get("ids")
    if ids is not None:
        want = ids if isinstance(ids, list) else [ids]
        want_ids = [re.sub(r"[^A-Za-z0-9]", "", str(w)).upper() for w in want if str(w).strip()]
        got = roms.copy_id(path)
        if got and want_ids and not any(got.startswith(w) for w in want_ids):
            raise SetupError(f"'{path.name}' belongs to a different game (ID {got}).")
    n64 = check.get("n64_id")
    if isinstance(n64, str) and n64.strip():
        info = roms.read_n64_info(path) if path.is_file() else None
        got = info[2].upper() if info and info[2] else None
        want = re.sub(r"[^A-Za-z0-9]", "", n64).upper()
        if got and not got.startswith(want):
            raise SetupError(f"'{path.name}' has a different N64 game code (ID {got}).")
    nup = check.get("nup_build_id")
    if isinstance(nup, str) and nup.strip():
        bid = build_id_of_input(path)
        want = nup.strip().lower()
        if bid and not bid.lower().startswith(want):
            raise SetupError(f"'{path.name}' is a different build of the game (build ID does not match).")
        if not bid:
            ctx.log("Warning: the build ID of the .nup file could not be verified.")


def _copy_destination_input(source: Path, dest: Path, label: str) -> None:
    """Place a setup input at destination, safely unpacking one ROM from a zip."""
    if source.is_dir():
        if dest.exists() and not dest.is_dir():
            raise SetupError(f"Destination for '{label}' is not a folder.")
        shutil.copytree(source, dest, dirs_exist_ok=True)
        return
    if dest.is_dir():
        raise SetupError(f"Destination for '{label}' is a folder.")
    if (
        source.suffix.lower() == ".zip"
        and dest.suffix.lower() != ".zip"
        and source.is_file()
    ):
        max_size = 512 * 1024 * 1024
        try:
            with zipfile.ZipFile(source, "r") as archive:
                infos = [
                    info
                    for info in archive.infolist()
                    if not info.is_dir()
                    and not info.filename.startswith("__MACOSX/")
                    and Path(info.filename).suffix.lower() == dest.suffix.lower()
                    and not (info.flag_bits & 0x1)
                ]
                if len(infos) != 1:
                    raise SetupError(
                        f"'{source.name}' must contain exactly one {dest.suffix} ROM file."
                    )
                info = infos[0]
                if int(info.file_size or 0) > max_size:
                    raise SetupError(f"The ROM inside '{source.name}' is too large.")
                tmp = dest.with_name(dest.name + ".recompdeck-part")
                try:
                    written = 0
                    with archive.open(info, "r") as src, open(tmp, "wb") as out:
                        while True:
                            chunk = src.read(1024 * 1024)
                            if not chunk:
                                break
                            written += len(chunk)
                            if written > max_size:
                                raise SetupError(
                                    f"The ROM inside '{source.name}' is too large."
                                )
                            out.write(chunk)
                    os.replace(tmp, dest)
                except Exception:
                    try:
                        tmp.unlink()
                    except OSError:
                        pass
                    raise
        except zipfile.BadZipFile as exc:
            raise SetupError(f"'{source.name}' is not a valid zip archive.") from exc
        return
    copy_file(source, dest)


def _detect_exe(
    root: Path,
    files: list[str],
    profile: Optional[Profile],
    entry: Optional[dict],
    prev_exe: Optional[str],
) -> Optional[str]:
    if profile is not None and profile.start is not None and profile.start.program:
        found = program_path(root, profile.start.program)
        if found is not None:
            return found.relative_to(root).as_posix()
    if isinstance(prev_exe, str) and prev_exe and _safe_rel(prev_exe):
        candidate = root / prev_exe
        if candidate.exists() or candidate.is_symlink():
            return prev_exe
    if "AppRun" in files:
        return "AppRun"
    names: list[str] = []
    if isinstance(entry, dict):
        for key in ("name", "game", "id", "title"):
            if isinstance(entry.get(key), str):
                names.extend(w.lower() for w in re.findall(r"[A-Za-z0-9]+", entry[key]))
    best: Optional[tuple[int, str]] = None
    for rel in files:
        if not _safe_rel(rel):
            continue
        p = root / rel
        if p.is_symlink() or not p.is_file():
            continue
        depth = len(Path(rel).parts)
        if depth > 3:
            continue
        low = rel.lower()
        if any(part in ("usr/share", "usr/lib", "usr/lib64", "share", "lib") for part in Path(low).parts[:2]):
            continue
        words = set(re.findall(r"[a-z0-9]+", low))
        if words & TOOL_WORDS:
            continue
        try:
            with open(p, "rb") as fh:
                head = fh.read(4)
            mode = p.stat().st_mode
        except OSError:
            continue
        is_program = bool(mode & 0o111) or head[:4] == b"\x7fELF" or head[:2] == b"#!"
        if not is_program:
            continue
        score = 0
        if rel == "AppRun":
            score += 100
        score -= depth * 5
        if any(n and n in words for n in names):
            score += 30
        if rel.lower().endswith(".appimage"):
            score -= 50
        if best is None or score > best[0]:
            best = (score, rel)
    return best[1] if best else None


class InstallEngine:
    def __init__(
        self,
        *,
        library_path: Optional[Path],
        backup_dir: Path,
        lock_path: Path,
        runtime_dir: Path,
        http,
        catalog_service,
        release_service: ReleaseService,
        launcher_running_check: Callable[[], bool],
        path_in_use_check: Callable[[Path], bool] = path_in_use,
        env: Optional[dict] = None,
    ):
        self.library_path = Path(library_path) if library_path else None
        self.backup_dir = Path(backup_dir)
        self.lock_path = Path(lock_path)
        self.runtime_dir = Path(runtime_dir)
        self.http = http
        self.catalog_service = catalog_service
        self.release_service = release_service
        self.launcher_running_check = launcher_running_check
        self.path_in_use_check = path_in_use_check
        self.env = env

    def set_library_path(self, path: Optional[Path]) -> None:
        self.library_path = Path(path) if path else None

    def _require_library(self) -> LibraryFile:
        if self.library_path is None:
            raise LibraryError("No RecompLauncher data folder found.")
        return load_library(self.library_path)

    def _check_launcher_closed(self) -> None:
        if self.launcher_running_check():
            raise BusyError("Close RecompLauncher before changing recomps and try again.")

    def _save_entry(
        self,
        recomp_id: str,
        entry: dict,
        *,
        target: Optional[Path] = None,
        ctx=None,
    ) -> None:
        if self.library_path is None:
            raise LibraryError("No RecompLauncher data folder found.")

        def precheck() -> None:
            self._check_launcher_closed()
            if target is not None and target.exists() and self.path_in_use_check(target):
                raise BusyError("This recomp is still running. Close the game and try again.")

        lib = self._require_library()
        if lib.read_only_reason:
            raise LibraryError(lib.read_only_reason)
        installed = lib.data.setdefault("installed", {})
        if not isinstance(installed, dict):
            raise LibraryError("library.json has an invalid installed list.")
        installed[recomp_id] = entry
        settings = lib.data.setdefault("settings", {})
        if isinstance(settings, dict):
            settings["asked_location"] = True
        apply_rebuild_after_update_defaults(lib.data)
        save_library(
            lib,
            backup_dir=self.backup_dir,
            lock_path=self.lock_path,
            pre_write_check=precheck,
        )
        if ctx is not None:
            ctx.log(f"library.json updated for {recomp_id}.")

    def ensure_build_after_update_defaults(self) -> bool:
        """Migrate an existing library to build-after-update defaults when needed."""
        if self.library_path is None:
            return False
        try:
            lib = self._require_library()
        except Exception:
            return False
        if lib.read_only_reason:
            return False
        if not apply_rebuild_after_update_defaults(lib.data):
            return False

        def precheck() -> None:
            self._check_launcher_closed()

        try:
            save_library(
                lib,
                backup_dir=self.backup_dir,
                lock_path=self.lock_path,
                pre_write_check=precheck,
            )
        except Exception:
            return False
        return True

    def _mark_setup_unfinished(
        self,
        recomp_id: str,
        rec: dict,
        target: Path,
        *,
        game_id: Optional[str] = None,
        clear_set_up: bool = False,
        ctx=None,
    ) -> None:
        rec["build_cut"] = True
        if clear_set_up:
            rec["set_up"] = ""
        if game_id is not None:
            games_map = self._package_games_map(rec)
            played = games_map.setdefault(game_id, {})
            played["build_cut"] = True
            if clear_set_up:
                played["set_up"] = ""
            rec["games"] = games_map
        try:
            self._save_entry(recomp_id, rec, target=target, ctx=ctx)
        except Exception as exc:
            if ctx is not None:
                ctx.log(f"Could not save unfinished setup state: {exc}")

    def rebuild(
        self,
        recomp_id: str,
        *,
        profile: Profile,
        ctx,
        job_id: str,
    ) -> dict:
        """Re-run the local setup/build for an installed recomp without downloading it."""
        self._check_launcher_closed()
        lib = self._require_library()
        if lib.read_only_reason:
            raise LibraryError(lib.read_only_reason)
        prev = lib.installed.get(recomp_id)
        if not isinstance(prev, dict):
            raise RecompDeckError("This recomp is not installed.")
        if prev.get("local"):
            raise RecompDeckError("Local builds cannot be rebuilt from RecompLauncher's setup.")
        if prev.get("proton"):
            raise RecompDeckError("Proton builds cannot be rebuilt in this version.")
        target_value = prev.get("path")
        if not isinstance(target_value, str) or not Path(target_value).is_dir():
            raise RecompDeckError("The install folder for this recomp no longer exists.")
        target = Path(target_value)
        if self.path_in_use_check(target):
            raise BusyError("This recomp is still running. Close the game before rebuilding.")
        if not profile.needs_setup():
            raise RecompDeckError("This recomp has no local setup/build to rebuild.")
        rec = copy.deepcopy(prev)
        tag = str(prev.get("tag") or "")
        setup_inputs = {
            str(k): str(v)
            for k, v in (prev.get("setup_inputs") or {}).items()
            if isinstance(k, str) and isinstance(v, str)
        }
        prepare_opts = _merge_prepare_opts(profile, prev.get("prepare_opts"))
        configured_games = self._configured_games(prev, profile)
        if configured_games:
            games_map = self._package_games_map(rec)
            unpacked_base = (
                rec.get("unpacked_from") if isinstance(rec.get("unpacked_from"), dict) else {}
            )
            for gid in configured_games:
                scoped = profile.scoped_for_game(gid)
                if scoped is None:
                    continue
                if not scoped.needs_setup():
                    played = games_map.setdefault(gid, {})
                    played["set_up"] = tag
                    played["build_cut"] = False
                    rec["games"] = games_map
                    continue
                current_inputs = rec.get("setup_inputs") if isinstance(rec.get("setup_inputs"), dict) else setup_inputs
                try:
                    updated_inputs, unpacked = self._run_setup(
                        profile=scoped,
                        install_dir=target,
                        setup_inputs=dict(current_inputs),
                        prepare_opts=prepare_opts,
                        ctx=ctx,
                        job_id=job_id,
                        unpacked_from=unpacked_base,
                    )
                except Exception:
                    self._mark_setup_unfinished(
                        recomp_id,
                        rec,
                        target,
                        game_id=gid,
                        clear_set_up=True,
                        ctx=ctx,
                    )
                    raise
                rec["setup_inputs"] = updated_inputs
                if unpacked:
                    unpacked_base = unpacked
                    rec["unpacked_from"] = unpacked
                games_map = self._package_games_map(rec)
                played = games_map.setdefault(gid, {})
                played["set_up"] = tag
                played["build_cut"] = False
                rec["games"] = games_map
                self._save_entry(recomp_id, rec, target=target, ctx=ctx)
                ctx.log(f"Rebuild complete ({gid}).")
            rec["set_up"] = tag
            rec["build_cut"] = False
            self._save_entry(recomp_id, rec, target=target, ctx=ctx)
        else:
            try:
                updated_inputs, unpacked = self._run_setup(
                    profile=profile,
                    install_dir=target,
                    setup_inputs=dict(setup_inputs),
                    prepare_opts=prepare_opts,
                    ctx=ctx,
                    job_id=job_id,
                    unpacked_from=prev.get("unpacked_from") if isinstance(prev.get("unpacked_from"), dict) else None,
                )
            except Exception:
                self._mark_setup_unfinished(
                    recomp_id, rec, target, clear_set_up=True, ctx=ctx
                )
                raise
            rec["setup_inputs"] = updated_inputs
            if unpacked:
                rec["unpacked_from"] = unpacked
            rec["set_up"] = tag
            rec["build_cut"] = False
            self._save_entry(recomp_id, rec, target=target, ctx=ctx)
            ctx.log("Rebuild complete.")
        ctx.phase("done", "Rebuild complete.")
        ctx.progress(1.0, "Rebuild complete.")
        return {"id": recomp_id, "tag": tag}

    def _remove_entry(self, recomp_id: str, *, ctx=None) -> None:
        if self.library_path is None:
            raise LibraryError("No RecompLauncher data folder found.")

        def precheck() -> None:
            self._check_launcher_closed()

        lib = self._require_library()
        if lib.read_only_reason:
            raise LibraryError(lib.read_only_reason)
        installed = lib.data.setdefault("installed", {})
        if not isinstance(installed, dict) or recomp_id not in installed:
            raise RecompDeckError("This recomp is not installed.")
        del installed[recomp_id]
        save_library(
            lib,
            backup_dir=self.backup_dir,
            lock_path=self.lock_path,
            pre_write_check=precheck,
        )
        if ctx is not None:
            ctx.log(f"library.json updated: removed {recomp_id}.")

    def _delete_backup_tree(
        self,
        staging: Path,
        release_files: set[str],
        *,
        ctx=None,
    ) -> tuple[int, int]:
        """Delete release files from staging, keeping any user-created files."""
        kept = 0
        deleted = 0
        for root, dirs, files in os.walk(staging, topdown=False, followlinks=False):
            root_path = Path(root)
            for name in files:
                item = root_path / name
                rel = item.relative_to(staging).as_posix()
                if rel in release_files:
                    try:
                        item.unlink()
                        deleted += 1
                    except OSError:
                        kept += 1
                else:
                    kept += 1
            for name in dirs:
                item = root_path / name
                if item.is_symlink():
                    rel = item.relative_to(staging).as_posix()
                    if rel in release_files:
                        try:
                            item.unlink()
                            deleted += 1
                        except OSError:
                            kept += 1
                    else:
                        kept += 1
                else:
                    try:
                        item.rmdir()
                    except OSError:
                        pass
        try:
            staging.rmdir()
        except OSError:
            pass
        if ctx is not None:
            ctx.log(f"Removed {deleted} release file(s); kept {kept} user file(s).")
        return kept, deleted

    def delete(self, recomp_id: str, *, ctx, job_id: str) -> dict:
        self._check_launcher_closed()
        lib = self._require_library()
        if lib.read_only_reason:
            raise LibraryError(lib.read_only_reason)
        entry = lib.installed.get(recomp_id)
        if not isinstance(entry, dict):
            raise RecompDeckError("This recomp is not installed.")
        name = str(entry.get("name") or recomp_id)
        path_value = entry.get("path")
        target: Optional[Path] = None
        if isinstance(path_value, str) and path_value:
            target = Path(path_value)
        local = bool(entry.get("local"))
        if local or target is None:
            self._remove_entry(recomp_id, ctx=ctx)
            return {
                "id": recomp_id,
                "name": name,
                "deleted": False,
                "kept_files": 0,
                "local_kept": True,
            }

        roots = [library_dir_for(lib, self.env), *library_dirs_for(lib, self.env)]
        root_files = {str(r.resolve()) for r in roots}
        try:
            if target.is_symlink():
                raise RecompDeckError("Refusing to delete a symlinked installation folder.")
            resolved = target.resolve(strict=False)
        except OSError as exc:
            raise RecompDeckError(f"Could not check the installation folder: {exc}") from exc
        if str(resolved.parent) not in root_files or resolved == resolved.parent:
            raise RecompDeckError(
                "RecompDeck only deletes installation folders directly inside a RecompLauncher library folder."
            )
        if resolved.exists() and self.path_in_use_check(resolved):
            raise BusyError("This recomp is still running. Close it before deleting it.")

        release_files = {
            item
            for item in (entry.get("files") or [])
            if isinstance(item, str) and safe_relative(item)
        }
        backup_parent = resolved.parent / ".backups" / resolved.name
        backup_root = backup_parent / f"uninstall-{int(time.time())}-{job_id[:8]}"
        moved = False
        if resolved.exists():
            if not resolved.is_dir():
                raise RecompDeckError("The installed recomp path is not a folder.")
            try:
                backup_parent.mkdir(parents=True, exist_ok=True)
                os.replace(resolved, backup_root)
                moved = True
            except OSError as exc:
                raise RecompDeckError(f"Could not remove the installation folder: {exc}") from exc
        try:
            self._remove_entry(recomp_id, ctx=ctx)
        except Exception:
            if moved and backup_root.exists() and not resolved.exists():
                try:
                    os.replace(backup_root, resolved)
                except OSError:
                    pass
            raise
        kept = 0
        deleted = 0
        kept_folder = False
        if moved:
            if release_files:
                kept, deleted = self._delete_backup_tree(backup_root, release_files, ctx=ctx)
            else:
                kept_folder = True
                for _root, _dirs, files in os.walk(backup_root, followlinks=False):
                    kept += len(files)
                if ctx is not None:
                    ctx.log("The release file list is unknown; kept the folder under .backups.")
            if not kept_folder and kept == 0 and not backup_root.exists():
                try:
                    backup_parent.rmdir()
                except OSError:
                    pass
                try:
                    (resolved.parent / ".backups").rmdir()
                except OSError:
                    pass
        backup_rel = None
        if kept > 0 or kept_folder:
            backup_rel = str(backup_root.relative_to(resolved.parent))
        return {
            "id": recomp_id,
            "name": name,
            "deleted": bool(moved and kept == 0 and not kept_folder),
            "kept_files": kept,
            "kept_folder": kept_folder,
            "backup_path": backup_rel,
            "local_kept": False,
        }

    def _work_dirs(self, target: Path, job_id: str) -> tuple[Path, Path, Path]:
        home = target.parent
        base = home / ".recompdeck"
        return base / "downloads", base / "staging" / job_id, base / "rollback" / job_id

    def _cleanup_work(self, target: Path, job_id: str, download: Optional[Path] = None) -> None:
        home = target.parent
        base = home / ".recompdeck"
        if download is not None:
            for p in (download, download.with_name(download.name + ".part")):
                try:
                    if p.exists():
                        p.unlink()
                except OSError:
                    pass
        for d in (base / "staging" / job_id, base / "rollback" / job_id):
            shutil.rmtree(d, ignore_errors=True)
        # Remove empty work folders, but never the game's own files.
        for d in (base / "staging", base / "rollback", base / "downloads", base):
            try:
                d.rmdir()
            except OSError:
                pass

    def _download_asset(
        self,
        asset: dict,
        repo: str,
        download_dir: Path,
        ctx,
        job_id: str,
    ) -> tuple[Path, str, int]:
        name = str(asset.get("name") or "release")
        safe_name = re.sub(r"[^A-Za-z0-9._+-]+", "_", Path(name).name) or "release"
        url = asset.get("browser_download_url") or asset.get("url")
        if not isinstance(url, str) or not url:
            raise ReleaseError("The release has no download URL for this file.")
        sha = clean_sha256(asset.get("digest"))
        if not sha:
            raise ReleaseError(
                "This release has no SHA-256 checksum. The file will not be installed for security reasons."
            )
        try:
            size = int(asset.get("size") or 0)
        except (TypeError, ValueError):
            size = 0
        download_dir.mkdir(parents=True, exist_ok=True)
        dest = download_dir / f"{job_id}-{safe_name}"
        ctx.phase("download", "Downloading...")
        ctx.log(f"Download: {safe_name}")

        def on_progress(done: int, total: int) -> None:
            frac = (done / total) if total else 0.0
            ctx.download_progress(done, total, fraction=frac)

        ctx.progress(0.0, "Downloading...")
        got_sha, got_size = self.http.download(
            url,
            dest,
            repo=repo,
            expected_sha256=sha,
            expected_size=size,
            progress=on_progress,
            cancel=ctx.cancel_event,
            filename=safe_name,
        )
        return dest, got_sha, got_size

    def _entry_for_install(
        self,
        *,
        recomp_id: str,
        prev: Optional[dict],
        entry: Optional[dict],
        repo: str,
        release: dict,
        asset: dict,
        target: Path,
        files: list[str],
        exe: Optional[str],
        sha: str,
        size: int,
        manifest: Optional[dict],
        profile: Optional[Profile],
        setup_inputs: dict[str, str],
        prepare_opts: dict[str, bool],
        will_setup: bool,
    ) -> dict:
        tag = str(release.get("tag_name") or "")
        if prev is not None:
            rec = copy.deepcopy(prev)
            rec["id"] = recomp_id
            rec["name"] = str((entry or {}).get("name") or prev.get("name") or recomp_id)
            if entry and isinstance(entry.get("game"), str):
                rec["game"] = entry["game"]
            rec["repo"] = repo
            rec["tag"] = tag
            if entry and isinstance(entry.get("version"), str) and entry["version"]:
                rec["version"] = entry["version"]
            else:
                rec["version"] = _strip_v(tag) if re.fullmatch(r"[vV]?\d+(?:\.\d+)*.*", tag) else str(prev.get("version") or "")
            rec["path"] = str(target)
            rec["exe"] = exe
            rec["asset"] = str(asset.get("name") or "")
            rec["size"] = int(size)
            rec["sha256"] = sha
            rec["verified"] = True
            rec["updated_at"] = now()
            rec["files"] = files
            rec["pinned"] = bool(prev.get("pinned", False))
            rec["local"] = False
            rec["proton"] = False
            rec["setup_inputs"] = setup_inputs
            rec["prepare_opts"] = prepare_opts
            rec["setup_checked"] = True
            rec["exe_rules"] = int(prev.get("exe_rules") or EXE_RULES)
            if prev.get("tag") and not same_tag(str(prev.get("tag")), tag):
                rec["prev_tag"] = str(prev.get("tag"))
            elif "prev_tag" not in prev:
                rec["prev_tag"] = ""
            if will_setup:
                rec["set_up"] = str(prev.get("set_up") or "")
                rec["build_cut"] = False
            else:
                rec["set_up"] = tag
                rec["build_cut"] = False
            if manifest is not None:
                rec["release_file"] = manifest
            rec.pop("release_file_for", None)
            return rec
        version = ""
        if entry and isinstance(entry.get("version"), str):
            version = entry["version"]
        elif re.fullmatch(r"[vV]?\d+(?:\.\d+)*.*", tag):
            version = _strip_v(tag)
        rec = {
            "id": recomp_id,
            "name": str((entry or {}).get("name") or recomp_id),
            "repo": repo,
            "tag": tag,
            "version": version,
            "path": str(target),
            "exe": exe,
            "asset": str(asset.get("name") or ""),
            "size": int(size),
            "sha256": sha,
            "verified": True,
            "installed_at": now(),
            "updated_at": now(),
            "played_secs": 0,
            "last_played": 0,
            "files": files,
            "pinned": False,
            "sessions": [],
            "set_up": "" if will_setup else tag,
            "build_cut": False,
            "files_in_place": False,
            "setup_inputs": setup_inputs,
            "prepare_opts": prepare_opts,
            "args": "",
            "auto_update": False,
            "local": False,
            "look": "",
            "look_amount": 50,
            "cloud": None,
            "save_place": None,
            "cover_file": None,
            "setup_checked": True,
            "exe_rules": EXE_RULES,
        }
        if entry and isinstance(entry.get("game"), str):
            rec["game"] = entry["game"]
        if manifest is not None:
            rec["release_file"] = manifest
        return rec

    def _needs_setup_for_update(
        self,
        prev: dict,
        profile: Optional[Profile],
        tag: str,
        setup_inputs: dict[str, str],
        *,
        game_id: Optional[str] = None,
    ) -> bool:
        if profile is None or not profile.needs_setup():
            return False
        if game_id is not None:
            games_map = prev.get("games") if isinstance(prev.get("games"), dict) else {}
            played = games_map.get(game_id) if isinstance(games_map.get(game_id), dict) else {}
            if not same_tag(str(played.get("set_up") or ""), tag):
                return True
            if played.get("build_cut"):
                return True
        else:
            if not same_tag(str(prev.get("set_up") or ""), tag):
                return True
            if prev.get("build_cut"):
                return True
        main = profile.main_input()
        if main is not None:
            path = setup_inputs.get(main.id)
            if not path or not Path(path).exists():
                return True
        return False

    def _configured_games(self, prev: dict, profile: Optional[Profile]) -> list[str]:
        if profile is None or not profile.games or not profile.is_pack():
            return []
        games_map = prev.get("games") if isinstance(prev.get("games"), dict) else {}
        configured = [
            group[0].id
            for group in profile.game_groups()
            if group[0].id in games_map and isinstance(games_map.get(group[0].id), dict)
        ]
        if configured:
            return configured
        # Older/manual entries may lack the per-game map: infer from the
        # picked inputs so updates still build the right game.
        setup = prev.get("setup_inputs") if isinstance(prev.get("setup_inputs"), dict) else {}
        keys = {str(k) for k in setup}
        inferred: list[str] = []
        for group in profile.game_groups():
            game = group[0]
            ids = set(game.inputs)
            if ids & keys:
                inferred.append(game.id)
        if inferred:
            return inferred
        return [profile.game_groups()[0][0].id]

    def _resolve_pack_game(
        self,
        profile: Profile,
        game_id: Optional[str],
        provided: dict[str, Any],
    ) -> GameSpec:
        if game_id:
            game = profile.game(game_id)
            if game is None:
                raise SetupError(f"This recomp has no game named '{game_id}'.")
            return game
        groups = profile.game_groups()
        provided_keys = {str(k) for k in provided if isinstance(k, str)}
        matching = [
            group[0]
            for group in groups
            if set(group[0].inputs) & provided_keys
        ]
        if len(matching) == 1:
            return matching[0]
        if len(groups) == 1:
            return groups[0][0]
        raise SetupError("Choose which game of this multi-game recomp to install.")

    def _package_games_map(self, prev: Optional[dict] = None) -> dict[str, dict]:
        raw = prev.get("games") if isinstance(prev, dict) and isinstance(prev.get("games"), dict) else {}
        out: dict[str, dict] = {}
        for key, value in raw.items():
            if not isinstance(key, str) or not isinstance(value, dict):
                continue
            out[key] = copy.deepcopy(value)
        return out

    def _run_setup(
        self,
        *,
        profile: Profile,
        install_dir: Path,
        setup_inputs: dict[str, str],
        prepare_opts: dict[str, bool],
        ctx,
        job_id: str,
        unpacked_from: Optional[dict[str, str]] = None,
    ) -> tuple[dict[str, str], dict[str, str]]:
        _validate_required_prepare_options(profile, prepare_opts)
        main = profile.main_input()
        unpacked = {str(k): str(v) for k, v in (unpacked_from or {}).items()}
        paths_map = {k: Path(v) for k, v in setup_inputs.items() if isinstance(k, str) and isinstance(v, str)}
        active = profile.active_input_ids(paths_map)
        input_paths: dict[str, Path] = {}
        for spec in profile.inputs:
            if spec.role == "runtime" or spec.shared:
                continue
            if spec.id not in active:
                continue
            selected = setup_inputs.get(spec.id)
            if not selected:
                if not spec.optional:
                    raise SetupError(f"Choose '{spec.label}' first for this recomp.")
                continue
            selected_path = Path(selected)
            if spec.extract and selected_path.is_dir():
                input_paths[spec.id] = selected_path
                continue
            _validate_input(spec, selected_path, ctx)
            destination = spec.destination.strip().replace("\\", "/").strip("/")
            if destination:
                dest = install_dir / destination
                if not inside(dest, install_dir) or dest == install_dir:
                    raise SetupError("Invalid destination folder in recomplauncher.json.")
                dest.parent.mkdir(parents=True, exist_ok=True)
                _copy_destination_input(selected_path, dest, spec.label)
                setup_inputs[spec.id] = str(dest)
                input_paths[spec.id] = dest
                continue
            input_paths[spec.id] = selected_path
        if profile.needs_setup():
            for spec in profile.inputs:
                if not spec.extract or spec.id not in active:
                    continue
                source_value = unpacked.get(spec.id) or setup_inputs.get(spec.id)
                if not source_value:
                    continue
                source = Path(source_value)
                if source.is_dir():
                    # Already extracted earlier (e.g. a retry after an interrupted setup).
                    if spec.id in setup_inputs:
                        input_paths[spec.id] = Path(setup_inputs[spec.id])
                    continue
                if not source.is_file():
                    raise SetupError(f"The disc image for '{spec.label}' no longer exists.")
                _validate_input(spec, source, ctx)
                into = spec.into.strip().replace("\\", "/").strip("/")
                if into and (into.startswith("/") or ".." in Path(into).parts):
                    raise SetupError("Invalid extraction folder in recomplauncher.json.")
                dest = install_dir / into if into and into != "." else install_dir
                if dest != install_dir and dest.exists():
                    shutil.rmtree(dest, ignore_errors=True)
                ctx.phase("extract", f"Extracting disc ({spec.label})...")
                ctx.progress(0.0, "Extracting disc...")

                def extract_progress(done: int, total: int) -> None:
                    ctx.progress((done / total) if total else 0.0, "Extracting disc...")

                try:
                    extract_disc(
                        source,
                        spec.extract,
                        dest,
                        progress=extract_progress,
                        cancel=ctx.cancel_event,
                    )
                except ArchiveError as exc:
                    raise SetupError(f"Disc extraction failed: {exc}") from exc
                want = str((spec.check or {}).get("file") or "").strip()
                if want:
                    target = dest / want
                    if not target.is_file():
                        matches_case = [
                            p for p in dest.iterdir() if p.name.lower() == want.lower()
                        ] if dest.is_dir() else []
                        if not matches_case:
                            raise SetupError(
                                f"The disc was extracted, but it does not contain {want}. It may be a different disc."
                            )
                setup_inputs[spec.id] = str(dest)
                unpacked[spec.id] = str(source)
                input_paths[spec.id] = dest
                ctx.check_cancel()
        for spec in profile.inputs:
            if spec.id not in active or spec.role == "runtime" or spec.shared:
                continue
            source = input_paths.get(spec.id)
            if source is None:
                selected = setup_inputs.get(spec.id)
                if selected:
                    source = Path(selected)
            if source is None or not source.exists():
                continue
            if spec.shared_key == "wiiu.common-key":
                _store_shared_key(self.library_path, spec, source, ctx)
            if spec.into.strip() and not spec.extract and not spec.destination.strip():
                _place_into_input(source, install_dir, spec, ctx)
        game_path: Optional[Path] = None
        if main is not None:
            game_path = input_paths.get(main.id)
            if game_path is None and not main.optional:
                raise SetupError(f"Choose '{main.label}' first for this recomp.")
        if profile.prepare is None:
            return setup_inputs, unpacked
        ctx.phase("setup", profile.prepare.label or "Setup...")
        log_file = self.runtime_dir / "logs" / f"{job_id}-setup.log"
        log_file.parent.mkdir(parents=True, exist_ok=True)

        def on_progress(frac: float, text: str) -> None:
            ctx.progress(frac, text or profile.prepare.label or "Setup...")

        def on_log(line: str) -> None:
            if line.strip():
                ctx.log(line)

        result = run_prepare(
            profile,
            install_dir,
            game_path=game_path,
            input_paths=input_paths,
            prepare_opts=prepare_opts,
            cancel_event=ctx.cancel_event,
            log_file=log_file,
            on_progress=on_progress,
            on_log=on_log,
            os_name="linux",
        )
        if result.message:
            ctx.log(result.message)
        return setup_inputs, unpacked

    def update(
        self,
        recomp_id: str,
        *,
        target_tag: Optional[str],
        ctx,
        job_id: str,
        catalog: Optional[dict] = None,
        prepare_opts: Optional[dict[str, bool]] = None,
    ) -> dict:
        self._check_launcher_closed()
        lib = self._require_library()
        if lib.read_only_reason:
            raise LibraryError(lib.read_only_reason)
        prev = lib.installed.get(recomp_id)
        if not isinstance(prev, dict):
            raise RecompDeckError("This recomp is not installed.")
        if prev.get("local"):
            raise ReleaseError("A local build is not updated.")
        if prev.get("proton"):
            raise ReleaseError("Windows builds via Proton are not updated in this version.")
        if prev.get("pinned") and not target_tag:
            raise ReleaseError("This recomp is pinned to a version.")
        if catalog is None:
            catalog = self.catalog_service.get(force=False).data
        entry = self.catalog_service.entry(catalog, recomp_id)
        repo = str((entry or {}).get("repo") or prev.get("repo") or "")
        if not repo_ok(repo):
            raise ReleaseError("This recomp has no valid project reference.")
        old_path = prev.get("path")
        if not isinstance(old_path, str) or not Path(old_path).is_dir():
            raise ReleaseError("The install folder for this recomp no longer exists.")
        target = Path(old_path)

        ctx.phase("release", "Checking release...")
        rels = self.release_service.get_releases(repo, force=False, ttl=600)
        if not target_tag:
            checked = self.release_service.catalog_tag_for(entry, "linux")
            if checked and not same_tag(checked, str(prev.get("tag") or "")):
                if not any(same_tag(str(r.get("tag_name") or ""), checked) for r in rels.data):
                    try:
                        self.release_service.find_release(repo, rels.data, checked, offline=rels.offline)
                    except Exception:
                        pass
        if target_tag:
            rel = self.release_service.find_release(repo, rels.data, target_tag, offline=rels.offline)
            if rel is None:
                raise ReleaseError(f"Release {target_tag} is not available.")
            asset = self.release_service.build_asset(rel, entry, "linux", "x64")
            if asset is None:
                raise ReleaseError("This release has no Linux x64 build.")
        else:
            rel = self.release_service.choose_update(prev, entry, rels.data, os_name="linux", arch="x64")
            if rel is None:
                raise ReleaseError("No update available for this recomp.")
            asset = self.release_service.build_asset(rel, entry, "linux", "x64")
            if asset is None:
                raise ReleaseError("This update has no Linux x64 build.")
        if asset.get("digest") is None:
            files_entry = entry.get("files") if isinstance(entry, dict) else None
            linux_file = files_entry.get("linux") if isinstance(files_entry, dict) else None
            if isinstance(linux_file, dict) and linux_file.get("name") == asset.get("name"):
                asset = dict(asset)
                asset["digest"] = "sha256:" + str(linux_file.get("sha256") or "")
        tag = str(rel.get("tag_name") or "")
        ctx.log(f"Update {prev.get('name') or recomp_id}: {prev.get('tag')} -> {tag}")

        target_existed = target.exists()
        downloads, staging, rollback = self._work_dirs(target, job_id)
        download_path: Optional[Path] = None
        tx: Optional[FileTransaction] = None
        committed = False
        try:
            download_path, sha, size = self._download_asset(asset, repo, downloads, ctx, job_id)
            ctx.check_cancel()
            ctx.phase("unpack", "Extracting...")
            ctx.progress(0.0, "Extracting...")

            def unpack_progress(done: int, total: int) -> None:
                ctx.progress((done / total) if total else 0.0, "Extracting...")

            root, files = extract_release_archive(
                download_path,
                staging,
                progress=unpack_progress,
                cancel=ctx.cancel_event,
            )
            manifest = None
            manifest_path = root / "recomplauncher.json"
            if manifest_path.is_file():
                try:
                    loaded = json.loads(manifest_path.read_text(encoding="utf-8"))
                    manifest = loaded if isinstance(loaded, dict) else None
                except (OSError, ValueError):
                    manifest = None
            if manifest is None:
                manifest = manifest_from_catalog(entry or {}, tag)
            profile: Optional[Profile] = None
            if manifest is not None:
                profile = parse_profile(manifest)
                blocker = profile.install_blocker()
                if blocker and profile.prepare is not None:
                    raise UnsupportedProfile(blocker)
            setup_inputs = {
                str(k): str(v) for k, v in (prev.get("setup_inputs") or {}).items() if isinstance(k, str) and isinstance(v, str)
            }
            prepare_opts = _merge_prepare_opts(
                profile, prev.get("prepare_opts"), prepare_opts
            )
            exe = _detect_exe(root, files, profile, entry, prev.get("exe") if isinstance(prev.get("exe"), str) else None)
            if exe is None:
                exe = prev.get("exe") if isinstance(prev.get("exe"), str) else None
            old_files = [str(f) for f in (prev.get("files") or []) if isinstance(f, str)]
            new_set = set(files)
            dropped = [f for f in old_files if f not in new_set and _safe_rel(f)]
            configured_games = self._configured_games(prev, profile)
            setup_by_game: dict[str, bool] = {}
            if profile is not None and configured_games:
                for gid in configured_games:
                    scoped = profile.scoped_for_game(gid)
                    setup_by_game[gid] = self._needs_setup_for_update(
                        prev, scoped, tag, setup_inputs, game_id=gid
                    )
                will_setup = any(setup_by_game.values())
            else:
                will_setup = self._needs_setup_for_update(prev, profile, tag, setup_inputs)
            if will_setup:
                _validate_required_prepare_options(profile, prepare_opts)
            rec = self._entry_for_install(
                recomp_id=recomp_id,
                prev=prev,
                entry=entry,
                repo=repo,
                release=rel,
                asset=asset,
                target=target,
                files=files,
                exe=exe,
                sha=sha,
                size=size,
                manifest=manifest,
                profile=profile,
                setup_inputs=setup_inputs,
                prepare_opts=prepare_opts,
                will_setup=will_setup,
            )
            if configured_games:
                games_map = self._package_games_map(rec)
                for gid in configured_games:
                    played = games_map.setdefault(gid, {})
                    if setup_by_game.get(gid):
                        played["set_up"] = str(played.get("set_up") or "")
                        played["build_cut"] = False
                    else:
                        played["set_up"] = tag
                        played["build_cut"] = False
                rec["games"] = games_map
            ctx.check_cancel()
            self._check_launcher_closed()
            if self.path_in_use_check(target):
                raise BusyError("This recomp is still running. Close the game before updating.")
            ctx.phase("apply", "Replacing files...")
            ctx.progress(0.0, "Replacing files...")
            tx = FileTransaction(target, root, files, dropped, rollback, target_existed=target_existed)
            tx.apply()
            ctx.progress(0.8, "Updating library.json...")
            self._save_entry(recomp_id, rec, target=target, ctx=ctx)
            tx.commit()
            committed = True
            if profile is not None and configured_games:
                unpacked_base = rec.get("unpacked_from") if isinstance(rec.get("unpacked_from"), dict) else {}
                for gid in configured_games:
                    if not setup_by_game.get(gid):
                        continue
                    scoped = profile.scoped_for_game(gid)
                    if scoped is None:
                        continue
                    try:
                        updated_inputs, unpacked = self._run_setup(
                            profile=scoped,
                            install_dir=target,
                            setup_inputs=rec.get("setup_inputs") if isinstance(rec.get("setup_inputs"), dict) else setup_inputs,
                            prepare_opts=prepare_opts,
                            ctx=ctx,
                            job_id=job_id,
                            unpacked_from=unpacked_base,
                        )
                    except Exception:
                        self._mark_setup_unfinished(
                            recomp_id, rec, target, game_id=gid, ctx=ctx
                        )
                        raise
                    rec["setup_inputs"] = updated_inputs
                    if unpacked:
                        unpacked_base = unpacked
                        rec["unpacked_from"] = unpacked
                    games_map = self._package_games_map(rec)
                    played = games_map.setdefault(gid, {})
                    played["set_up"] = tag
                    played["build_cut"] = False
                    rec["games"] = games_map
                    self._save_entry(recomp_id, rec, target=target, ctx=ctx)
                    ctx.log(f"Setup after update complete ({gid}).")
                rec["set_up"] = tag
                rec["build_cut"] = False
                self._save_entry(recomp_id, rec, target=target, ctx=ctx)
            elif will_setup and profile is not None:
                try:
                    updated_inputs, unpacked = self._run_setup(
                        profile=profile,
                        install_dir=target,
                        setup_inputs=setup_inputs,
                        prepare_opts=prepare_opts,
                        ctx=ctx,
                        job_id=job_id,
                        unpacked_from=prev.get("unpacked_from") if isinstance(prev.get("unpacked_from"), dict) else None,
                    )
                except Exception:
                    self._mark_setup_unfinished(recomp_id, rec, target, ctx=ctx)
                    raise
                rec["setup_inputs"] = updated_inputs
                if unpacked:
                    rec["unpacked_from"] = unpacked
                rec["set_up"] = tag
                rec["build_cut"] = False
                self._save_entry(recomp_id, rec, target=target, ctx=ctx)
                ctx.log("Setup after update complete.")
            ctx.phase("done", "Update complete.")
            ctx.progress(1.0, "Update complete.")
            return {"id": recomp_id, "tag": tag, "previous_tag": prev.get("tag")}
        except Exception:
            if tx is not None and not committed:
                tx.rollback()
            raise
        finally:
            self._cleanup_work(
                target,
                job_id,
                download_path,
            )

    def _add_game_to_existing(
        self,
        app_id: str,
        prev: dict,
        entry: Optional[dict],
        *,
        input_path: Optional[str],
        input_paths: Optional[dict[str, str]],
        prepare_opts: Optional[dict[str, bool]],
        ctx,
        job_id: str,
        input_sources: Optional[dict[str, dict]],
        game_id: Optional[str],
    ) -> dict:
        target_value = prev.get("path")
        if not isinstance(target_value, str) or not Path(target_value).is_dir():
            raise RecompDeckError("The install folder for this recomp no longer exists.")
        target = Path(target_value)
        manifest = prev.get("release_file")
        if not isinstance(manifest, dict):
            manifest = manifest_from_catalog(entry or {}, str(prev.get("tag") or ""))
        if not isinstance(manifest, dict):
            raise RecompDeckError("This recomp does not support multiple games.")
        profile = parse_profile(manifest)
        blocker = profile.install_blocker()
        if blocker:
            raise UnsupportedProfile(blocker)
        if not profile.is_pack():
            raise RecompDeckError("This recomp is already installed.")
        provided = dict(input_paths or {})
        selected_game = self._resolve_pack_game(profile, game_id, provided)
        full_game_id = selected_game.lead_id
        games_map = self._package_games_map(prev)
        if full_game_id in games_map:
            raise RecompDeckError("This game is already installed.")
        scoped = profile.scoped_for_game(selected_game.id)
        if scoped is None:
            raise SetupError("This game is not part of the installed recomp.")
        existing = {
            str(k): str(v)
            for k, v in (prev.get("setup_inputs") or {}).items()
            if isinstance(k, str) and isinstance(v, str)
        }
        new_inputs: dict[str, str] = {}
        main = scoped.main_input()
        if main is not None:
            selected = provided.get(main.id)
            if not selected:
                selected = input_path
            if not selected and len(provided) == 1:
                selected = next(iter(provided.values()))
            if not selected:
                raise SetupError(f"Choose '{main.label}' first for this recomp.")
            chosen = Path(selected)
            _validate_input(main, chosen, ctx)
            new_inputs[main.id] = str(chosen)
        for key, value in provided.items():
            if not isinstance(key, str) or not isinstance(value, str) or not value:
                continue
            if main is not None and key == main.id:
                continue
            spec = scoped.input(key)
            if spec is None or not spec.picked or spec.role == "runtime" or spec.shared:
                continue
            candidate_path = Path(value)
            _validate_input(spec, candidate_path, ctx)
            new_inputs[key] = str(candidate_path)
        active = scoped.active_input_ids({k: Path(v) for k, v in new_inputs.items()})
        for spec in scoped.inputs:
            if spec.role == "runtime" or spec.shared:
                continue
            if spec.id in active and spec.picked and not spec.optional and spec.id not in new_inputs:
                raise SetupError(f"Choose '{spec.label}' first for this recomp.")
        merged_inputs = dict(existing)
        merged_inputs.update(new_inputs)
        prepare_opts_value = _merge_prepare_opts(profile, prev.get("prepare_opts"), prepare_opts)
        will_setup = bool(scoped.needs_setup())
        if will_setup:
            _validate_required_prepare_options(profile, prepare_opts_value)
        tag = str(prev.get("tag") or "")
        rec = copy.deepcopy(prev)
        rec["setup_inputs"] = merged_inputs
        rec["prepare_opts"] = prepare_opts_value
        played = games_map.setdefault(full_game_id, {})
        played.setdefault("played_secs", 0)
        played.setdefault("last_played", 0)
        played.setdefault("sessions", [])
        played["set_up"] = "" if will_setup else tag
        played["build_cut"] = False
        rec["games"] = games_map
        if isinstance(input_sources, dict) and input_sources:
            sources = rec.get("input_sources") if isinstance(rec.get("input_sources"), dict) else {}
            sources = copy.deepcopy(sources)
            for key, value in input_sources.items():
                if isinstance(key, str) and key and isinstance(value, dict):
                    sources[key] = copy.deepcopy(value)
            rec["input_sources"] = sources
        self._save_entry(app_id, rec, target=target, ctx=ctx)
        if will_setup:
            try:
                updated_inputs, unpacked = self._run_setup(
                    profile=scoped,
                    install_dir=target,
                    setup_inputs=merged_inputs,
                    prepare_opts=prepare_opts_value,
                    ctx=ctx,
                    job_id=job_id,
                    unpacked_from=rec.get("unpacked_from") if isinstance(rec.get("unpacked_from"), dict) else None,
                )
            except Exception:
                self._mark_setup_unfinished(
                    app_id, rec, target, game_id=full_game_id, ctx=ctx
                )
                raise
            rec["setup_inputs"] = updated_inputs
            if unpacked:
                rec["unpacked_from"] = unpacked
            games_map = self._package_games_map(rec)
            played = games_map.setdefault(full_game_id, {})
            played["set_up"] = tag
            played["build_cut"] = False
            rec["games"] = games_map
            self._save_entry(app_id, rec, target=target, ctx=ctx)
            ctx.log("Setup complete for the added game.")
        return {
            "id": app_id,
            "tag": tag,
            "path": str(target),
            "game_id": full_game_id,
            "full_id": f"{app_id}--{full_game_id}",
            "added_game": True,
        }

    def install(
        self,
        app_id: str,
        *,
        input_path: Optional[str],
        input_paths: Optional[dict[str, str]],
        prepare_opts: Optional[dict[str, bool]],
        ctx,
        job_id: str,
        catalog: Optional[dict] = None,
        input_sources: Optional[dict[str, dict]] = None,
        game_id: Optional[str] = None,
    ) -> dict:
        self._check_launcher_closed()
        lib = self._require_library()
        if lib.read_only_reason:
            raise LibraryError(lib.read_only_reason)
        if catalog is None:
            catalog = self.catalog_service.get(force=False).data
        entry = self.catalog_service.entry(catalog, app_id)
        prev = lib.installed.get(app_id)
        if isinstance(prev, dict):
            return self._add_game_to_existing(
                app_id,
                prev,
                entry,
                input_path=input_path,
                input_paths=input_paths,
                prepare_opts=prepare_opts,
                ctx=ctx,
                job_id=job_id,
                input_sources=input_sources,
                game_id=game_id,
            )
        if entry is None:
            raise RecompDeckError("This recomp is not in the catalog.")
        repo = str(entry.get("repo") or "")
        if not repo_ok(repo):
            raise ReleaseError("This recomp has no valid project reference.")
        systems = entry.get("systems")
        if isinstance(systems, list) and "linux" not in systems:
            raise ReleaseError("This recomp has no Linux build according to the catalog.")
        library_dir = lib.settings.get("library_dir")
        if not isinstance(library_dir, str) or not library_dir:
            raise LibraryError("RecompLauncher has no library folder configured.")
        target = Path(library_dir) / folder_name(app_id)
        if target.exists():
            raise RecompDeckError(f"Target folder already exists: {target.name}. Move or remove it first.")
        ctx.phase("release", "Checking release...")
        rels = self.release_service.get_releases(repo, force=False, ttl=600)
        rel, asset = self.release_service.choose_install_release(entry, rels.data, os_name="linux", arch="x64")
        if asset.get("digest") is None:
            files_entry = entry.get("files")
            linux_file = files_entry.get("linux") if isinstance(files_entry, dict) else None
            if isinstance(linux_file, dict) and linux_file.get("name") == asset.get("name"):
                asset = dict(asset)
                asset["digest"] = "sha256:" + str(linux_file.get("sha256") or "")
        tag = str(rel.get("tag_name") or "")
        ctx.log(f"Installation {entry.get('name') or app_id} ({tag})")
        downloads, staging, rollback = self._work_dirs(target, job_id)
        download_path: Optional[Path] = None
        tx: Optional[FileTransaction] = None
        committed = False
        try:
            download_path, sha, size = self._download_asset(asset, repo, downloads, ctx, job_id)
            ctx.check_cancel()
            ctx.phase("unpack", "Extracting...")
            ctx.progress(0.0, "Extracting...")

            def unpack_progress(done: int, total: int) -> None:
                ctx.progress((done / total) if total else 0.0, "Extracting...")

            root, files = extract_release_archive(
                download_path,
                staging,
                progress=unpack_progress,
                cancel=ctx.cancel_event,
            )
            manifest = None
            manifest_path = root / "recomplauncher.json"
            if manifest_path.is_file():
                try:
                    loaded = json.loads(manifest_path.read_text(encoding="utf-8"))
                    manifest = loaded if isinstance(loaded, dict) else None
                except (OSError, ValueError):
                    manifest = None
            if manifest is None:
                manifest = manifest_from_catalog(entry, tag)
            profile: Optional[Profile] = None
            active_profile: Optional[Profile] = None
            selected_game: Optional[GameSpec] = None
            full_game_id: Optional[str] = None
            setup_inputs: dict[str, str] = {}
            chosen_input: Optional[Path] = None
            if manifest is not None:
                profile = parse_profile(manifest)
                blocker = profile.install_blocker()
                if blocker:
                    raise UnsupportedProfile(blocker)
                provided = input_paths if isinstance(input_paths, dict) else {}
                active_profile = profile
                if profile.is_pack():
                    selected_game = self._resolve_pack_game(profile, game_id, provided)
                    full_game_id = selected_game.lead_id
                    active_profile = profile.scoped_for_game(selected_game.id)
                    if active_profile is None:
                        raise SetupError("The selected game is not part of this recomp.")
                main = active_profile.main_input()
                if main is not None:
                    selected = provided.get(main.id)
                    if not selected:
                        selected = input_path
                    if not selected and len(provided) == 1:
                        selected = next(iter(provided.values()))
                    if not selected:
                        raise SetupError(f"Choose '{main.label}' first for this recomp.")
                    chosen_input = Path(selected)
                    _validate_input(main, chosen_input, ctx)
                    setup_inputs[main.id] = str(chosen_input)
                for key, value in provided.items():
                    if not isinstance(key, str) or not isinstance(value, str) or not value:
                        continue
                    if main is not None and key == main.id:
                        continue
                    spec = active_profile.input(key)
                    if spec is None or not spec.picked or spec.role == "runtime" or spec.shared:
                        continue
                    candidate_path = Path(value)
                    _validate_input(spec, candidate_path, ctx)
                    setup_inputs[key] = str(candidate_path)
                active = active_profile.active_input_ids({k: Path(v) for k, v in setup_inputs.items()})
                for spec in active_profile.inputs:
                    if spec.role == "runtime" or spec.shared:
                        continue
                    if spec.id in active and spec.picked and not spec.optional and spec.id not in setup_inputs:
                        raise SetupError(f"Choose '{spec.label}' first for this recomp.")
            prepare_opts_value = _merge_prepare_opts(profile, prepare_opts)
            exe = _detect_exe(root, files, profile, entry, None)
            if exe is None and profile is not None and profile.start is not None:
                raise ReleaseError("The start program from recomplauncher.json was not found in the release.")
            will_setup = bool(active_profile is not None and active_profile.needs_setup())
            if will_setup:
                _validate_required_prepare_options(active_profile, prepare_opts_value)
            rec = self._entry_for_install(
                recomp_id=app_id,
                prev=None,
                entry=entry,
                repo=repo,
                release=rel,
                asset=asset,
                target=target,
                files=files,
                exe=exe,
                sha=sha,
                size=size,
                manifest=manifest,
                profile=profile,
                setup_inputs=setup_inputs,
                prepare_opts=prepare_opts_value,
                will_setup=will_setup,
            )
            if full_game_id is not None:
                rec["games"] = {
                    full_game_id: {
                        "played_secs": 0,
                        "last_played": 0,
                        "sessions": [],
                        "set_up": "" if will_setup else str(rel.get("tag_name") or ""),
                        "build_cut": False,
                    }
                }
            if isinstance(input_sources, dict) and input_sources:
                clean_sources: dict[str, dict] = {}
                for key, value in input_sources.items():
                    if isinstance(key, str) and key and isinstance(value, dict):
                        clean_sources[key] = copy.deepcopy(value)
                if clean_sources:
                    rec["input_sources"] = clean_sources
            ctx.check_cancel()
            self._check_launcher_closed()
            ctx.phase("apply", "Installing...")
            ctx.progress(0.0, "Installing...")
            tx = FileTransaction(target, root, files, [], rollback, target_existed=False)
            tx.apply()
            ctx.progress(0.8, "Updating library.json...")
            self._save_entry(app_id, rec, target=target, ctx=ctx)
            tx.commit()
            committed = True
            if will_setup and active_profile is not None:
                try:
                    updated_inputs, unpacked = self._run_setup(
                        profile=active_profile,
                        install_dir=target,
                        setup_inputs=setup_inputs,
                        prepare_opts=prepare_opts_value,
                        ctx=ctx,
                        job_id=job_id,
                    )
                except Exception:
                    self._mark_setup_unfinished(
                        app_id, rec, target, game_id=full_game_id, ctx=ctx
                    )
                    raise
                rec["setup_inputs"] = updated_inputs
                if unpacked:
                    rec["unpacked_from"] = unpacked
                rec["set_up"] = tag
                rec["build_cut"] = False
                if full_game_id is not None:
                    games_map = self._package_games_map(rec)
                    played = games_map.setdefault(full_game_id, {})
                    played["set_up"] = tag
                    played["build_cut"] = False
                    rec["games"] = games_map
                self._save_entry(app_id, rec, target=target, ctx=ctx)
                ctx.log("Setup complete.")
            ctx.phase("done", "Installation complete.")
            ctx.progress(1.0, "Installation complete.")
            result = {"id": app_id, "tag": tag, "path": str(target)}
            if full_game_id is not None:
                result["game_id"] = full_game_id
                result["full_id"] = f"{app_id}--{full_game_id}"
            return result
        except Exception:
            if tx is not None and not committed:
                tx.rollback()
            raise
        finally:
            self._cleanup_work(target, job_id, download_path)
