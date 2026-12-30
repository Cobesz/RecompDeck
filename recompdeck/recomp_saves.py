"""RecompLauncher-compatible save snapshots and RomM transfer helpers."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import socket
import time
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Optional

from . import checksums
from .manifest import manifest_from_catalog
from .errors import Cancelled, SaveSyncError
from .util import folder_name

RECOMP_SAVE_EMULATOR = "recompdeck-recomp"
RECOMP_SAVE_SLOT_PREFIX = "recompdeck-recomp-"
MAX_FILE_BYTES = 64 * 1024 * 1024
MAX_SNAPSHOT_BYTES = 256 * 1024 * 1024
MAX_FILES = 20_000
MAX_WALK_ENTRIES = 250_000
MAX_WALK_SECONDS = 20
BIN_SAVE_MAX = 16 * 1024 * 1024
MAX_SAVE_UPLOAD_BYTES = 256 * 1024 * 1024

NOT_SAVES = {
    ".iso", ".cue", ".chd", ".cso", ".gcm", ".rvz", ".wbfs", ".wad", ".nsp",
    ".xci", ".nup", ".xex", ".xbe", ".z64", ".n64", ".v64", ".sfc", ".smc",
    ".gba", ".nds", ".3ds", ".elf", ".rpx", ".exe", ".dll", ".so", ".pdb",
    ".msi", ".zip", ".7z", ".rar", ".appimage", ".log", ".tmp", ".dmp", ".mp4",
    ".mkv",
}
NOT_SAVE_DIRS = {
    "mods", "shadercache", "shader_cache", "shaders", "cache", "caches",
    "logs", "log", "crashdumps", "dumps", "screenshots", ".backups",
    "texture_packs", "textures", "packs", "temp", "tmp",
    ".recomplauncher-game-update", ".recompos",
}
PLACEHOLDER_RE = re.compile(r"\{([A-Za-z0-9_]+)\}")


@dataclass
class ResolvedSpot:
    template: str
    source: str
    path: Path
    kind: str  # folder, file, pattern

    def public(self) -> dict[str, Any]:
        try:
            exists = self.path.exists()
        except OSError:
            exists = False
        return {
            "template": self.template,
            "source": self.source,
            "path": str(self.path),
            "kind": self.kind,
            "exists": bool(exists),
        }


@dataclass
class SavePlan:
    status: str  # ready, unknown, unsupported
    reason: Optional[str] = None
    source: Optional[str] = None
    spots: list[ResolvedSpot] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def public(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "reason": self.reason,
            "source": self.source,
            "spots": [spot.public() for spot in self.spots],
            "warnings": list(self.warnings),
        }


def _env_dict(env: Optional[Mapping[str, str]]) -> dict[str, str]:
    return dict(os.environ if env is None else env)


def _home(env: Mapping[str, str]) -> Path:
    return Path(env.get("HOME") or Path.home())


def _placeholders(env: Mapping[str, str], install: Path) -> dict[str, Path]:
    home = _home(env)
    local = Path(env.get("XDG_DATA_HOME") or str(home / ".local" / "share"))
    config = Path(env.get("XDG_CONFIG_HOME") or str(home / ".config"))
    return {
        "install": install,
        "data": install / "recompdata",
        "local": local,
        "config": config,
        "home": home,
        "documents": home / "Documents",
        "appdata": local,
    }


def resolve_template(template: str, install: Path, env: Optional[Mapping[str, str]] = None) -> Path:
    env_map = _env_dict(env)
    values = _placeholders(env_map, Path(install))
    text = str(template or "").strip()
    if not text:
        raise SaveSyncError("The save location is empty.")
    unknown = sorted({name for name in PLACEHOLDER_RE.findall(text) if name not in values})
    if unknown:
        raise SaveSyncError(
            "Unsupported save placeholder: " + ", ".join("{" + name + "}" for name in unknown)
        )
    for name, value in values.items():
        text = text.replace("{" + name + "}", str(value))
    if not text or "\x00" in text:
        raise SaveSyncError("The save location is not valid.")
    raw = Path(text)
    if not raw.is_absolute():
        raise SaveSyncError("The save location must be an absolute path.")
    if any(part == ".." for part in raw.parts):
        raise SaveSyncError("The save location contains an unsafe path segment.")
    home = values["home"]
    try:
        resolved = raw.resolve(strict=False)
        home_resolved = home.resolve(strict=False)
    except OSError as exc:
        raise SaveSyncError(f"The save location could not be resolved: {exc}") from exc
    if resolved == home_resolved or resolved == Path("/") or resolved == Path.home().resolve():
        raise SaveSyncError("The save location points to a shared home or drive root.")
    return raw


def _string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for item in value:
        if isinstance(item, str) and item.strip():
            out.append(item.strip())
    return out


def _entry_path(entry: Mapping[str, Any]) -> Path:
    raw = str(entry.get("path") or "").strip()
    if not raw:
        raise SaveSyncError("This recomp has no installation folder.")
    return Path(raw).expanduser()


def _manifest_saves(manifest: object) -> list[str]:
    if not isinstance(manifest, dict):
        return []
    return _string_list(manifest.get("saves"))


def _manifest_save_templates(manifest: object) -> list[str]:
    """Shared release saves plus each game's own saves, without duplicates."""
    if not isinstance(manifest, dict):
        return []
    out = list(_manifest_saves(manifest))
    games = manifest.get("games")
    if isinstance(games, list):
        for game in games:
            if not isinstance(game, dict):
                continue
            for template in _string_list(game.get("saves")):
                if template not in out:
                    out.append(template)
    return out


def _has_per_game_saves(*manifests: object) -> bool:
    for manifest in manifests:
        if not isinstance(manifest, dict):
            continue
        games = manifest.get("games")
        if isinstance(games, list):
            for game in games:
                if isinstance(game, dict) and _string_list(game.get("saves")):
                    return True
        launcher = manifest.get("launcher")
        if isinstance(launcher, dict):
            games = launcher.get("games")
            if isinstance(games, list):
                for game in games:
                    if isinstance(game, dict) and _string_list(game.get("saves")):
                        return True
    return False


def _release_manifest(entry: Mapping[str, Any]) -> Optional[dict[str, Any]]:
    rel = entry.get("release_file")
    if isinstance(rel, dict):
        return rel
    try:
        path = _entry_path(entry) / "recomplauncher.json"
        if path.is_file():
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                return loaded
    except (OSError, ValueError):
        pass
    return None


def _catalog_manifest(catalog_entry: Optional[Mapping[str, Any]]) -> Optional[dict[str, Any]]:
    if not isinstance(catalog_entry, Mapping):
        return None
    try:
        return manifest_from_catalog(dict(catalog_entry))
    except Exception:
        return None


def _spot_kind(template: str, resolved: Path) -> str:
    last = template.rstrip("/\\").split("/")[-1].split("\\")[-1]
    if "*" in last:
        return "pattern"
    try:
        if resolved.is_file():
            return "file"
        if resolved.is_dir():
            return "folder"
    except OSError:
        pass
    return "file" if "." in last and not last.endswith(".") else "folder"


def resolve_save_plan(
    entry: Mapping[str, Any],
    catalog_entry: Optional[Mapping[str, Any]] = None,
    env: Optional[Mapping[str, str]] = None,
) -> SavePlan:
    """Resolve RecompLauncher's save places for an installed recomp."""
    env_map = _env_dict(env)
    try:
        install = _entry_path(entry)
    except SaveSyncError as exc:
        return SavePlan(status="unknown", reason=str(exc))
    if entry.get("proton") is True:
        return SavePlan(
            status="unsupported",
            reason="Windows/Proton recomp saves are not supported yet.",
        )
    release_manifest = _release_manifest(entry)
    catalog_manifest = _catalog_manifest(catalog_entry)

    dev_saves = _manifest_save_templates(release_manifest)
    if not dev_saves:
        dev_saves = _manifest_save_templates(catalog_manifest)
        if dev_saves:
            source = "catalog"
        else:
            source = None
    else:
        source = "developer"
    if not dev_saves and isinstance(catalog_entry, Mapping):
        direct = _string_list(catalog_entry.get("saves"))
        if direct:
            dev_saves = direct
            source = "catalog"

    templates: list[tuple[str, str]] = []
    if dev_saves:
        templates = [(template, source or "catalog") for template in dev_saves]
        override = str(entry.get("save_override") or "").strip()
        own_setup = str(entry.get("mode") or "easy").strip().lower() == "own"
        if override and len(templates) == 1 and own_setup:
            templates = [(override, "player")]
    else:
        player: list[str] = []
        for key in ("save_place", "more_save_places"):
            value = entry.get(key)
            if isinstance(value, str):
                values = [value]
            else:
                values = _string_list(value)
            for item in values:
                item = item.strip()
                if item and item not in player:
                    player.append(item)
        templates = [(item, "player") for item in player]

    if not templates:
        return SavePlan(
            status="unknown",
            reason=(
                "RecompLauncher doesn't know where this recomp saves. Open its Saves "
                "tab, pick a folder, then refresh."
            ),
            source="unknown",
        )

    spots: list[ResolvedSpot] = []
    warnings: list[str] = []
    for template, spot_source in templates:
        try:
            resolved = resolve_template(template, install, env_map)
        except SaveSyncError as exc:
            return SavePlan(status="unsupported", reason=str(exc), source=spot_source)
        spots.append(
            ResolvedSpot(
                template=template,
                source=spot_source,
                path=resolved,
                kind=_spot_kind(template, resolved),
            )
        )
    return SavePlan(status="ready", source=source or "player", spots=spots, warnings=warnings)


def _wild(pattern: str, name: str) -> bool:
    pat = pattern.casefold()
    value = name.casefold()
    parts = pat.split("*")
    if len(parts) == 1:
        return pat == value
    rest = value
    for index, part in enumerate(parts):
        if index == 0:
            if not rest.startswith(part):
                return False
            rest = rest[len(part) :]
        elif index == len(parts) - 1:
            return rest.endswith(part)
        else:
            pos = rest.find(part)
            if pos < 0:
                return False
            rest = rest[pos + len(part) :]
    return True


def is_save_file_name(name: str, size: int) -> bool:
    low = name.casefold()
    if low.startswith(".recomplauncher-input-"):
        return False
    if size > MAX_FILE_BYTES:
        return False
    if low.endswith(".bin") and size > BIN_SAVE_MAX:
        return False
    return not any(low.endswith(ext) for ext in NOT_SAVES)


def _safe_rel(rel: str) -> bool:
    if not rel or rel.startswith("/") or "\\" in rel or ":" in rel:
        return False
    parts = rel.split("/")
    return all(part not in ("", ".", "..") for part in parts)


def _release_names(entry: Mapping[str, Any]) -> set[str]:
    raw = entry.get("files")
    if not isinstance(raw, list):
        return set()
    out: set[str] = set()
    for item in raw:
        if isinstance(item, str) and item:
            out.add(item.replace("\\", "/").casefold())
    return out


def scan_save_files(
    plan: SavePlan,
    entry: Mapping[str, Any],
    env: Optional[Mapping[str, str]] = None,
) -> list[dict[str, Any]]:
    """Scan current save files using RecompLauncher's safety rules."""
    if plan.status != "ready":
        return []
    release = _release_names(entry)
    install_path = _entry_path(entry)
    out: list[dict[str, Any]] = []
    started = time.monotonic()
    seen_count = 0

    def add(spot_index: int, rel: str, path: Path, size: int) -> None:
        if not _safe_rel(rel):
            return
        try:
            stat = path.lstat()
        except OSError:
            return
        if path.is_symlink() or not path.is_file():
            return
        if not is_save_file_name(path.name, size):
            return
        if rel.casefold() in release and path.parent == install_path:
            return
        if len(out) >= MAX_FILES:
            raise SaveSyncError("This recomp has too many save files to sync.")
        out.append(
            {
                "spot": spot_index,
                "rel": rel,
                "path": str(path),
                "size": int(size),
                "modified_at": int(stat.st_mtime),
            }
        )

    for spot_index, spot in enumerate(plan.spots):
        root = spot.path
        last = root.name
        if spot.kind == "pattern" or "*" in last:
            directory = root.parent
            try:
                entries = sorted(directory.iterdir(), key=lambda p: p.name.casefold())
            except OSError:
                entries = []
            for entry_path in entries:
                try:
                    if entry_path.is_symlink() or not entry_path.is_file():
                        continue
                    size = entry_path.stat().st_size
                except OSError:
                    continue
                if _wild(last, entry_path.name) and is_save_file_name(entry_path.name, size):
                    add(spot_index, entry_path.name, entry_path, size)
            continue
        try:
            if root.is_symlink():
                continue
            if root.is_file():
                size = root.stat().st_size
                if is_save_file_name(last, size):
                    add(spot_index, last, root, size)
                continue
            if not root.is_dir():
                continue
        except OSError:
            continue
        rel_install = spot.template.startswith("{install}")
        try:
            is_install = root.resolve(strict=False) == install_path.resolve(strict=False)
        except OSError:
            is_install = False
        stack: list[tuple[Path, int]] = [(root, 0)]
        spot_total = 0
        while stack:
            directory, depth = stack.pop()
            try:
                children = list(os.scandir(directory))
            except OSError:
                continue
            for child in children:
                seen_count += 1
                if seen_count > MAX_WALK_ENTRIES or time.monotonic() - started > MAX_WALK_SECONDS:
                    raise SaveSyncError("The save folder is too large to scan safely.")
                name = child.name
                try:
                    if child.is_symlink():
                        continue
                    if child.is_dir(follow_symlinks=False):
                        if depth < 16 and name.casefold() not in NOT_SAVE_DIRS:
                            stack.append((Path(child.path), depth + 1))
                        continue
                    if not child.is_file(follow_symlinks=False):
                        continue
                    stat = child.stat(follow_symlinks=False)
                except OSError:
                    continue
                if not is_save_file_name(name, stat.st_size):
                    continue
                rel = Path(child.path).relative_to(root).as_posix()
                if not _safe_rel(rel):
                    continue
                if rel_install and is_install and rel.casefold() in release:
                    continue
                spot_total += int(stat.st_size)
                if spot_total > MAX_SNAPSHOT_BYTES:
                    raise SaveSyncError(
                        "The save data is larger than RecompDeck can upload (256 MB)."
                    )
                add(spot_index, rel, Path(child.path), int(stat.st_size))
    out.sort(key=lambda item: (item["spot"], item["rel"].casefold()))
    return out


def snapshot_hash(infos: Iterable[Mapping[str, Any]]) -> str:
    lines = [
        f"{int(item.get('spot') or 0)}\t{str(item.get('rel') or '')}\t{str(item.get('sha256') or '')}"
        for item in infos
    ]
    lines.sort()
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest() if lines else ""


def _device_name() -> str:
    try:
        name = socket.gethostname().strip()
    except OSError:
        name = ""
    if not name or name.casefold() in ("localhost", "localhost.localdomain"):
        return "This PC"
    return name[:40]


def build_save_set(
    plan: SavePlan,
    entry: Mapping[str, Any],
    env: Optional[Mapping[str, str]] = None,
) -> dict[str, Any]:
    """Collect current save files with per-file checksums and the RecompLauncher set hash."""
    files = scan_save_files(plan, entry, env)
    infos: list[dict[str, Any]] = []
    for item in files:
        path = Path(item["path"])
        if path.is_symlink() or not path.is_file():
            raise SaveSyncError("A save file changed or is not a regular file.")
        try:
            digest = checksums.sha256_file(path)
        except OSError as exc:
            raise SaveSyncError(f"A save file could not be read: {exc}") from exc
        infos.append(
            {
                "spot": int(item["spot"]),
                "rel": str(item["rel"]),
                "size": int(item["size"]),
                "sha256": digest,
            }
        )
    clean_files = [{**item, "sha256": info["sha256"]} for item, info in zip(files, infos)]
    return {"files": clean_files, "infos": infos, "hash": snapshot_hash(infos)}


def create_snapshot(
    recomp_id: str,
    plan: SavePlan,
    entry: Mapping[str, Any],
    target: Path,
    env: Optional[Mapping[str, str]] = None,
) -> dict[str, Any]:
    data = build_save_set(plan, entry, env)
    files = data["files"]
    infos = data["infos"]
    if not files:
        raise SaveSyncError("No local save files found for this recomp.")
    total_size = sum(int(item["size"]) for item in files)
    if total_size > MAX_SNAPSHOT_BYTES:
        raise SaveSyncError("The save data is larger than RecompDeck can upload (256 MB).")
    manifest = {
        "format": 1,
        "game": str(recomp_id),
        "made": int(time.time()),
        "device": _device_name(),
        "played": int(entry.get("played_secs") or 0),
        "hash": data["hash"],
        "spots": [spot.template for spot in plan.spots],
        "files": infos,
    }
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(target.parent, 0o700)
    except OSError:
        pass
    part = target.with_name(target.name + ".part")
    try:
        with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("rlsave.json", json.dumps(manifest, indent=2))
            for item in files:
                path = Path(item["path"])
                if path.is_symlink() or not path.is_file():
                    raise SaveSyncError("A save file changed while creating the snapshot.")
                if checksums.sha256_file(path) != item["sha256"]:
                    raise SaveSyncError("A save file changed while creating the snapshot.")
                archive.write(path, f"{int(item['spot'])}/{item['rel']}")
        os.replace(part, target)
        os.chmod(target, 0o600)
    except Exception:
        try:
            part.unlink()
        except OSError:
            pass
        raise
    return {
        "path": str(target),
        "manifest": manifest,
        "hash": manifest["hash"],
        "file_count": len(infos),
        "size": target.stat().st_size,
    }


def read_snapshot_manifest(zip_path: Path) -> dict[str, Any]:
    path = Path(zip_path)
    try:
        with zipfile.ZipFile(path) as archive:
            try:
                raw = archive.read("rlsave.json")
            except KeyError as exc:
                raise SaveSyncError("This zip is not a RecompDeck save snapshot.") from exc
    except (OSError, zipfile.BadZipFile) as exc:
        raise SaveSyncError(f"The save snapshot could not be read: {exc}") from exc
    try:
        manifest = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise SaveSyncError("The save snapshot manifest is not valid.") from exc
    if not isinstance(manifest, dict) or manifest.get("format") != 1:
        raise SaveSyncError("Unsupported save snapshot format.")
    spots = manifest.get("spots")
    files = manifest.get("files")
    if not isinstance(spots, list) or not all(isinstance(item, str) for item in spots):
        raise SaveSyncError("The save snapshot has an invalid save place list.")
    if not isinstance(files, list) or not files:
        raise SaveSyncError("The save snapshot contains no save files.")
    total = 0
    seen: set[tuple[int, str]] = set()
    clean_files: list[dict[str, Any]] = []
    for item in files:
        if not isinstance(item, dict):
            raise SaveSyncError("The save snapshot has invalid file metadata.")
        try:
            spot = int(item.get("spot"))
            size = int(item.get("size"))
        except (TypeError, ValueError) as exc:
            raise SaveSyncError("The save snapshot has invalid file metadata.") from exc
        rel = str(item.get("rel") or "")
        sha = str(item.get("sha256") or "").lower()
        if spot < 0 or spot >= len(spots) or not _safe_rel(rel) or size < 0:
            raise SaveSyncError("The save snapshot contains an unsafe file path.")
        if size > MAX_FILE_BYTES or not re.fullmatch(r"[0-9a-f]{64}", sha):
            raise SaveSyncError("The save snapshot has invalid file checksums.")
        key = (spot, rel)
        if key in seen:
            raise SaveSyncError("The save snapshot contains duplicate files.")
        seen.add(key)
        total += size
        if total > MAX_SNAPSHOT_BYTES:
            raise SaveSyncError("The save snapshot is larger than RecompDeck allows.")
        clean_files.append({"spot": spot, "rel": rel, "size": size, "sha256": sha})
    expected_hash = snapshot_hash(clean_files)
    if str(manifest.get("hash") or "").lower() != expected_hash:
        raise SaveSyncError("The save snapshot checksum does not match its file list.")
    manifest["files"] = clean_files
    manifest["spots"] = [str(item) for item in spots]
    return manifest


def download_snapshot(
    client,
    save: Mapping[str, Any],
    target: Path,
    *,
    progress: Optional[Callable[[int, int], None]] = None,
    cancel=None,
) -> dict[str, Any]:
    try:
        save_id = int(save.get("id"))
    except (TypeError, ValueError) as exc:
        raise SaveSyncError("The RomM save has no valid id.") from exc
    if save_id <= 0:
        raise SaveSyncError("The RomM save has no valid id.")
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    try:
        try:
            part.unlink()
        except FileNotFoundError:
            pass
        client.download_save_content(save_id, part, progress=progress, cancel=cancel)
        if cancel is not None and cancel.is_set():
            raise Cancelled("Save download cancelled.")
        expected_size = save.get("file_size_bytes")
        if isinstance(expected_size, int) and expected_size > 0:
            actual = part.stat().st_size
            if actual != expected_size:
                raise SaveSyncError(
                    f"The downloaded save is incomplete ({actual} of {expected_size} bytes)."
                )
        expected_md5 = checksums.normalise_md5(save.get("content_hash"))
        if expected_md5 and checksums.md5_file(part) != expected_md5:
            raise SaveSyncError("The downloaded save does not match RomM's MD5 checksum.")
        os.replace(part, target)
        os.chmod(target, 0o600)
    except Exception:
        try:
            part.unlink()
        except OSError:
            pass
        raise
    return {"path": str(target), "size": target.stat().st_size}


def upload_snapshot(
    client,
    rom_id: int,
    snapshot_path: Path,
    recomp_id: str,
    *,
    log: Optional[Callable[[str], None]] = None,
    cancel=None,
) -> dict[str, Any]:
    path = Path(snapshot_path)
    if path.is_symlink() or not path.is_file():
        raise SaveSyncError("The save snapshot no longer exists.")
    size = path.stat().st_size
    if size > MAX_SAVE_UPLOAD_BYTES:
        raise SaveSyncError("The save snapshot is larger than RecompDeck allows to upload.")
    if cancel is not None and cancel.is_set():
        raise Cancelled("Save upload cancelled.")
    digest = checksums.md5_file(path, cancel=cancel)
    if log:
        log("Uploading recomp save snapshot to RomM as a new backup version...")
    try:
        response = client.upload_save(
            int(rom_id),
            path,
            emulator=RECOMP_SAVE_EMULATOR,
            slot=slot_for(recomp_id),
            autocleanup=True,
            autocleanup_limit=10,
            content_hash=digest,
            cancel=cancel,
        )
    except Exception as exc:
        raise SaveSyncError(str(exc)) from exc
    if log:
        log("Uploaded recomp save snapshot to RomM.")
    return {"name": path.name, "size": size, "content_hash": digest, "save": response}


def slot_for(recomp_id: str) -> str:
    return (RECOMP_SAVE_SLOT_PREFIX + folder_name(str(recomp_id)))[:64]


def is_recomp_save(save: Mapping[str, Any]) -> bool:
    emulator = str(save.get("emulator") or "").strip().casefold()
    slot = str(save.get("slot") or "").strip().casefold()
    return emulator == RECOMP_SAVE_EMULATOR.casefold() or slot.startswith(
        RECOMP_SAVE_SLOT_PREFIX.casefold()
    )


def _backup_root(runtime_dir: Path, recomp_id: str) -> Path:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    return (
        Path(runtime_dir)
        / "file-backups"
        / "recomp-save-backups"
        / f"{stamp}-{time.time_ns() % 1_000_000_000:09d}-{folder_name(recomp_id)}"
    )


def _spot_compatible(manifest_spots: list[str], plan: SavePlan) -> Optional[list[ResolvedSpot]]:
    current = plan.spots
    if len(current) != len(manifest_spots):
        raise SaveSyncError(
            "The snapshot has a different number of save folders than this recomp now."
        )
    if [spot.template for spot in current] == manifest_spots:
        return current
    if all(spot.source == "player" for spot in current):
        # A player-picked folder may differ per PC; match by index, but refuse reordering.
        if len(set(manifest_spots)) == len(manifest_spots) and len(set(manifest_spots)) == len(
            set(spot.template for spot in current)
        ):
            for index, template in enumerate(manifest_spots):
                if template in [s.template for j, s in enumerate(current) if j != index]:
                    raise SaveSyncError(
                        "These save folders are in a different order from the snapshot."
                    )
        return current
    if all(spot.source in ("developer", "catalog") for spot in current):
        for index, template in enumerate(manifest_spots):
            spot = current[index]
            if ("*" in template) != ("*" in spot.template):
                raise SaveSyncError(
                    "The save folder type changed since this snapshot was made."
                )
        return current
    raise SaveSyncError(
        "The save locations changed since this snapshot was made, so it was not restored."
    )


def _destination_for(spot: ResolvedSpot, rel: str) -> Path:
    last = spot.template.rstrip("/\\").split("/")[-1].split("\\")[-1]
    if "*" in last:
        return spot.path.parent / rel
    if rel == last and not spot.path.is_dir():
        return spot.path
    return spot.path / rel


def _check_safe_destination(dest: Path) -> None:
    if dest.is_symlink():
        raise SaveSyncError(f"A different file or link already exists at {dest}.")
    parent = dest.parent
    while True:
        if parent.is_symlink():
            raise SaveSyncError(f"The save destination contains a symlink: {parent}")
        try:
            if parent.exists():
                break
        except OSError:
            raise SaveSyncError(f"The save destination is not valid: {parent}")
        if parent.parent == parent:
            break
        parent = parent.parent
    if dest.exists() and not dest.is_file():
        raise SaveSyncError(f"The save destination is not a regular file: {dest}")


def restore_snapshot(
    zip_path: Path,
    plan: SavePlan,
    runtime_dir: Path,
    recomp_id: str,
    *,
    env: Optional[Mapping[str, str]] = None,
    cancel=None,
) -> dict[str, Any]:
    if plan.status != "ready":
        raise SaveSyncError(plan.reason or "The save location is not available.")
    manifest = read_snapshot_manifest(Path(zip_path))
    spots = _spot_compatible(manifest["spots"], plan)
    backup_root = _backup_root(runtime_dir, recomp_id)
    restored = 0
    unchanged = 0
    backed_up = 0
    try:
        archive = zipfile.ZipFile(zip_path)
    except (OSError, zipfile.BadZipFile) as exc:
        raise SaveSyncError(f"The save snapshot could not be read: {exc}") from exc
    with archive:
        names = set(archive.namelist())
        allowed = {"rlsave.json"} | {
            f"{int(item['spot'])}/{item['rel']}" for item in manifest["files"]
        }
        extras = [name for name in names if name not in allowed and not name.endswith("/")]
        if extras:
            raise SaveSyncError("The save snapshot contains unexpected files.")
        for info in manifest["files"]:
            if cancel is not None and cancel.is_set():
                raise Cancelled("Save restore cancelled.")
            spot_index = int(info["spot"])
            rel = str(info["rel"])
            spot = spots[spot_index]
            dest = _destination_for(spot, rel)
            _check_safe_destination(dest)
            entry_name = f"{spot_index}/{rel}"
            try:
                with archive.open(entry_name) as source:
                    data = source.read(MAX_FILE_BYTES + 1)
            except KeyError as exc:
                raise SaveSyncError("The save snapshot is missing a file.") from exc
            except (OSError, zipfile.BadZipFile) as exc:
                raise SaveSyncError(f"A save file in the snapshot is unreadable: {exc}") from exc
            if len(data) > MAX_FILE_BYTES or len(data) != int(info["size"]):
                raise SaveSyncError("A save file in the snapshot has an unexpected size.")
            digest = hashlib.sha256(data).hexdigest()
            if digest != str(info["sha256"]).lower():
                raise SaveSyncError("A save file in the snapshot failed its checksum.")
            if dest.is_file() and not dest.is_symlink():
                try:
                    if checksums.sha256_file(dest) == digest:
                        unchanged += 1
                        continue
                except OSError:
                    pass
                backup = backup_root / str(spot_index) / rel
                try:
                    backup.parent.mkdir(parents=True, exist_ok=True)
                    os.chmod(backup_root, 0o700)
                    shutil.copy2(dest, backup)
                    os.chmod(backup, 0o600)
                except OSError as exc:
                    raise SaveSyncError(
                        f"The existing save could not be backed up; it was kept in place: {exc}"
                    ) from exc
                backed_up += 1
            try:
                dest.parent.mkdir(parents=True, exist_ok=True)
                tmp = dest.with_name(f".{dest.name}.recompdeck-part")
                with open(tmp, "wb") as handle:
                    handle.write(data)
                os.chmod(tmp, 0o600)
                os.replace(tmp, dest)
            except OSError as exc:
                try:
                    tmp.unlink()
                except (OSError, UnboundLocalError):
                    pass
                raise SaveSyncError(f"The save could not be written to {dest}: {exc}") from exc
            restored += 1
    return {
        "restored": restored,
        "unchanged": unchanged,
        "backed_up": backed_up,
        "backup_dir": str(backup_root) if backed_up else None,
        "manifest": manifest,
    }


def marker_path(data_dir: Path, recomp_id: str) -> Path:
    return Path(data_dir) / "playing" / folder_name(str(recomp_id))


def marker_alive(path: Path) -> bool:
    """Check RecompLauncher's playing marker; stale markers only count when their PID is gone."""
    try:
        text = Path(path).read_text(encoding="utf-8").strip()
    except OSError:
        return False
    if not text:
        return True
    if not text.isdigit():
        return True
    pid = int(text)
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True
