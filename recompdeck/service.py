"""High-level service used by the Decky plugin and the CLI."""

from __future__ import annotations

import copy
import os
import signal
import threading
import time
from pathlib import Path
from typing import Any, Optional

from . import __version__, CURRENT_LIBRARY_FORMAT
from . import (
    discovery,
    emulation as emulation_lib,
    firmware as firmware_lib,
    launcher,
    retrodeck as retrodeck_lib,
    roms,
    saves as saves_lib,
)
from .candidates import find_candidates
from .catalog import CatalogData, CatalogService, app_by_id, load_launcher_play_scores, normalize_catalog
from .errors import (
    BusyError,
    Cancelled,
    LibraryError,
    NetworkError,
    RecompDeckError,
    ReleaseError,
    RommAuthError,
    RommConfigError,
    RommError,
    RommVersionError,
    SaveSyncError,
    SteamError,
)
from .http import HttpClient, JsonCache
from . import checksums, cleanup, dumpcheck
from . import romm as romm_api
from . import local_library, notifications as notifications_lib, recomp_saves, romm_downloads, romm_library
from . import steam as steam_lib
from .install_engine import InstallEngine
from .jobs import JobManager
from .library import LibraryFile, apply_rebuild_after_update_defaults, library_dir_for, load_library, save_library
from .manifest import GameSpec, InputSpec, Profile, manifest_from_catalog, parse_profile, profile_from_catalog
from .releases import ReleaseService, repo_ok
from .steam import (
    add_emulation_to_steam,
    add_game_to_steam,
    emulation_marker_ids,
    normalise_shortcut_name,
    preflight_emulation_shortcut,
    remove_emulation_from_steam,
    remove_game_from_steam,
    steam_dir,
    steam_shortcut_ids,
    tender_shortcut_names,
)
from .util import atomic_write_bytes, atomic_write_json, read_json, same_tag, file_lock, folder_name
from .util import path_in_use as default_path_in_use


class SettingsStore:
    STRING_KEYS = (
        "data_dir",
        "romm_url",
        "romm_api_token",
        "romm_api_token_origin",
        "romm_download_dir",
        "romm_user",
        "romm_server_version",
    )
    BOOL_KEYS = (
        "romm_allow_insecure_ssl",
        "romm_saves_auto_download",
        "recomp_saves_auto_sync",
        "notify_updates",
        "notify_jobs",
        "notify_save_errors",
        "setup_wizard_completed",
    )
    LIST_KEYS = ("local_rom_dirs", "cleanup_whitelist")

    def __init__(self, settings_dir: Path):
        self.settings_dir = Path(settings_dir)
        self.path = self.settings_dir / "settings.json"
        self.data = {key: "" for key in self.STRING_KEYS}
        self.data["romm_allow_insecure_ssl"] = False
        self.data["romm_saves_auto_download"] = False
        self.data["recomp_saves_auto_sync"] = True
        self.data["notify_updates"] = True
        self.data["notify_jobs"] = True
        self.data["notify_save_errors"] = True
        self.data["setup_wizard_completed"] = False
        self.data["local_rom_dirs"] = []
        self.data["cleanup_whitelist"] = []
        self.wizard_flag_explicit = False
        self.file_existed = False
        self.load()

    @staticmethod
    def _clean_dirs(value: object, *, limit: int = local_library.MAX_LOCAL_DIRS) -> list[str]:
        if not isinstance(value, list):
            return []
        out: list[str] = []
        for item in value:
            if not isinstance(item, str):
                continue
            text = item.strip()
            if not text or "\x00" in text or "\n" in text or "\r" in text:
                continue
            try:
                cleaned = os.path.normpath(str(Path(text).expanduser()))
            except (OSError, RuntimeError):
                continue
            if cleaned and cleaned not in out:
                out.append(cleaned)
            if len(out) >= limit:
                break
        return out

    @staticmethod
    def _clean_lock_dirs(value: object) -> list[str]:
        return SettingsStore._clean_dirs(value, limit=local_library.MAX_LOCAL_DIRS)

    @staticmethod
    def _clean_cleanup_whitelist(value: object) -> list[str]:
        return SettingsStore._clean_dirs(value, limit=100)

    def load(self) -> None:
        defaults = {key: "" for key in self.STRING_KEYS}
        defaults["romm_allow_insecure_ssl"] = False
        defaults["romm_saves_auto_download"] = False
        defaults["recomp_saves_auto_sync"] = True
        defaults["notify_updates"] = True
        defaults["notify_jobs"] = True
        defaults["notify_save_errors"] = True
        defaults["setup_wizard_completed"] = False
        defaults["local_rom_dirs"] = []
        defaults["cleanup_whitelist"] = []
        try:
            raw = read_json(self.path)
            if isinstance(raw, dict):
                self.file_existed = True
                merged = dict(defaults)
                for key in self.STRING_KEYS:
                    if isinstance(raw.get(key), str):
                        merged[key] = raw[key]
                for key in self.BOOL_KEYS:
                    if isinstance(raw.get(key), bool):
                        merged[key] = raw[key]
                for key in self.LIST_KEYS:
                    if isinstance(raw.get(key), list):
                        if key == "cleanup_whitelist":
                            merged[key] = self._clean_cleanup_whitelist(raw[key])
                        else:
                            merged[key] = self._clean_dirs(raw[key])
                self.wizard_flag_explicit = isinstance(raw.get("setup_wizard_completed"), bool)
                self.data = merged
                return
        except (OSError, ValueError):
            pass
        self.data = defaults

    def save(self, patch: dict) -> None:
        for key in self.STRING_KEYS:
            if key in patch and isinstance(patch[key], str):
                self.data[key] = patch[key].strip()
        for key in self.BOOL_KEYS:
            if key in patch and isinstance(patch[key], bool):
                self.data[key] = patch[key]
                if key == "setup_wizard_completed":
                    self.wizard_flag_explicit = True
        for key in self.LIST_KEYS:
            if key in patch and isinstance(patch[key], list):
                if key == "cleanup_whitelist":
                    self.data[key] = self._clean_cleanup_whitelist(patch[key])
                else:
                    self.data[key] = self._clean_dirs(patch[key])
        self.settings_dir.mkdir(parents=True, exist_ok=True)
        atomic_write_json(self.path, self.data, mode=0o600)

    def public(self) -> dict:
        return {
            "data_dir": self.data.get("data_dir", ""),
            "romm_url": self.data.get("romm_url", ""),
            "romm_allow_insecure_ssl": bool(self.data.get("romm_allow_insecure_ssl", False)),
            "romm_download_dir": self.data.get("romm_download_dir", ""),
            "romm_saves_auto_download": bool(self.data.get("romm_saves_auto_download", False)),
            "recomp_saves_auto_sync": bool(self.data.get("recomp_saves_auto_sync", True)),
            "notify_updates": bool(self.data.get("notify_updates", True)),
            "notify_jobs": bool(self.data.get("notify_jobs", True)),
            "notify_save_errors": bool(self.data.get("notify_save_errors", True)),
            "local_rom_dirs": list(self.data.get("local_rom_dirs") or []),
            "cleanup_whitelist": list(self.data.get("cleanup_whitelist") or []),
            "setup_wizard_completed": bool(self.data.get("setup_wizard_completed", False)),
        }


class RecompService:
    def __init__(
        self,
        settings_dir: Optional[Path] = None,
        runtime_dir: Optional[Path] = None,
        *,
        env: Optional[dict] = None,
        api_base: Optional[str] = None,
        github_api: Optional[str] = None,
        launcher_running_check=None,
        path_in_use_check=None,
        discovery_func=None,
    ):
        self.env = dict(os.environ if env is None else env)
        if settings_dir is None:
            settings_dir = self.env.get("DECKY_PLUGIN_SETTINGS_DIR") or (
                Path(self.env.get("HOME") or os.path.expanduser("~")) / ".config" / "recompdeck"
            )
        self.settings_dir = Path(settings_dir)
        self.settings_dir.mkdir(parents=True, exist_ok=True)
        if runtime_dir is None:
            runtime_dir = self.env.get("DECKY_PLUGIN_RUNTIME_DIR") or (self.settings_dir / "runtime")
        self.runtime_dir = Path(runtime_dir)
        self.runtime_dir.mkdir(parents=True, exist_ok=True)
        self.settings = SettingsStore(self.settings_dir)
        self._recomp_save_state_path = self.settings_dir / "recomp_save_state.json"
        self._recomp_save_state_lock = threading.RLock()
        self._recomp_save_state: dict[str, dict] = self._load_recomp_save_state()
        self._watcher_thread: Optional[threading.Thread] = None
        self._watcher_stop = threading.Event()
        self._watcher_lock = threading.Lock()
        self._watcher_seen_running: set[str] = set()
        self._watcher_initialized = False
        self._watcher_library_refresh = 0.0
        self._recomp_romm_attempt = 0.0
        self._launcher_catalog_cache: Optional[dict] = None
        self._launcher_catalog_loaded_at = 0.0
        try:
            self._watcher_interval = max(
                0.05, float(self.env.get("RECOMPDECK_WATCH_INTERVAL") or "0.2")
            )
        except (TypeError, ValueError):
            self._watcher_interval = 0.2
        self.api_base = (api_base or self.env.get("RECOMPDECK_API_BASE") or "https://recomplauncher.com").rstrip("/")
        self.github_api = (github_api or self.env.get("RECOMPDECK_GITHUB_API") or "https://api.github.com").rstrip("/")
        self.running_check = launcher_running_check or discovery.launcher_is_running
        self.path_in_use_check = path_in_use_check or default_path_in_use
        self.discovery_func = discovery_func or discovery.discover
        self.http = HttpClient(self.api_base)
        self.cache = JsonCache(self.settings_dir / "cache")
        self._notification_lock = threading.RLock()
        self._notifications = notifications_lib.NotificationStore(self.settings_dir)
        try:
            self._notify_check_interval = max(
                1.0,
                float(self.env.get("RECOMPDECK_NOTIFY_CHECK_INTERVAL") or "21600"),
            )
        except (TypeError, ValueError):
            self._notify_check_interval = 21600.0
        self.jobs = JobManager()
        self._lock = threading.RLock()
        self._last_catalog: Optional[CatalogData] = None
        self._play_scores: dict[str, dict] = {}
        self._update_results: dict[str, dict] = {}
        self._candidates: list[dict] = []
        self._last_refresh: Optional[int] = None
        self._refresh_error: Optional[str] = None
        self._override_roms: Optional[list[dict]] = None
        self._roms_source = "none"
        self._discovery = None
        self._library: Optional[LibraryFile] = None
        self._library_error: Optional[str] = None
        self._launcher_command = None
        self._launched_launcher_pid: Optional[int] = None
        self._launched_launcher_process_group = True
        self._launched_launcher_steam_app_id: Optional[int] = None
        self._launcher_setup_lock = threading.RLock()
        self._launcher_setup_watch: Optional[dict[str, Any]] = None
        self._launcher_setup_event_id = 0
        self._launcher_setup_completed_at: Optional[float] = None
        self._pending_build_lock = threading.RLock()
        self._pending_build_last_check = 0.0
        self._auto_rebuild_attempted: set[tuple[str, str, str]] = set()
        try:
            self._pending_build_interval = max(
                0.5, float(self.env.get("RECOMPDECK_BUILD_CHECK_INTERVAL") or "2.0")
            )
        except (TypeError, ValueError):
            self._pending_build_interval = 2.0
        self._romm_roms: list[dict] = []
        self._romm_platforms: list[dict] = []
        self._romm_fetched_at: int = 0
        self._romm_offline: bool = False
        self._romm_error: Optional[str] = None
        self._romm_from_cache: bool = False
        self._configure_launcher()
        try:
            self._retrodeck = retrodeck_lib.detect(self.env)
        except Exception as exc:  # defensive: emulation detection must not break local recomps
            self._retrodeck = retrodeck_lib.RetroDeckInfo(
                error=f"RetroDECK detection failed: {exc}"
            )
        self._retrodeck_roms: list[dict] = []
        self._combined_roms: list[dict] = []
        self._emulation_games: list[dict] = []
        self._install_groups: list[dict] = []
        self._emulation_store = emulation_lib.EmulationShortcutStore(self.settings_dir)
        self._download_registry = cleanup.DownloadRegistry(self.settings_dir)
        self._local_roms: list[dict] = []
        self._local_scan: dict = {"dirs": [], "warnings": []}
        self._refresh_local_library()

    # ---- launcher state ----
    def _configure_launcher(self) -> None:
        with self._lock:
            override = str(self.settings.data.get("data_dir") or "")
            disc = self.discovery_func(
                settings_override=override,
                env=self.env,
                running_check=self.running_check,
            )
            self._discovery = disc
            try:
                self._launcher_command = launcher.find_recomp_launcher(
                    self.env, disc.data_dir if disc.found else None
                )
            except Exception:
                self._launcher_command = None
            lib: Optional[LibraryFile] = None
            lib_error: Optional[str] = None
            if disc.found and disc.library_path:
                try:
                    lib = load_library(disc.library_path)
                except LibraryError as exc:
                    lib_error = str(exc)
            else:
                lib_error = disc.error or "No RecompLauncher data folder found."
            self._library = lib
            self._library_error = lib_error
            launcher_dir = disc.data_dir if disc.found else None
            self.catalog_service = CatalogService(
                self.http,
                self.cache,
                launcher_data_dir=launcher_dir,
                api_base=self.api_base,
            )
            self.release_service = ReleaseService(
                self.http,
                self.cache,
                launcher_data_dir=launcher_dir,
                api_base=self.api_base,
                github_api=self.github_api,
            )
            self.engine = InstallEngine(
                library_path=disc.library_path if disc.found else None,
                backup_dir=self.runtime_dir / "library-backups",
                lock_path=self.runtime_dir / "library.lock",
                runtime_dir=self.runtime_dir,
                http=self.http,
                catalog_service=self.catalog_service,
                release_service=self.release_service,
                launcher_running_check=self.running_check,
                path_in_use_check=self.path_in_use_check,
                env=self.env,
            )
        if (
            (self._launched_launcher_pid is not None or self._launched_launcher_steam_app_id is not None)
            and self._launcher_command is not None
            and self._library is not None
            and self._library.settings.get("setup_done") is True
        ):
            self._close_launched_launcher()

    def _close_launched_launcher(self) -> None:
        pid = self._launched_launcher_pid
        process_group = self._launched_launcher_process_group
        steam_app_id = self._launched_launcher_steam_app_id
        self._launched_launcher_pid = None
        self._launched_launcher_process_group = True
        self._launched_launcher_steam_app_id = None
        if steam_app_id is not None:
            steam_lib.close_launcher_in_steam(steam_app_id, fallback_pid=pid)
        elif pid is not None:
            launcher.close_launcher(pid, process_group=process_group)

    def _refresh_play_scores(self) -> None:
        data_dir = self._discovery.data_dir if self._discovery and self._discovery.found else None
        try:
            self._play_scores = load_launcher_play_scores(data_dir)
        except Exception:
            self._play_scores = {}

    # ---- RetroDECK state ----
    def _refresh_retrodeck(self) -> None:
        try:
            info = retrodeck_lib.detect(self.env)
        except Exception as exc:
            info = retrodeck_lib.RetroDeckInfo(error=f"RetroDECK detection failed: {exc}")
        try:
            scanned = retrodeck_lib.scan_roms(info)
        except Exception as exc:
            scanned = []
            info.warnings.append(f"RetroDECK ROM scan failed: {exc}")
        self._retrodeck = info
        self._retrodeck_roms = scanned

    def _local_rom_dirs(self) -> list[str]:
        raw = self.settings.data.get("local_rom_dirs")
        return [str(item) for item in raw if isinstance(item, str) and item.strip()] if isinstance(raw, list) else []

    def _local_layout(self) -> local_library.RomLayout:
        try:
            return local_library.layout_for(self._retrodeck)
        except Exception:
            return local_library.layout_for(None)

    def _refresh_local_library(self) -> None:
        dirs = self._local_rom_dirs()
        layout = self._local_layout()
        try:
            scan = local_library.scan_local_dirs(dirs, layout, self.env)
        except Exception as exc:
            scan = {"roms": [], "dirs": [], "warnings": [f"Local ROM scan failed: {exc}"]}
        with self._lock:
            self._local_roms = list(scan.get("roms") or [])
            self._local_scan = {
                "dirs": list(scan.get("dirs") or []),
                "warnings": list(scan.get("warnings") or []),
            }

    def _rebuild_match_state(self) -> None:
        if not self._play_scores:
            self._refresh_play_scores()
        lib = self._library
        catalog = self._last_catalog.data if self._last_catalog else None
        roms_list, source = self._roms_for_matching(lib)
        aux_files = self._aux_files_for_matching(lib) if lib is not None else []
        candidates = (
            find_candidates(
                catalog,
                roms_list,
                set(lib.installed),
                aux_files=aux_files,
                play_scores=self._play_scores,
                installed_entries=lib.installed,
            )
            if catalog and lib is not None
            else []
        )
        installed_map = lib.installed if lib is not None else {}
        games = emulation_lib.build_games(roms_list, self._retrodeck, candidates, installed_map)
        install_groups = emulation_lib.build_install_games(
            self._romm_roms, roms_list, self._retrodeck, candidates, installed_map
        )
        with self._lock:
            self._candidates = candidates
            self._roms_source = source
            self._emulation_games = games
            self._install_groups = install_groups

    def check_setup(self) -> dict:
        """Cheaply re-detect local setup without refreshing the public catalog."""
        self._configure_launcher()
        self._refresh_retrodeck()
        self._refresh_local_library()
        self._rebuild_match_state()
        return self.get_snapshot()

    def check_rom_dir(self, path: str, create: bool = False) -> dict:
        return local_library.check_rom_dir(
            path,
            layout=self._local_layout(),
            env=self.env,
            create=bool(create),
        )

    def _suggested_local_rom_dir(self) -> str:
        dirs = self._local_rom_dirs()
        if dirs:
            return dirs[0]
        lib = self._library
        if lib is not None:
            raw_dirs = lib.settings.get("rom_dirs")
            if isinstance(raw_dirs, list):
                for item in raw_dirs:
                    if isinstance(item, str) and item.strip():
                        candidate = Path(item).expanduser()
                        try:
                            if retrodeck_lib.is_network_mount(candidate):
                                continue
                        except Exception:
                            pass
                        return str(candidate)
        if self._retrodeck.roms_dir is not None:
            try:
                if not retrodeck_lib.is_network_mount(self._retrodeck.roms_dir):
                    return str(self._retrodeck.roms_dir)
            except Exception:
                pass
        home = Path(self.env.get("HOME") or Path.home())
        return str(home / "ROMs")

    def _local_roms_public(self) -> dict:
        dirs = self._local_rom_dirs()
        with self._lock:
            stats = copy.deepcopy(self._local_scan.get("dirs") or [])
            warnings = list(self._local_scan.get("warnings") or [])
            count = len(self._local_roms)
        return {
            "dirs": dirs,
            "primary": dirs[0] if dirs else None,
            "suggested_dir": self._suggested_local_rom_dir(),
            "count": count,
            "scan": stats,
            "warnings": warnings,
        }

    def _cleanup_whitelist(self) -> list[str]:
        raw = self.settings.data.get("cleanup_whitelist")
        return [str(x) for x in raw if isinstance(x, str) and x.strip()] if isinstance(raw, list) else []

    def _rom_roots(self) -> list[Path]:
        roots: list[Path] = []
        seen: set[str] = set()

        def add(value: Any) -> None:
            if not isinstance(value, (str, os.PathLike)):
                return
            raw = str(value).strip()
            if not raw:
                return
            path = Path(raw).expanduser()
            try:
                key = str(path.resolve(strict=False))
            except OSError:
                key = str(path)
            if key and key not in seen:
                seen.add(key)
                roots.append(path)

        lib = self._library
        if lib is not None:
            raw_dirs = lib.settings.get("rom_dirs")
            if isinstance(raw_dirs, list):
                for item in raw_dirs:
                    if isinstance(item, str):
                        add(item)
        for item in self._local_rom_dirs():
            add(item)
        add(str(self.settings.data.get("romm_download_dir") or "").strip())
        if getattr(self, "_retrodeck", None) is not None and self._retrodeck.roms_dir is not None:
            add(self._retrodeck.roms_dir)
        try:
            add(self._resolve_romm_download_dir(None))
        except Exception:
            pass
        return roots

    def _within_rom_roots(self, path: Path) -> bool:
        if path.is_symlink():
            return False
        try:
            resolved = path.resolve(strict=False)
        except OSError:
            return False
        for root in self._rom_roots():
            try:
                root_resolved = root.resolve(strict=False)
            except OSError:
                continue
            if resolved == root_resolved or root_resolved in resolved.parents:
                return True
        return False

    def _referenced_rom_paths(
        self,
        *,
        exclude_recomp: Optional[str] = None,
        exclude_emulation: Optional[str] = None,
    ) -> set[str]:
        refs: set[str] = set()
        lib = self._library
        if lib is not None:
            for recomp_id, entry in lib.installed.items():
                if recomp_id == exclude_recomp or not isinstance(entry, dict):
                    continue
                setup = entry.get("setup_inputs")
                if not isinstance(setup, dict):
                    continue
                for value in setup.values():
                    if not isinstance(value, str) or not value or value.startswith(romm_library.ROMM_VIRTUAL_PREFIX):
                        continue
                    norm = cleanup.normalise_local_path(value)
                    if norm:
                        refs.add(norm)
        for item in self._emulation_store.all():
            if item.get("id") == exclude_emulation:
                continue
            norm = cleanup.normalise_local_path(item.get("rom_path"))
            if norm:
                refs.add(norm)
        return refs

    def _romm_entry_for_local(self, path_value: str) -> Optional[dict]:
        path = Path(path_value)
        if path.is_symlink() or not path.is_file():
            return None
        try:
            size = int(path.stat().st_size)
        except OSError:
            return None
        name = path.name.casefold()
        candidates: list[dict] = []
        for rom in self._romm_roms:
            if not isinstance(rom, dict):
                continue
            rom_name = str(rom.get("romm_file_name") or rom.get("name") or "").casefold()
            try:
                rom_size = int(rom.get("size") or 0)
            except (TypeError, ValueError):
                rom_size = 0
            if rom_name == name and rom_size == size:
                candidates.append(rom)
        if not candidates:
            return None
        digests: Optional[dict[str, str]] = None
        for rom in candidates:
            raw_hashes = rom.get("romm_hashes")
            if not isinstance(raw_hashes, dict):
                continue
            expected = {
                algo: str(raw_hashes.get(algo) or "").strip().lower()
                for algo in ("crc32", "md5", "sha1")
                if isinstance(raw_hashes.get(algo), str) and str(raw_hashes.get(algo)).strip()
            }
            if not expected:
                continue
            if digests is None:
                try:
                    digests = checksums.file_checksums(path)
                except OSError:
                    return None
            if any(digests.get(algo) == value for algo, value in expected.items()):
                return rom
        return None

    def _recomp_rom_sources(self, entry: dict) -> list[tuple[str, str]]:
        setup = entry.get("setup_inputs")
        sources = entry.get("input_sources")
        if not isinstance(setup, dict):
            return []
        out: list[tuple[str, str]] = []
        seen: set[str] = set()
        for spec_id, value in setup.items():
            if not isinstance(spec_id, str) or not isinstance(value, str) or not value:
                continue
            if value.startswith(romm_library.ROMM_VIRTUAL_PREFIX):
                continue
            meta = sources.get(spec_id) if isinstance(sources, dict) else None
            delete_path = value
            if isinstance(meta, dict):
                local_path = meta.get("local_path")
                if isinstance(local_path, str) and local_path.strip():
                    delete_path = local_path
            value = delete_path
            norm = cleanup.normalise_local_path(value)
            if not norm or norm in seen:
                continue
            source = ""
            if isinstance(meta, dict) and meta.get("source") == "romm":
                source = "romm"
            elif self._download_registry.contains(norm):
                source = "romm"
            elif self._romm_entry_for_local(value) is not None:
                source = "romm"
            if source == "romm":
                seen.add(norm)
                out.append((value, source))
        return out

    def _delete_managed_rom(
        self,
        raw_path: str,
        *,
        source: str,
        recomp_id: Optional[str] = None,
        emulation_id: Optional[str] = None,
    ) -> dict:
        info: dict[str, Any] = {
            "path": str(raw_path),
            "source": source,
            "removed": False,
            "bytes": 0,
            "reason": "",
        }
        if source != "romm":
            info["reason"] = "not downloaded from RomM"
            return info
        norm = cleanup.normalise_local_path(raw_path)
        if not norm:
            info["reason"] = "invalid path"
            return info
        path = Path(norm)
        if path.is_symlink():
            info["reason"] = "symbolic link"
            return info
        if not path.exists():
            self._download_registry.forget(norm)
            info["reason"] = "file no longer exists"
            return info
        if not path.is_file():
            info["reason"] = "not a regular file"
            return info
        if not (self._within_rom_roots(path) or self._download_registry.contains(norm)):
            info["reason"] = "outside configured ROM folders"
            return info
        if cleanup.is_whitelisted(norm, self._cleanup_whitelist()):
            info["reason"] = "protected by cleanup whitelist"
            return info
        if norm in self._referenced_rom_paths(
            exclude_recomp=recomp_id,
            exclude_emulation=emulation_id,
        ):
            info["reason"] = "still used by another installed game"
            return info
        try:
            size = int(path.stat().st_size)
        except OSError:
            size = 0
        try:
            path.unlink()
        except OSError as exc:
            info["reason"] = f"could not delete: {exc}"
            return info
        self._download_registry.forget(norm)
        info["removed"] = True
        info["bytes"] = size
        return info

    def _prune_empty_backup_dirs(self) -> None:
        lib = self._library
        if lib is None:
            return
        roots: list[Path] = []
        try:
            roots.append(library_dir_for(lib, self.env))
        except Exception:
            pass
        try:
            roots.extend(library_dirs_for(lib, self.env))
        except Exception:
            pass
        for root in roots:
            backups = root / ".backups"
            if backups.is_symlink() or not backups.is_dir():
                continue
            try:
                children = list(backups.iterdir())
            except OSError:
                continue
            for child in children:
                if child.is_dir() and not child.is_symlink():
                    try:
                        child.rmdir()
                    except OSError:
                        pass
            try:
                backups.rmdir()
            except OSError:
                pass

    def scan_cleanup(self) -> dict:
        self._configure_launcher()
        whitelist = self._cleanup_whitelist()
        items: list[dict[str, Any]] = []
        lib = self._library
        if lib is not None:
            roots: list[Path] = []
            try:
                roots.append(library_dir_for(lib, self.env))
            except Exception:
                pass
            try:
                roots.extend(library_dirs_for(lib, self.env))
            except Exception:
                pass
            seen_backups: set[str] = set()
            for root in roots:
                backups = root / ".backups"
                if backups.is_symlink() or not backups.is_dir():
                    continue
                try:
                    entries = sorted(backups.iterdir(), key=lambda p: p.name.casefold())
                except OSError:
                    continue
                for recomp_dir in entries:
                    if recomp_dir.is_symlink() or not recomp_dir.is_dir():
                        continue
                    try:
                        subentries = sorted(recomp_dir.iterdir(), key=lambda p: p.name.casefold())
                    except OSError:
                        continue
                    for backup in subentries:
                        if backup.is_symlink() or not backup.is_dir():
                            continue
                        if not backup.name.startswith("uninstall-"):
                            continue
                        key = cleanup.normalise_local_path(backup)
                        if not key or key in seen_backups:
                            continue
                        seen_backups.add(key)
                        size, files = cleanup.path_usage(backup)
                        protected = cleanup.is_whitelisted(backup, whitelist) or cleanup.tree_contains_whitelisted(backup, whitelist)
                        items.append({
                            "kind": "backup",
                            "path": str(backup),
                            "label": f"Uninstall backup: {recomp_dir.name}",
                            "size": size,
                            "files": files,
                            "whitelisted": protected,
                            "reason": "Files kept when a recomp was deleted (may include saves or mods)",
                        })
        referenced = self._referenced_rom_paths()
        for norm, _meta in self._download_registry.all().items():
            path = Path(norm)
            if path.is_symlink() or not path.is_file():
                continue
            if norm in referenced:
                continue
            try:
                size = int(path.stat().st_size)
            except OSError:
                continue
            protected = cleanup.is_whitelisted(norm, whitelist)
            items.append({
                "kind": "rom",
                "path": norm,
                "label": f"Downloaded ROM: {path.name}",
                "size": size,
                "files": 1,
                "whitelisted": protected,
                "reason": "Downloaded from RomM and not used by an installed recomp or emulated game",
            })
        items.sort(key=lambda item: (0 if item["kind"] == "rom" else 1, -int(item["size"]), item["path"].casefold()))
        categories: dict[str, dict[str, int]] = {}
        for item in items:
            bucket = categories.setdefault(item["kind"], {"count": 0, "size": 0})
            bucket["count"] += 1
            bucket["size"] += int(item["size"])
        total_size = sum(int(item["size"]) for item in items)
        protected_items = [item for item in items if item.get("whitelisted")]
        return {
            "items": items,
            "total_count": len(items),
            "total_size": total_size,
            "whitelisted_count": len(protected_items),
            "whitelisted_size": sum(int(item["size"]) for item in protected_items),
            "categories": categories,
            "whitelist": list(whitelist),
        }

    def start_cleanup(self) -> dict:
        def work(ctx):
            ctx.phase("scan", "Scanning leftovers...")
            ctx.progress(0.05, "Scanning leftovers...")
            scan = self.scan_cleanup()
            items = list(scan.get("items") or [])
            removed = 0
            skipped = 0
            freed = 0
            errors: list[str] = []
            total = max(1, len(items))
            for index, item in enumerate(items):
                ctx.check_cancel()
                ctx.progress(0.1 + 0.8 * (index / total), f"Cleaning {item.get('label') or item.get('path')}...")
                path_value = str(item.get("path") or "")
                if item.get("whitelisted") or cleanup.is_whitelisted(path_value, self._cleanup_whitelist()):
                    skipped += 1
                    ctx.log(f"Kept whitelisted: {path_value}")
                    continue
                path = Path(path_value)
                if path.is_symlink():
                    skipped += 1
                    ctx.log(f"Skipped symlink: {path_value}")
                    continue
                try:
                    cleanup.remove_path(path)
                    removed += 1
                    freed += int(item.get("size") or 0)
                    if item.get("kind") == "rom":
                        self._download_registry.forget(path_value)
                    ctx.log(f"Removed leftover: {path_value}")
                except Exception as exc:
                    errors.append(f"{path_value}: {exc}")
                    ctx.log(f"Could not remove {path_value}: {exc}")
            self._prune_empty_backup_dirs()
            # Drop registry entries for files that disappeared meanwhile.
            for norm in list(self._download_registry.paths()):
                if not Path(norm).exists():
                    self._download_registry.forget(norm)
            self._configure_launcher()
            try:
                self._refresh_local_library()
                self._rebuild_match_state()
            except Exception as exc:
                ctx.log(f"Library refresh after cleanup deferred: {exc}")
            mb = freed / (1024 * 1024)
            message = f"Removed {removed} leftover item(s), freed {mb:.1f} MB."
            if skipped:
                message += f" Kept {skipped} protected item(s)."
            if errors:
                message += f" {len(errors)} error(s)."
            ctx.phase("done", message)
            ctx.progress(1.0, message)
            return {
                "removed": removed,
                "skipped": skipped,
                "freed_bytes": freed,
                "errors": errors,
            }

        return self.jobs.start("cleanup", "cleanup", "Cleanup leftovers", work)

    def _managed_wrapper_path(self, value: str) -> Optional[Path]:
        if not isinstance(value, str) or not value.strip():
            return None
        base = (self.settings_dir / retrodeck_lib.LAUNCHER_DIR_NAME).resolve()
        try:
            path = Path(value)
            if path.parent.resolve() != base:
                return None
            if path.suffix != ".sh":
                return None
        except (OSError, RuntimeError):
            return None
        return path

    def _collect_roms(self, lib: Optional[LibraryFile]) -> tuple[list[dict], str]:
        local: list[dict] = []
        source_parts: list[str] = []

        def add_source(name: str, count: int = 1) -> None:
            if name and count > 0 and name not in source_parts:
                source_parts.append(name)

        if self._override_roms is not None:
            local.extend(copy.deepcopy(self._override_roms))
            add_source("plugin-scan")
        elif lib is not None and lib.roms:
            local.extend(copy.deepcopy(lib.roms))
            add_source("recomp-launcher")
        elif lib is not None:
            rom_dirs = lib.settings.get("rom_dirs")
            dirs = (
                [str(d) for d in rom_dirs if isinstance(d, str) and d.strip()]
                if isinstance(rom_dirs, list)
                else []
            )
            if dirs:
                local.extend(roms.scan_basic(dirs))
                add_source("plugin-scan")

        seen_local_paths: set[str] = set()
        for item in local:
            raw = str(item.get("path") or "")
            if raw and not raw.startswith(romm_library.ROMM_VIRTUAL_PREFIX):
                seen_local_paths.add(os.path.normpath(raw))
        added_retrodeck = 0
        for item in self._retrodeck_roms:
            raw = str(item.get("path") or "")
            if not raw:
                continue
            key = os.path.normpath(raw)
            if key in seen_local_paths:
                continue
            seen_local_paths.add(key)
            local.append(copy.deepcopy(item))
            added_retrodeck += 1
        add_source("retrodeck", added_retrodeck)

        added_local_folders = 0
        for item in self._local_roms:
            raw = str(item.get("path") or "")
            if not raw:
                continue
            key = os.path.normpath(raw)
            if key in seen_local_paths:
                continue
            seen_local_paths.add(key)
            local.append(copy.deepcopy(item))
            added_local_folders += 1
        add_source("local-folder", added_local_folders)

        local_items_by_key: dict[tuple[str, str], list[dict]] = {}
        for item in local:
            if item.get("source") == "romm":
                continue
            filename = str(item.get("name") or Path(str(item.get("path") or "")).name)
            key = (str(item.get("system") or ""), filename.casefold())
            local_items_by_key.setdefault(key, []).append(item)
        romm_by_key: dict[tuple[str, str], dict] = {}
        for item in self._romm_roms:
            key = (
                str(item.get("system") or ""),
                str(item.get("romm_file_name") or item.get("name") or "").casefold(),
            )
            romm_by_key.setdefault(key, item)
        # Keep local files preferred, but remember the RomM id when the same
        # file also exists in RomM so saves can still be matched to that ROM.
        for key, local_items in local_items_by_key.items():
            romm_item = romm_by_key.get(key)
            if romm_item is None:
                continue
            for local_item in local_items:
                if not local_item.get("romm_id") and romm_item.get("romm_id"):
                    local_item["romm_id"] = romm_item.get("romm_id")
                    local_item["romm_file_name"] = romm_item.get("romm_file_name") or local_item.get("name")
        added_romm = 0
        for item in self._romm_roms:
            key = (
                str(item.get("system") or ""),
                str(item.get("romm_file_name") or item.get("name") or "").casefold(),
            )
            if key in local_items_by_key:
                continue
            local.append(copy.deepcopy(item))
            added_romm += 1
        add_source("romm", added_romm)
        return local, "+".join(source_parts) if source_parts else "none"

    # ---- RomM state and settings ----
    def _resolve_romm_download_dir(self, system: Optional[str] = None) -> Path:
        raw = str(self.settings.data.get("romm_download_dir") or "").strip()
        if raw:
            return Path(raw).expanduser()
        layout = self._local_layout()
        local_dirs = self._local_rom_dirs()
        if local_dirs:
            root = Path(local_dirs[0]).expanduser()
            if system:
                return local_library.download_target(root, system, layout)
            return root
        lib = self._library
        if lib is not None:
            dirs = lib.settings.get("rom_dirs")
            if isinstance(dirs, list):
                for item in dirs:
                    if isinstance(item, str) and item.strip():
                        # RecompLauncher's chosen ROM folder is the local ROM
                        # library; downloads go into its ES-DE system subfolder.
                        root = Path(item).expanduser()
                        if system:
                            return local_library.resolve_system_folder(root, system, layout)
                        return root
        home = Path(self.env.get("HOME") or str(Path.home()))
        root = home / "ROMs"
        if system:
            return local_library.resolve_system_folder(root, system, layout)
        return root

    def _delete_romm_cache(self, url: str) -> None:
        raw_url = str(url or "").strip()
        if not raw_url:
            return
        try:
            base_url = romm_api.normalize_romm_url(raw_url)
            path = romm_library._cache_path(Path(self.cache.dir), base_url)
            path.unlink(missing_ok=True)
        except (OSError, RommError):
            pass

    def _clear_romm_state(self, *, clear_cache: bool = False) -> None:
        with self._lock:
            self._romm_roms = []
            self._romm_platforms = []
            self._romm_fetched_at = 0
            self._romm_offline = False
            self._romm_error = None
            self._romm_from_cache = False
            self._last_refresh = None
            self._candidates = []
        if clear_cache:
            self._delete_romm_cache(str(self.settings.data.get("romm_url") or ""))

    def _romm_client(
        self,
        *,
        url: Optional[str] = None,
        token: Optional[str] = None,
        token_origin: Optional[str] = None,
        require_token: bool = True,
        allow_insecure_ssl: Optional[bool] = None,
    ) -> romm_api.RommClient:
        target_url = url if url is not None else str(self.settings.data.get("romm_url") or "")
        if not target_url.strip():
            raise RommConfigError("Enter the RomM server URL first.")
        if allow_insecure_ssl is None:
            allow_insecure = bool(self.settings.data.get("romm_allow_insecure_ssl", False))
        else:
            allow_insecure = bool(allow_insecure_ssl)
        if token is None:
            stored_token = str(self.settings.data.get("romm_api_token") or "")
            stored_origin = str(self.settings.data.get("romm_api_token_origin") or "")
            if require_token and not stored_token:
                raise RommAuthError("Sign in to RomM first.")
            return romm_api.RommClient(
                target_url,
                token=stored_token,
                token_origin=stored_origin,
                allow_insecure_ssl=allow_insecure,
            )
        if require_token and not token:
            raise RommAuthError("Sign in to RomM first.")
        origin = token_origin if token_origin is not None else (romm_api.romm_origin(target_url) if token else "")
        return romm_api.RommClient(
            target_url,
            token=token,
            token_origin=origin,
            allow_insecure_ssl=allow_insecure,
        )

    def _refresh_romm(self, force: bool) -> None:
        url = str(self.settings.data.get("romm_url") or "").strip()
        token = str(self.settings.data.get("romm_api_token") or "")
        if not url or not token:
            self._clear_romm_state(clear_cache=bool(url and not token))
            return
        try:
            stored_origin = str(self.settings.data.get("romm_api_token_origin") or "")
            if stored_origin != romm_api.romm_origin(url):
                raise RommAuthError(
                    "The stored RomM sign-in belongs to a different server. Sign in again."
                )
            client = self._romm_client(require_token=True)
            version: Optional[str] = None
            library_force = force
            heartbeat_error: Optional[str] = None
            try:
                heartbeat = client.heartbeat()
                version = client.check_version(heartbeat)
            except RommVersionError:
                raise
            except RommError as exc:
                # The server may just be unreachable right now; let the
                # library loader fall back to its cache (or try the API).
                library_force = False
                heartbeat_error = str(exc)
            data = romm_library.load_library(client, Path(self.cache.dir), force=library_force)
            if heartbeat_error and not data.offline:
                data.offline = True
                data.error = data.error or heartbeat_error
            with self._lock:
                self._romm_roms = data.roms
                self._romm_platforms = data.platforms
                self._romm_fetched_at = data.fetched_at
                self._romm_offline = bool(data.offline)
                self._romm_from_cache = bool(data.from_cache)
                self._romm_error = data.error
                if version:
                    self.settings.data["romm_server_version"] = version
                    try:
                        self.settings.save({"romm_server_version": version})
                    except OSError:
                        pass
        except RommError as exc:
            with self._lock:
                self._romm_error = str(exc)
                self._romm_offline = True
                if isinstance(exc, (RommAuthError, RommVersionError, RommConfigError)):
                    self._romm_roms = []
                    self._romm_platforms = []
                    self._romm_fetched_at = 0
                    self._romm_from_cache = False
        except Exception as exc:  # defensive: a RomM problem must not break the local library
            with self._lock:
                self._romm_error = f"RomM refresh failed: {exc}"
                self._romm_offline = True

    def _romm_public(self) -> dict:
        url = str(self.settings.data.get("romm_url") or "")
        token = str(self.settings.data.get("romm_api_token") or "")
        origin = str(self.settings.data.get("romm_api_token_origin") or "")
        signed_in = False
        if url and token:
            try:
                signed_in = origin == romm_api.romm_origin(url)
            except RommError:
                signed_in = False
        download_dir = self._resolve_romm_download_dir()
        return {
            "configured": bool(url),
            "signed_in": signed_in,
            "url": url,
            "allow_insecure_ssl": bool(self.settings.data.get("romm_allow_insecure_ssl", False)),
            "download_dir": str(download_dir),
            "download_dir_is_override": bool(str(self.settings.data.get("romm_download_dir") or "").strip()),
            "download_dir_uses_local_root": bool(self._local_rom_dirs()) and not str(self.settings.data.get("romm_download_dir") or "").strip(),
            "user": str(self.settings.data.get("romm_user") or ""),
            "server_version": str(self.settings.data.get("romm_server_version") or "") or None,
            "error": self._romm_error,
            "offline": bool(self._romm_offline),
            "from_cache": bool(self._romm_from_cache),
            "last_refresh": self._romm_fetched_at or None,
            "platforms": len(self._romm_platforms),
            "roms": len(self._romm_roms),
        }

    def _commit_romm_auth(
        self,
        url: str,
        token: str,
        user: str,
        version: Optional[str],
        allow_insecure_ssl: bool,
    ) -> dict:
        origin = romm_api.romm_origin(url)
        old_url = str(self.settings.data.get("romm_url") or "").strip()
        old_token = str(self.settings.data.get("romm_api_token") or "")
        if old_url and old_url != url:
            self._delete_romm_cache(old_url)
        if old_token != token:
            self._delete_romm_cache(url)
        with self._lock:
            self._romm_error = None
            self._romm_offline = False
            self._romm_roms = []
            self._romm_platforms = []
            self._romm_fetched_at = 0
            self._romm_from_cache = False
        self.settings.save(
            {
                "romm_url": url,
                "romm_allow_insecure_ssl": bool(allow_insecure_ssl),
                "romm_api_token": token,
                "romm_api_token_origin": origin,
                "romm_user": user,
                "romm_server_version": version or "",
            }
        )
        self._refresh_romm(force=True)
        return self.refresh(force=False)

    def _romm_url_for_auth(self, romm_url: str) -> tuple[str, bool]:
        raw = (romm_url or "").strip() or str(self.settings.data.get("romm_url") or "").strip()
        if not raw:
            raise RommConfigError("Enter the RomM server URL first.")
        return romm_api.normalize_romm_url(raw), bool(self.settings.data.get("romm_allow_insecure_ssl", False))

    def romm_sign_in_password(
        self,
        username: str,
        password: str,
        romm_url: str = "",
        allow_insecure_ssl: Optional[bool] = None,
    ) -> dict:
        url, old_allow = self._romm_url_for_auth(romm_url)
        allow = old_allow if allow_insecure_ssl is None else bool(allow_insecure_ssl)
        client = romm_api.RommClient(url, allow_insecure_ssl=allow)
        token = client.mint_token(username, password)
        auth = romm_api.RommClient(
            url, token=token, token_origin=romm_api.romm_origin(url), allow_insecure_ssl=allow
        )
        version = auth.check_version(auth.heartbeat())
        user = auth.current_user()
        display = str(user.get("username") or user.get("name") or user.get("login") or user.get("id") or "")
        return self._commit_romm_auth(url, token, display, version, allow)

    def romm_sign_in_token(
        self,
        token: str,
        romm_url: str = "",
        allow_insecure_ssl: Optional[bool] = None,
    ) -> dict:
        url, old_allow = self._romm_url_for_auth(romm_url)
        allow = old_allow if allow_insecure_ssl is None else bool(allow_insecure_ssl)
        clean_token = token.strip() if isinstance(token, str) else ""
        if not clean_token:
            raise RommConfigError("Paste a RomM Client API Token first.")
        auth = romm_api.RommClient(
            url,
            token=clean_token,
            token_origin=romm_api.romm_origin(url),
            allow_insecure_ssl=allow,
        )
        version = auth.check_version(auth.heartbeat())
        user = auth.current_user()
        display = str(user.get("username") or user.get("name") or user.get("login") or user.get("id") or "")
        return self._commit_romm_auth(url, clean_token, display, version, allow)

    def romm_sign_in_pairing(
        self,
        code: str,
        romm_url: str = "",
        allow_insecure_ssl: Optional[bool] = None,
    ) -> dict:
        url, old_allow = self._romm_url_for_auth(romm_url)
        allow = old_allow if allow_insecure_ssl is None else bool(allow_insecure_ssl)
        unauth = romm_api.RommClient(url, allow_insecure_ssl=allow)
        token = unauth.exchange_pairing_code(code)
        auth = romm_api.RommClient(
            url, token=token, token_origin=romm_api.romm_origin(url), allow_insecure_ssl=allow
        )
        version = auth.check_version(auth.heartbeat())
        user = auth.current_user()
        display = str(user.get("username") or user.get("name") or user.get("login") or user.get("id") or "")
        return self._commit_romm_auth(url, token, display, version, allow)

    def romm_sign_out(self) -> dict:
        self.settings.save(
            {
                "romm_api_token": "",
                "romm_api_token_origin": "",
                "romm_user": "",
                "romm_server_version": "",
            }
        )
        self._clear_romm_state(clear_cache=True)
        return self.refresh(force=False)

    def _roms_for_matching(self, lib: Optional[LibraryFile]) -> tuple[list[dict], str]:
        combined, source = self._collect_roms(lib)
        self._combined_roms = combined
        return combined, source

    def _aux_files_for_matching(self, lib: Optional[LibraryFile]) -> list[dict]:
        dirs: list[str] = []
        if lib is not None:
            rom_dirs = lib.settings.get("rom_dirs")
            if isinstance(rom_dirs, list):
                dirs.extend(str(d) for d in rom_dirs if isinstance(d, str) and d.strip())
        dirs.extend(self._local_rom_dirs())
        if self._retrodeck.bios_dir is not None:
            dirs.append(str(self._retrodeck.bios_dir))
        if not dirs:
            return []
        return roms.find_aux_key_files(dirs)

    # ---- updates ----
    def _check_update_for(
        self,
        prev: dict,
        entry: Optional[dict],
        *,
        force: bool,
    ) -> dict:
        if prev.get("pinned"):
            return {"available": False, "status": "pinned"}
        if prev.get("local"):
            return {"available": False, "status": "local"}
        if prev.get("proton"):
            return {"available": False, "status": "unsupported", "error": "Windows builds via Proton are not updated yet."}
        repo = str((entry or {}).get("repo") or prev.get("repo") or "")
        if not repo_ok(repo):
            return {"available": False, "status": "error", "error": "No valid project reference."}
        try:
            rels = self.release_service.get_releases(repo, force=force, ttl=6 * 3600)
            checked = self.release_service.catalog_tag_for(entry, "linux") if entry else None
            old_tag = str(prev.get("tag") or "")
            if checked and not same_tag(checked, old_tag) and not any(
                same_tag(r.get("tag_name", ""), checked) for r in rels.data
            ):
                try:
                    self.release_service.find_release(repo, rels.data, checked, offline=rels.offline)
                except NetworkError:
                    pass
            rel = self.release_service.choose_update(
                prev, entry, rels.data, os_name="linux", arch="x64"
            )
            if rel is None:
                return {
                    "available": False,
                    "status": "up-to-date",
                    "offline": rels.offline,
                    "checked_at": int(time.time()),
                }
            asset = self.release_service.build_asset(rel, entry, "linux", "x64")
            if asset is None:
                return {"available": False, "status": "up-to-date"}
            return {
                "available": True,
                "status": "update",
                "target_tag": str(rel.get("tag_name") or ""),
                "release_name": str(rel.get("name") or rel.get("tag_name") or ""),
                "asset_name": str(asset.get("name") or ""),
                "size": int(asset.get("size") or 0),
                "published_at": rel.get("published_at"),
                "notes": str(rel.get("body") or "")[:600],
                "offline": rels.offline,
                "checked_at": int(time.time()),
            }
        except (NetworkError, ReleaseError) as exc:
            return {"available": False, "status": "error", "error": str(exc)}

    def _check_all_updates(self, lib: LibraryFile, catalog: Optional[dict], force: bool) -> dict[str, dict]:
        results: dict[str, dict] = {}
        for recomp_id, prev in lib.installed.items():
            if not isinstance(prev, dict):
                continue
            entry = app_by_id(catalog, recomp_id) if catalog else None
            results[recomp_id] = self._check_update_for(prev, entry, force=force)
        return results

    def _background_update_notifications(self) -> list[dict[str, str]]:
        lib = self._library
        if lib is None or not lib.installed or not lib.settings.get("setup_done"):
            return []
        try:
            catalog_data = self.catalog_service.get(force=False)
        except Exception:
            return []
        catalog = catalog_data.data
        updates: list[dict[str, str]] = []
        for recomp_id, prev in lib.installed.items():
            if not isinstance(prev, dict):
                continue
            entry = app_by_id(catalog, str(recomp_id))
            result = self._check_update_for(prev, entry, force=False)
            if result.get("available") and result.get("target_tag"):
                updates.append(
                    {
                        "id": str(recomp_id),
                        "name": str(prev.get("name") or recomp_id),
                        "tag": str(result.get("target_tag") or ""),
                    }
                )
        return updates

    def _save_sync_notification_errors(self) -> tuple[dict[str, str], dict[str, str]]:
        lib = self._library
        if lib is None:
            return {}, {}
        names: dict[str, str] = {}
        errors: dict[str, str] = {}
        for recomp_id, entry in lib.installed.items():
            if not isinstance(entry, dict):
                continue
            rid = str(recomp_id)
            names[rid] = str(entry.get("name") or rid)
            state = self._recomp_state_copy(rid)
            message = state.get("error")
            if isinstance(message, str) and message.strip():
                errors[rid] = message.strip()
        return errors, names

    def _notification_game_running(self) -> bool:
        try:
            _, live = self._recomp_playing_markers()
            return bool(live)
        except Exception:
            return False

    def poll_notifications(self, now: Optional[float] = None) -> list[dict]:
        """Return new toast notifications for background changes and finished jobs."""
        now_ts = float(time.time() if now is None else now)
        out: list[dict] = []
        with self._notification_lock:
            if self._notification_game_running():
                return []
            if bool(self.settings.data.get("notify_updates", True)) and self._notifications.update_check_due(
                now_ts, self._notify_check_interval
            ):
                self._notifications.mark_update_checked(now_ts)
                updates = self._background_update_notifications()
                if updates:
                    out.extend(self._notifications.update_notifications(updates))
            if bool(self.settings.data.get("notify_jobs", True)):
                out.extend(self._notifications.job_notifications(self.jobs.list()))
            if bool(self.settings.data.get("notify_save_errors", True)) and self._auto_sync_enabled():
                errors, names = self._save_sync_notification_errors()
                out.extend(self._notifications.save_error_notifications(errors, names))
        return out

    # ---- public API ----
    def refresh(self, force: bool = False) -> dict:
        self._configure_launcher()
        self._refresh_play_scores()
        self._refresh_romm(force)
        self._refresh_retrodeck()
        self._refresh_local_library()
        lib = self._library
        if lib is None:
            roms_list, source = self._roms_for_matching(None)
            games = emulation_lib.build_games(roms_list, self._retrodeck, [], {})
            install_groups = emulation_lib.build_install_games(
                self._romm_roms, roms_list, self._retrodeck, [], {}
            )
            with self._lock:
                self._candidates = []
                self._update_results = {}
                self._roms_source = source
                self._emulation_games = games
                self._install_groups = install_groups
                self._last_refresh = int(time.time())
                self._refresh_error = None
            return self.get_snapshot()
        catalog_data: Optional[CatalogData] = None
        refresh_error: Optional[str] = None
        try:
            catalog_data = self.catalog_service.get(force=force)
        except NetworkError as exc:
            refresh_error = str(exc)
            if self._last_catalog is not None:
                catalog_data = CatalogData(self._last_catalog.data, offline=True, age=self._last_catalog.age)
        catalog = catalog_data.data if catalog_data is not None else None
        update_results = self._check_all_updates(lib, catalog, force)
        roms_list, source = self._roms_for_matching(lib)
        aux_files = self._aux_files_for_matching(lib)
        candidates = (
            find_candidates(
                catalog,
                roms_list,
                set(lib.installed),
                aux_files=aux_files,
                play_scores=self._play_scores,
                installed_entries=lib.installed,
            )
            if catalog
            else []
        )
        games = emulation_lib.build_games(roms_list, self._retrodeck, candidates, lib.installed)
        install_groups = emulation_lib.build_install_games(
            self._romm_roms, roms_list, self._retrodeck, candidates, lib.installed
        )
        with self._lock:
            if catalog_data is not None:
                self._last_catalog = catalog_data
            self._update_results = update_results
            self._candidates = candidates
            self._roms_source = source
            self._emulation_games = games
            self._install_groups = install_groups
            self._last_refresh = int(time.time())
            self._refresh_error = refresh_error
        return self.get_snapshot()

    def rescan_roms(self) -> dict:
        self._configure_launcher()
        self._refresh_play_scores()
        self._refresh_retrodeck()
        self._refresh_local_library()
        lib = self._library
        if lib is not None:
            rom_dirs = lib.settings.get("rom_dirs")
            dirs = (
                [str(d) for d in rom_dirs if isinstance(d, str) and d.strip()]
                if isinstance(rom_dirs, list)
                else []
            )
            self._override_roms = roms.scan_basic(dirs)
        else:
            self._override_roms = None
        catalog = self._last_catalog.data if self._last_catalog else None
        roms_list, source = self._roms_for_matching(lib)
        aux_files = self._aux_files_for_matching(lib) if lib is not None else []
        candidates = (
            find_candidates(
                catalog,
                roms_list,
                set(lib.installed),
                aux_files=aux_files,
                play_scores=self._play_scores,
                installed_entries=lib.installed,
            )
            if catalog and lib is not None
            else []
        )
        installed_map = lib.installed if lib is not None else {}
        games = emulation_lib.build_games(
            roms_list, self._retrodeck, candidates, installed_map
        )
        install_groups = emulation_lib.build_install_games(
            self._romm_roms, roms_list, self._retrodeck, candidates, installed_map
        )
        with self._lock:
            self._candidates = candidates
            self._roms_source = source
            self._emulation_games = games
            self._install_groups = install_groups
        return self.get_snapshot()

    def get_snapshot(self) -> dict:
        self._configure_launcher()
        return self._build_snapshot()

    def _build_snapshot(self) -> dict:
        disc = self._discovery
        lib = self._library
        launcher_command = self._launcher_command
        steam_root = steam_dir(self.env)
        try:
            steam_ids = steam_shortcut_ids(
                steam_root,
                data_dir=disc.data_dir if disc and disc.found else None,
            )
        except Exception:
            steam_ids = set()
        try:
            emulation_markers = emulation_marker_ids(steam_root)
        except Exception:
            emulation_markers = set()
        lib_dir: Optional[str] = None
        lib_dirs: list[str] = []
        rom_dirs: list[str] = []
        installed_out: list[dict] = []
        if lib is not None:
            try:
                lib_dir = str(library_dir_for(lib, self.env))
            except Exception:
                lib_dir = None
            settings = lib.settings
            raw_dirs = settings.get("library_dirs")
            if isinstance(raw_dirs, list):
                lib_dirs = [str(d) for d in raw_dirs if isinstance(d, str) and d.strip()]
            raw_rom_dirs = settings.get("rom_dirs")
            if isinstance(raw_rom_dirs, list):
                rom_dirs = [str(d) for d in raw_rom_dirs if isinstance(d, str) and d.strip()]
            for recomp_id, prev in sorted(lib.installed.items(), key=lambda kv: str(kv[1].get("name") or kv[0]).casefold() if isinstance(kv[1], dict) else kv[0]):
                if not isinstance(prev, dict):
                    continue
                result = self._update_results.get(recomp_id, {})
                can_update = (
                    bool(result.get("available"))
                    and not bool(prev.get("local"))
                    and not bool(prev.get("proton"))
                    and not bool(prev.get("pinned"))
                    and not lib.read_only_reason
                )
                installed_profile = self._profile_for_installed(recomp_id, prev)
                installed_games = self._installed_games_public(
                    recomp_id, prev, installed_profile, steam_ids
                )
                game_steam_flag = (
                    all(g["in_steam"] for g in installed_games)
                    if installed_games
                    else bool(recomp_id in steam_ids)
                )
                set_up_value = str(prev.get("set_up") or "")
                tag_value = str(prev.get("tag") or "")
                unfinished_setup = bool(prev.get("build_cut")) and not (
                    set_up_value and tag_value and same_tag(set_up_value, tag_value)
                )
                entry_path = prev.get("path")
                can_rebuild = bool(
                    not prev.get("local")
                    and not prev.get("proton")
                    and not lib.read_only_reason
                    and installed_profile is not None
                    and installed_profile.needs_setup()
                    and isinstance(entry_path, str)
                    and Path(entry_path).is_dir()
                )
                installed_out.append(
                    {
                        "id": recomp_id,
                        "name": str(prev.get("name") or recomp_id),
                        "game": str(prev.get("game") or ""),
                        "games": installed_games,
                        "version": str(prev.get("version") or ""),
                        "tag": str(prev.get("tag") or ""),
                        "path": str(prev.get("path") or ""),
                        "exe": prev.get("exe"),
                        "pinned": bool(prev.get("pinned")),
                        "local": bool(prev.get("local")),
                        "proton": bool(prev.get("proton")),
                        "set_up": set_up_value,
                        "build_cut": unfinished_setup,
                        "can_rebuild": can_rebuild,
                        "setup_inputs": len(prev.get("setup_inputs") or {}) if isinstance(prev.get("setup_inputs"), dict) else 0,
                        "prepare_opts": {
                            str(k): bool(v)
                            for k, v in (prev.get("prepare_opts") or {}).items()
                            if isinstance(k, str) and isinstance(v, bool)
                        }
                        if isinstance(prev.get("prepare_opts"), dict)
                        else {},
                        "update_available": bool(result.get("available")),
                        "update_status": result.get("status", "unknown"),
                        "target_tag": result.get("target_tag"),
                        "asset_name": result.get("asset_name"),
                        "update_size": result.get("size"),
                        "update_notes": result.get("notes"),
                        "update_error": result.get("error"),
                        "update_offline": bool(result.get("offline")),
                        "can_update": can_update,
                        "in_steam": game_steam_flag,
                        "steam_games_pending": bool(installed_games and not game_steam_flag),
                        "dump_warning": self._installed_dump_warning(recomp_id, prev),
                    }
                )
        try:
            recomp_save_rows = self._recomp_saves_overview()
        except Exception:
            recomp_save_rows = []
        with self._lock:
            catalog_meta = self._last_catalog
            launcher_info = {
                "found": bool(disc and disc.found),
                "data_dir": str(disc.data_dir) if disc and disc.data_dir else None,
                "library_path": str(disc.library_path) if disc and disc.library_path else None,
                "source": disc.source if disc else "",
                "launcher_running": bool(disc.launcher_running) if disc else False,
                "format": lib.format if lib else None,
                "read_only": bool(lib and lib.read_only_reason),
                "read_only_reason": lib.read_only_reason if lib else None,
                "error": self._library_error,
                "library_dir": lib_dir,
                "library_dirs": lib_dirs,
                "rom_dirs": rom_dirs,
                "roms_source": self._roms_source,
                "roms_count": len(self._override_roms) if self._override_roms is not None else (len(lib.roms) if lib else 0),
                "candidates": disc.candidates if disc else [],
                "offline": bool(catalog_meta.offline) if catalog_meta else False,
                "catalog_source": (
                    "recomp-launcher" if catalog_meta and catalog_meta.from_recomp_launcher
                    else "plugin-cache" if catalog_meta else None
                ),
                "last_refresh": self._last_refresh,
                "refresh_error": self._refresh_error,
                "installed": bool(launcher_command is not None),
                "launcher_path": str(launcher_command.path) if launcher_command else None,
                "launcher_kind": launcher_command.kind if launcher_command else "",
                "gaming_mode": launcher.is_gaming_mode(self.env),
                "onboarded": bool(lib is not None and lib.settings.get("setup_done") is True),
                "ready": bool(
                    launcher_command is not None
                    and lib is not None
                    and lib.settings.get("setup_done") is True
                ),
                "setup_done": (
                    bool(lib.settings.get("setup_done"))
                    if lib is not None and "setup_done" in lib.settings
                    else None
                ),
            }
            candidates = copy.deepcopy(self._candidates)
            jobs = self.jobs.list()
            emulation_shortcuts = []
            for stored in self._emulation_store.all():
                emulation_shortcuts.append(
                    {
                        "id": str(stored.get("id") or ""),
                        "name": str(stored.get("name") or stored.get("id") or ""),
                        "system": str(stored.get("system") or ""),
                        "recomp_system": str(stored.get("recomp_system") or ""),
                        "rom_path": str(stored.get("rom_path") or ""),
                        "source": str(stored.get("source") or "local"),
                        "created_at": int(stored.get("created_at") or 0),
                        "updated_at": int(stored.get("updated_at") or 0),
                        "in_steam": str(stored.get("id") or "") in emulation_markers,
                    }
                )
            emulation_shortcuts.sort(key=lambda item: item["name"].casefold())
            retrodeck_info = self._retrodeck.public()
            emulation_info = {
                "available": bool(self._retrodeck.ready),
                "total": len(self._emulation_games),
                "shortcuts": emulation_shortcuts,
            }
            snapshot = {
                "version": __version__,
                "launcher": launcher_info,
                "installed": installed_out,
                "candidates": candidates,
                "jobs": jobs,
                "settings": self.settings.public(),
                "romm": self._romm_public(),
                "local_roms": self._local_roms_public(),
                "recomp_saves": recomp_save_rows,
                "retrodeck": retrodeck_info,
                "emulation": emulation_info,
                "summary": {
                    "installed": len(installed_out),
                    "updates": sum(1 for x in installed_out if x["update_available"]),
                    "candidates": len(candidates),
                    "candidates_supported": sum(1 for x in candidates if x.get("supported", True)),
                    "jobs_active": sum(1 for j in jobs if j["state"] in ("queued", "running")),
                },
            }
        return snapshot

    # ---- RetroDECK emulation ----
    def list_emulation(self, query: str = "", offset: int = 0, limit: int = 40) -> dict:
        tokens = [token for token in str(query or "").casefold().split() if token]
        games = self._emulation_games
        if tokens:
            filtered = []
            for game in games:
                parts = [
                    str(game.get("name") or ""),
                    str(game.get("system") or ""),
                    str(game.get("retrodeck_system") or ""),
                ]
                for match in game.get("matches") or []:
                    parts.extend(
                        [
                            str(match.get("name") or ""),
                            str(match.get("title") or ""),
                            str(match.get("path") or ""),
                        ]
                    )
                for recomp in game.get("recomp_candidates") or []:
                    parts.append(str(recomp.get("name") or ""))
                for recomp in game.get("installed_recomps") or []:
                    parts.append(str(recomp.get("name") or ""))
                haystack = " ".join(parts).casefold()
                if all(token in haystack for token in tokens):
                    filtered.append(game)
            games = filtered
        total = len(games)
        try:
            off = max(0, int(offset))
        except (TypeError, ValueError):
            off = 0
        try:
            lim = max(1, min(100, int(limit)))
        except (TypeError, ValueError):
            lim = 40
        steam_root = steam_dir(self.env)
        try:
            markers = emulation_marker_ids(steam_root)
        except Exception:
            markers = set()
        try:
            tender_names = {
                normalise_shortcut_name(roms.display_title(value))
                for value in tender_shortcut_names(steam_root)
            }
        except Exception:
            tender_names = set()
        items: list[dict] = []
        for game in games[off : off + lim]:
            item = copy.deepcopy(game)
            in_steam = str(item.get("id") or "") in markers
            if in_steam:
                via: Optional[str] = "recompdeck"
            elif normalise_shortcut_name(roms.display_title(str(item.get("name") or ""))) in tender_names:
                via = "tender"
            else:
                via = None
            item["in_steam"] = in_steam
            item["in_steam_via"] = via
            items.append(item)
        return {
            "items": items,
            "total": total,
            "offset": off,
            "limit": lim,
            "available": bool(self._retrodeck.ready),
        }

    def _resolve_emulation_request(
        self, input_path: str, name: str, system: str
    ) -> dict[str, Any]:
        info = self._retrodeck
        if not info.found:
            raise RecompDeckError("RetroDECK was not detected on this device.")
        if not info.ready:
            raise RecompDeckError(info.error or "RetroDECK is not ready for emulation.")
        if not isinstance(input_path, str) or not input_path.strip():
            raise RecompDeckError("Choose a ROM for the RetroDECK shortcut first.")
        raw_path = input_path.strip()
        known = next(
            (item for item in self._combined_roms if str(item.get("path") or "") == raw_path),
            None,
        )
        remote = raw_path.startswith(romm_library.ROMM_VIRTUAL_PREFIX)
        if remote:
            parsed = romm_library.parse_virtual_rom_path(raw_path)
            remote_filename = parsed[1]
            if not str(self.settings.data.get("romm_api_token") or ""):
                raise RommAuthError("Sign in to RomM before using a RomM ROM with RetroDECK.")
            default_title = roms.display_title(Path(remote_filename).stem)
        else:
            path = Path(raw_path)
            if not path.is_absolute() or not path.is_file():
                raise RecompDeckError("The selected ROM file no longer exists.")
            default_title = roms.display_title(path.stem)
        canonical = str(known.get("system") or "").strip().lower() if known else ""
        known_title = (
            roms.display_title(str(known.get("title") or known.get("name") or ""))
            if known
            else ""
        )
        requested_system = str(system or "").strip().lower()
        requested_resolved = (
            retrodeck_lib.resolve_system(info, requested_system) if requested_system else None
        )
        if requested_system and requested_resolved is None:
            raise RecompDeckError(f"RetroDECK has no active system named '{system}'.")
        if canonical:
            resolved = retrodeck_lib.resolve_system(info, canonical)
        else:
            resolved = requested_resolved
        if resolved is None:
            label = canonical or requested_system or "this game"
            raise RecompDeckError(
                f"RetroDECK has no ES-DE system configured for '{label}'. Check es_systems.xml."
            )
        if requested_resolved is not None and requested_resolved.name != resolved.name:
            raise RecompDeckError("The selected ROM does not belong to that RetroDECK system.")
        if not resolved.emulator_available:
            label = resolved.fullname or resolved.name
            raise RecompDeckError(
                f"Emulator for {label} is not installed in RetroDECK."
            )
        if resolved.folder is None:
            raise RecompDeckError(
                f"RetroDECK's ROM folder for '{resolved.name}' is not configured."
            )
        filename = remote_filename if remote else Path(raw_path).name
        emulation_lib.ensure_extension_ok(resolved, filename)
        display_name = " ".join(
            "".join(ch if ord(ch) >= 32 else " " for ch in str(name or "")).split()
        )
        if not display_name:
            display_name = known_title or default_title
        display_name = display_name.strip()[:120]
        if not display_name:
            raise RecompDeckError("The game needs a name for its Steam shortcut.")
        shortcut_id = retrodeck_lib.shortcut_id(resolved.name, display_name)
        romm_id: Optional[int] = None
        if remote:
            romm_id = parsed[0]
        elif known is not None:
            try:
                candidate_romm_id = int(known.get("romm_id") or 0)
                if candidate_romm_id > 0:
                    romm_id = candidate_romm_id
            except (TypeError, ValueError):
                romm_id = None
        return {
            "input_path": raw_path,
            "remote": remote,
            "filename": filename,
            "display_name": display_name,
            "system": resolved,
            "shortcut_id": shortcut_id,
            "romm_id": romm_id,
        }

    def start_emulation(self, input_path: str, name: str = "", system: str = "") -> dict:
        self._configure_launcher()
        request = self._resolve_emulation_request(input_path, name, system)
        resolved: retrodeck_lib.RetroDeckSystem = request["system"]
        display_name = request["display_name"]
        shortcut_id = request["shortcut_id"]
        remote = request["remote"]
        info = self._retrodeck
        if remote:
            if info.roms_dir is None or not info.roms_dir.is_dir():
                raise RecompDeckError(
                    (info.error or "").strip()
                    or "RetroDECK's ROM folder does not exist. Insert the drive and try again."
                )
            if resolved.folder is None:
                raise RecompDeckError("RetroDECK's system ROM folder is not configured.")
            if resolved.folder.exists() and not resolved.folder.is_dir():
                raise RecompDeckError(
                    f"RetroDECK's ROM folder for '{resolved.name}' is not a folder."
                )
        active = any(
            j.get("target_id") == shortcut_id
            and j.get("state") in ("queued", "running")
            for j in self.jobs.list()
        )
        if active:
            raise RecompDeckError("A job is already running for this RetroDECK shortcut.")
        existing = self._emulation_store.get(shortcut_id)
        raw_path = request["input_path"]

        def work(ctx):
            # Fail before downloading anything when Steam or Tender already
            # makes adding this shortcut impossible.
            steam_root = preflight_emulation_shortcut(display_name, env=self.env)
            local_path = Path(raw_path)
            if remote:
                ctx.phase("download", f"Downloading {request['filename']} from RomM...")
                ctx.progress(0.05, f"Downloading {request['filename']} from RomM...")
                client = self._romm_client(require_token=True)
                if resolved.folder is None:
                    raise RecompDeckError("RetroDECK's system ROM folder is not configured.")
                if info.roms_dir is None or not info.roms_dir.is_dir():
                    raise RecompDeckError("RetroDECK's ROM folder does not exist.")

                def on_progress(done: int, total: int) -> None:
                    fraction = (done / total) if total else 0.0
                    ctx.download_progress(
                        done,
                        total,
                        fraction=0.05 + 0.4 * fraction,
                        message=f"Downloading {request['filename']} from RomM...",
                    )

                local_path = romm_downloads.download_rom_path(
                    client,
                    raw_path,
                    resolved.folder,
                    progress=on_progress,
                    cancel=ctx.cancel_event,
                    log=ctx.log,
                )
                try:
                    ref_size = int(local_path.stat().st_size)
                except OSError:
                    ref_size = 0
                self._download_registry.record(
                    local_path,
                    romm_ref=raw_path,
                    romm_id=request.get("romm_id") if isinstance(request.get("romm_id"), int) else None,
                    size=ref_size,
                )
            else:
                if not local_path.is_file():
                    raise RecompDeckError("The selected ROM file no longer exists.")
            ctx.check_cancel()
            auto_save: Optional[dict[str, Any]] = None
            romm_id = request.get("romm_id")
            if (
                bool(self.settings.data.get("romm_saves_auto_download", False))
                and isinstance(romm_id, int)
                and romm_id > 0
                and info.saves_dir is not None
                and info.saves_dir.is_dir()
            ):
                try:
                    save_client = self._romm_client(require_token=True)
                    remote_saves = [
                        item
                        for item in save_client.list_saves(romm_id)
                        if not recomp_saves.is_recomp_save(item)
                    ]
                    if remote_saves:
                        existing_local = saves_lib.list_local_saves(
                            info, resolved, local_path.name
                        )
                        if existing_local:
                            auto_save = {
                                "skipped": "A local save already exists; nothing was overwritten."
                            }
                            ctx.log(
                                "Automatic RomM save download skipped: a local save already exists."
                            )
                        else:
                            latest = saves_lib.newest_save(remote_saves)
                            if latest is not None:
                                ctx.phase("save", "Downloading newest RomM save...")
                                ctx.progress(0.35, "Downloading newest RomM save...")

                                def on_save_progress(done: int, total: int) -> None:
                                    fraction = (done / total) if total else 0.0
                                    ctx.download_progress(
                                        done,
                                        total,
                                        fraction=0.35 + 0.1 * fraction,
                                        message="Downloading newest RomM save...",
                                    )

                                auto_save = saves_lib.download_save(
                                    save_client,
                                    latest,
                                    info=info,
                                    system=resolved,
                                    rom_filename=local_path.name,
                                    runtime_dir=self.runtime_dir,
                                    progress=on_save_progress,
                                    cancel=ctx.cancel_event,
                                    log=ctx.log,
                                )
                except Cancelled:
                    raise
                except Exception as exc:
                    auto_save = {"error": str(exc)}
                    ctx.log(f"Automatic RomM save download skipped: {exc}")
            ctx.check_cancel()
            wrapper = retrodeck_lib.wrapper_path(self.settings_dir, shortcut_id)
            if wrapper.is_symlink():
                raise RecompDeckError("The RetroDECK launcher path is a symbolic link.")
            if wrapper.exists() and not wrapper.is_file():
                raise RecompDeckError("The RetroDECK launcher path is not a regular file.")
            old_wrapper: Optional[bytes] = None
            if wrapper.is_file():
                try:
                    old_wrapper = wrapper.read_bytes()
                except OSError as exc:
                    raise RecompDeckError(f"The existing RetroDECK launcher could not be read: {exc}") from exc
            ctx.phase("shortcut", "Creating RetroDECK launcher...")
            ctx.progress(0.5, "Creating RetroDECK launcher...")
            wrote_wrapper = False
            try:
                retrodeck_lib.write_wrapper(
                    wrapper, info.flatpak_path, resolved.name, local_path
                )
                wrote_wrapper = True
                ctx.log(f"Created a RetroDECK launcher for {resolved.name}.")
                ctx.check_cancel()
                ctx.phase("steam", "Adding to Steam...")
                ctx.progress(0.65, "Adding to Steam...")
                steam_result = add_emulation_to_steam(
                    shortcut_id,
                    display_name,
                    str(wrapper),
                    env=self.env,
                    steam_root=steam_root,
                    restart=False,
                )
            except Exception:
                if wrote_wrapper:
                    try:
                        if old_wrapper is not None:
                            atomic_write_bytes(wrapper, old_wrapper, mode=0o700)
                        elif wrapper.exists() or wrapper.is_symlink():
                            wrapper.unlink()
                    except OSError:
                        pass
                raise
            now = int(time.time())
            entry = {
                "id": shortcut_id,
                "name": display_name,
                "system": resolved.name,
                "recomp_system": resolved.recomp_system,
                "rom_path": str(local_path),
                "source": "romm" if remote else "local",
                "launcher": "retrodeck",
                "wrapper": str(wrapper),
                "created_at": int(existing.get("created_at") or now) if existing else now,
                "updated_at": now,
            }
            self._emulation_store.upsert(entry)
            result: dict[str, Any] = {
                "shortcut": entry,
                "steam": steam_result,
                "rom_path": str(local_path),
                "steam_restart_required": True,
            }
            if auto_save is not None:
                result["auto_save"] = auto_save
            ctx.log("Added to Steam's Non-Steam Games through RetroDECK.")
            ctx.phase("done", "Added to Steam through RetroDECK. Restart Steam to see it.")
            ctx.progress(1.0, "Added to Steam through RetroDECK.")
            return result

        return self.jobs.start("emulation", shortcut_id, display_name, work)

    def remove_emulation(self, shortcut_id: str) -> dict:
        self._configure_launcher()
        entry = self._emulation_store.get(shortcut_id)
        if entry is None:
            raise RecompDeckError("This RetroDECK shortcut is not managed by RecompDeck.")
        active = any(
            j.get("target_id") == shortcut_id
            and j.get("state") in ("queued", "running")
            for j in self.jobs.list()
        )
        if active:
            raise RecompDeckError("A job is already running for this RetroDECK shortcut.")
        name = str(entry.get("name") or shortcut_id)
        wrapper_value = str(entry.get("wrapper") or "")
        wrapper = self._managed_wrapper_path(wrapper_value)

        def work(ctx):
            ctx.phase("steam", "Removing from Steam...")
            ctx.progress(0.2, "Removing from Steam...")
            steam_result = remove_emulation_from_steam(
                shortcut_id,
                wrapper_value,
                env=self.env,
                restart=False,
            )
            if steam_result.get("errors"):
                raise RecompDeckError(
                    "The Steam shortcut could not be removed: "
                    + "; ".join(str(error) for error in steam_result["errors"])
                )
            self._emulation_store.remove(shortcut_id)
            if wrapper is not None and (wrapper.exists() or wrapper.is_symlink()):
                try:
                    wrapper.unlink()
                except OSError as exc:
                    ctx.log(f"The RetroDECK launcher file could not be removed: {exc}")
                    steam_result.setdefault("errors", []).append(str(exc))
            rom_path = str(entry.get("rom_path") or "")
            source = str(entry.get("source") or "local")
            rom_results: list[dict[str, Any]] = []
            if rom_path:
                if source == "romm":
                    info = self._delete_managed_rom(
                        rom_path, source="romm", emulation_id=shortcut_id
                    )
                    if info.get("removed"):
                        ctx.log(f"Removed downloaded RomM ROM: {rom_path} ({info.get('bytes', 0)} bytes).")
                    else:
                        ctx.log(f"Kept ROM {rom_path}: {info.get('reason') or 'not removed'}.")
                else:
                    info = {
                        "path": rom_path,
                        "source": "local",
                        "removed": False,
                        "bytes": 0,
                        "reason": "local ROM kept",
                    }
                    ctx.log(f"Kept local ROM: {rom_path}.")
                rom_results.append(info)
            rom_removed = [item for item in rom_results if item.get("removed")]
            result: dict[str, Any] = {
                "steam": steam_result,
                "shortcut_id": shortcut_id,
                "steam_restart_required": bool(steam_result.get("removed")),
            }
            if rom_results:
                result["rom_cleanup"] = rom_results
                result["rom_removed_bytes"] = sum(int(item.get("bytes") or 0) for item in rom_results if item.get("removed"))
            if steam_result.get("removed"):
                ctx.log("Removed the RetroDECK shortcut from Steam's Non-Steam Games.")
                if rom_removed:
                    ctx.phase("done", "Removed emulated game and its downloaded ROM. Restart Steam to see it.")
                else:
                    ctx.phase("done", "RetroDECK shortcut removed. Restart Steam to see it.")
            else:
                ctx.log("The RetroDECK shortcut was not present in Steam; cleaned up its launcher.")
                if rom_removed:
                    ctx.phase("done", "Removed emulated game and its downloaded ROM.")
                else:
                    ctx.phase("done", "RetroDECK shortcut removed.")
            ctx.progress(1.0, "RetroDECK shortcut removed.")
            return result

        return self.jobs.start("emulation-remove", shortcut_id, name, work)

    # ---- RomM saves and firmware ----
    def _resolve_save_context(
        self, game_id: str, input_path: str = "", romm_id: Optional[int] = None
    ) -> dict[str, Any]:
        if not isinstance(game_id, str) or not game_id:
            raise RecompDeckError("Unknown game. Refresh the game list and try again.")
        game = next(
            (item for item in self._emulation_games if str(item.get("id") or "") == game_id),
            None,
        )
        if game is None:
            game = next(
                (item for item in self._install_groups if str(item.get("id") or "") == game_id),
                None,
            )
        if game is None:
            raise RecompDeckError("This game is no longer in the list. Refresh and try again.")
        selected = str(input_path or game.get("selected_path") or "").strip()
        matches = game.get("matches") or []
        match = next(
            (item for item in matches if isinstance(item, dict) and item.get("path") == selected),
            None,
        )
        if match is None:
            if input_path:
                raise RecompDeckError(
                    "The selected ROM match is no longer available. Refresh the game list."
                )
            match = matches[0] if matches else {}
            selected = str(match.get("path") or selected)
        allowed_ids: list[int] = []
        for value in [
            match.get("romm_id"),
            game.get("romm_id"),
            *(game.get("romm_ids") or []),
        ]:
            try:
                number = int(value) if value is not None else 0
            except (TypeError, ValueError):
                number = 0
            if number > 0 and number not in allowed_ids:
                allowed_ids.append(number)
        if romm_id is not None:
            try:
                requested = int(romm_id)
            except (TypeError, ValueError) as exc:
                raise RecompDeckError("The RomM ROM id for this save is invalid.") from exc
            if requested <= 0 or requested not in allowed_ids:
                raise RecompDeckError("This save does not belong to the selected ROM.")
            chosen_romm_id = requested
        else:
            if not allowed_ids:
                raise RecompDeckError(
                    "Connect this game to a RomM ROM before managing its saves."
                )
            chosen_romm_id = allowed_ids[0]
        info = self._retrodeck
        system = info.systems.get(str(game.get("retrodeck_system") or ""))
        if system is None:
            raise RecompDeckError("RetroDECK's save folder for this system is not available.")
        if selected.startswith(romm_library.ROMM_VIRTUAL_PREFIX):
            rom_filename = romm_library.parse_virtual_rom_path(selected)[1]
        else:
            rom_filename = Path(selected).name
        if not rom_filename:
            raise RecompDeckError("The ROM file name is missing.")
        return {
            "game": game,
            "match": match,
            "input_path": selected,
            "romm_id": chosen_romm_id,
            "info": info,
            "system": system,
            "rom_filename": rom_filename,
        }

    def get_emulation_saves(
        self, game_id: str, input_path: str = "", romm_id: Optional[int] = None
    ) -> dict:
        ctx = self._resolve_save_context(game_id, input_path, romm_id)
        info = ctx["info"]
        system = ctx["system"]
        rom_filename = ctx["rom_filename"]
        try:
            local = saves_lib.list_local_saves(info, system, rom_filename)
            local_error = None
        except Exception as exc:
            local = []
            local_error = str(exc)
        remote: list[dict[str, Any]] = []
        error: Optional[str] = local_error
        try:
            client = self._romm_client(require_token=True)
            raw_saves = [
                item
                for item in client.list_saves(ctx["romm_id"])
                if not recomp_saves.is_recomp_save(item)
            ]
            raw_saves.sort(
                key=lambda item: (
                    str(item.get("updated_at") or item.get("created_at") or ""),
                    int(item.get("id") or 0),
                ),
                reverse=True,
            )
            for raw in raw_saves:
                public = saves_lib.save_public(raw)
                try:
                    public["local_name"] = saves_lib.download_target_name(raw, rom_filename)
                except Exception:
                    public["local_name"] = ""
                remote.append(public)
        except RommError as exc:
            error = str(exc)
        target_dir: Optional[Path] = None
        if info.saves_dir is not None:
            target_dir = info.saves_dir / system.name
        return {
            "game_id": ctx["game"]["id"],
            "romm_id": ctx["romm_id"],
            "system": system.recomp_system,
            "retrodeck_system": system.name,
            "rom_filename": rom_filename,
            "local": local,
            "remote": remote,
            "error": error,
            "saves_dir": str(info.saves_dir) if info.saves_dir else None,
            "target_dir": str(target_dir) if target_dir else None,
            "auto_download": bool(self.settings.data.get("romm_saves_auto_download", False)),
        }

    def start_save_upload(
        self,
        game_id: str,
        input_path: str = "",
        local_name: str = "",
        romm_id: Optional[int] = None,
    ) -> dict:
        self._configure_launcher()
        ctx = self._resolve_save_context(game_id, input_path, romm_id)
        self._romm_client(require_token=True)
        info = ctx["info"]
        system = ctx["system"]
        local = saves_lib.list_local_saves(info, system, ctx["rom_filename"])
        chosen = next((item for item in local if item.get("name") == local_name), None)
        if chosen is None:
            raise RecompDeckError("Choose one of the detected local save files first.")
        target_dir = saves_lib.save_folder(info, system)
        local_path = target_dir / str(chosen["name"])
        if local_path.is_symlink() or not local_path.is_file():
            raise RecompDeckError("The local save file no longer exists or is not a regular file.")
        active = any(
            j.get("target_id") == game_id
            and j.get("kind") in ("save-upload", "save-download")
            and j.get("state") in ("queued", "running")
            for j in self.jobs.list()
        )
        if active:
            raise RecompDeckError("A save transfer is already running for this game.")
        name = str(ctx["game"].get("name") or game_id)
        romm_id_value = int(ctx["romm_id"])

        def work(ctx_job):
            ctx_job.phase("upload", f"Uploading {chosen['name']} to RomM...")
            ctx_job.progress(0.1, f"Uploading {chosen['name']} to RomM...")
            client = self._romm_client(require_token=True)
            try:
                result = saves_lib.upload_save(
                    client, romm_id_value, local_path, log=ctx_job.log
                )
            except RommError as exc:
                raise RecompDeckError(str(exc)) from exc
            ctx_job.log(f"Uploaded {chosen['name']} as a new RomM save backup version.")
            ctx_job.phase("done", "Save uploaded to RomM.")
            ctx_job.progress(1.0, "Save uploaded to RomM.")
            return result

        return self.jobs.start("save-upload", game_id, f"Upload save for {name}", work)

    def start_save_download(
        self,
        game_id: str,
        input_path: str = "",
        save_id: Optional[int] = None,
        romm_id: Optional[int] = None,
    ) -> dict:
        self._configure_launcher()
        try:
            chosen_save_id = int(save_id) if save_id is not None else 0
        except (TypeError, ValueError) as exc:
            raise RecompDeckError("The RomM save id is invalid.") from exc
        if chosen_save_id <= 0:
            raise RecompDeckError("Choose a RomM save to download first.")
        ctx = self._resolve_save_context(game_id, input_path, romm_id)
        self._romm_client(require_token=True)
        info = ctx["info"]
        system = ctx["system"]
        romm_id_value = int(ctx["romm_id"])
        rom_filename = ctx["rom_filename"]
        active = any(
            j.get("target_id") == game_id
            and j.get("kind") in ("save-upload", "save-download")
            and j.get("state") in ("queued", "running")
            for j in self.jobs.list()
        )
        if active:
            raise RecompDeckError("A save transfer is already running for this game.")
        name = str(ctx["game"].get("name") or game_id)

        def work(ctx_job):
            ctx_job.phase("download", "Fetching RomM save...")
            ctx_job.progress(0.05, "Fetching RomM save...")
            client = self._romm_client(require_token=True)
            remote = client.list_saves(romm_id_value)
            save = next(
                (
                    item
                    for item in remote
                    if str(item.get("id") or "") == str(chosen_save_id)
                ),
                None,
            )
            if save is None:
                raise RecompDeckError(
                    "That RomM save no longer exists. Refresh the save list and try again."
                )
            if recomp_saves.is_recomp_save(save):
                raise SaveSyncError(
                    "That RomM save belongs to a recomp. Restore it from the recomp's Saves panel."
                )

            def on_progress(done: int, total: int) -> None:
                fraction = (done / total) if total else 0.0
                ctx_job.download_progress(
                    done,
                    total,
                    fraction=0.05 + 0.85 * fraction,
                    message="Downloading save from RomM...",
                )

            result = saves_lib.download_save(
                client,
                save,
                info=info,
                system=system,
                rom_filename=rom_filename,
                runtime_dir=self.runtime_dir,
                progress=on_progress,
                cancel=ctx_job.cancel_event,
                log=ctx_job.log,
            )
            result["save"] = saves_lib.save_public(save)
            message = (
                "That local save is already identical to the RomM save."
                if result.get("unchanged")
                else "Save downloaded from RomM."
            )
            ctx_job.phase("done", message)
            ctx_job.progress(1.0, message)
            return result

        return self.jobs.start("save-download", game_id, f"Download save for {name}", work)

    # ---- Recomp saves (RecompLauncher-compatible snapshots) ----
    def _load_recomp_save_state(self) -> dict[str, dict]:
        try:
            raw = read_json(self._recomp_save_state_path)
        except Exception:
            return {}
        if not isinstance(raw, dict):
            return {}
        return {
            str(key): copy.deepcopy(value)
            for key, value in raw.items()
            if isinstance(value, dict)
        }

    def _save_recomp_save_state_locked(self) -> None:
        try:
            self.settings_dir.mkdir(parents=True, exist_ok=True)
            atomic_write_json(
                self._recomp_save_state_path,
                self._recomp_save_state,
                mode=0o600,
            )
        except Exception:
            pass

    def _recomp_state_copy(self, recomp_id: str) -> dict:
        with self._recomp_save_state_lock:
            return copy.deepcopy(self._recomp_save_state.get(str(recomp_id), {}))

    def _update_recomp_save_state(self, recomp_id: str, **patch: Any) -> None:
        with self._recomp_save_state_lock:
            state = self._recomp_save_state.setdefault(str(recomp_id), {})
            state.update(patch)
            self._save_recomp_save_state_locked()

    def _catalog_entry_for(self, recomp_id: str) -> Optional[dict]:
        if self._last_catalog is not None:
            entry = app_by_id(self._last_catalog.data, recomp_id)
            if isinstance(entry, dict):
                return entry
        now_mono = time.monotonic()
        if (
            self._launcher_catalog_cache is None
            or now_mono - self._launcher_catalog_loaded_at > 60.0
        ):
            try:
                cached = self.catalog_service._launcher_catalog()
            except Exception:
                cached = None
            self._launcher_catalog_cache = cached if isinstance(cached, dict) else {}
            self._launcher_catalog_loaded_at = now_mono
        if isinstance(self._launcher_catalog_cache, dict):
            entry = app_by_id(self._launcher_catalog_cache, recomp_id)
            if isinstance(entry, dict):
                return entry
        return None

    def _installed_recomp_entry(self, recomp_id: str) -> dict:
        if not isinstance(recomp_id, str) or not recomp_id:
            raise RecompDeckError("Unknown recomp.")
        lib = self._library
        if lib is None:
            raise LibraryError(self._library_error or "No RecompLauncher data folder found.")
        entry = lib.installed.get(recomp_id)
        if not isinstance(entry, dict):
            raise RecompDeckError("This recomp is not installed.")
        return entry

    def _recomp_save_plan(self, recomp_id: str, entry: dict):
        # Release manifests are usually present and already carry saves; avoid
        # loading the large RecompLauncher catalog on the pre-start path.
        plan = recomp_saves.resolve_save_plan(entry, None, self.env)
        if plan.status == "ready" and plan.source == "developer":
            return plan
        catalog_entry = self._catalog_entry_for(recomp_id)
        if catalog_entry is not None:
            return recomp_saves.resolve_save_plan(entry, catalog_entry, self.env)
        return plan

    def _recomp_romm_id(self, recomp_id: str, entry: dict) -> Optional[int]:
        setup = entry.get("setup_inputs")
        setup_paths: set[str] = set()
        if isinstance(setup, dict):
            for value in setup.values():
                if isinstance(value, str) and value:
                    setup_paths.add(os.path.normpath(value))
        setup_names = {Path(path).name.casefold() for path in setup_paths}
        for group in self._install_groups:
            if not isinstance(group, dict):
                continue
            for installed in group.get("installed_recomps") or []:
                if isinstance(installed, dict) and installed.get("id") == recomp_id:
                    value = group.get("romm_id")
                    if isinstance(value, int) and value > 0:
                        return value
                    for rom_id in group.get("romm_ids") or []:
                        if isinstance(rom_id, int) and rom_id > 0:
                            return rom_id
            for match in group.get("matches") or []:
                if not isinstance(match, dict):
                    continue
                path = match.get("path")
                name = Path(str(path or "")).name.casefold()
                if not (
                    (isinstance(path, str) and path and os.path.normpath(path) in setup_paths)
                    or (name and name in setup_names)
                ):
                    continue
                value = match.get("romm_id")
                try:
                    number = int(value) if value is not None else 0
                except (TypeError, ValueError):
                    number = 0
                if number > 0:
                    return number
        if setup_names:
            for rom in self._romm_roms:
                names = {
                    str(rom.get("name") or "").casefold(),
                    str(rom.get("romm_file_name") or "").casefold(),
                    Path(str(rom.get("path") or "")).name.casefold(),
                }
                if names & setup_names:
                    try:
                        number = int(rom.get("romm_id") or 0)
                    except (TypeError, ValueError):
                        number = 0
                    if number > 0:
                        return number
        return None

    def _recomp_save_active_job(self, recomp_id: str) -> Optional[str]:
        for job in self.jobs.list():
            if job.get("target_id") != recomp_id:
                continue
            kind = str(job.get("kind") or "")
            if kind not in ("recomp-save-upload", "recomp-save-download"):
                continue
            if job.get("state") in ("queued", "running"):
                return kind
        return None

    def _recomp_sync_status(self, recomp_id: str, state: Optional[dict] = None) -> str:
        active = self._recomp_save_active_job(recomp_id)
        if active == "recomp-save-upload":
            return "uploading"
        if active == "recomp-save-download":
            return "downloading"
        data = state if isinstance(state, dict) else self._recomp_state_copy(recomp_id)
        if data.get("pending"):
            return "pending"
        if data.get("status") == "error" or data.get("error"):
            return "error"
        if data.get("last_hash") or data.get("last_save_id"):
            return "synced"
        return "not_synced"

    def _recomp_save_public_row(self, recomp_id: str, entry: dict) -> dict:
        plan: recomp_saves.SavePlan
        try:
            plan = self._recomp_save_plan(recomp_id, entry)
        except Exception as exc:
            plan = recomp_saves.SavePlan(status="unknown", reason=str(exc))
        romm_id = self._recomp_romm_id(recomp_id, entry)
        state = self._recomp_state_copy(recomp_id)
        return {
            "recomp_id": recomp_id,
            "name": str(entry.get("name") or recomp_id),
            "save_status": plan.status,
            "save_reason": plan.reason,
            "save_source": plan.source,
            "romm_id": romm_id,
            "romm_matched": bool(romm_id),
            "auto_sync": bool(self.settings.data.get("recomp_saves_auto_sync", True)),
            "sync_status": self._recomp_sync_status(recomp_id, state),
            "last_sync_at": state.get("last_sync_at") or state.get("last_uploaded_at"),
            "last_error": state.get("error"),
            "pending": bool(state.get("pending")),
            "running": bool(state.get("running")),
        }

    def _recomp_saves_overview(self) -> list[dict]:
        lib = self._library
        if lib is None:
            return []
        rows = [
            self._recomp_save_public_row(str(recomp_id), entry)
            for recomp_id, entry in lib.installed.items()
            if isinstance(entry, dict)
        ]
        rows.sort(key=lambda item: str(item.get("name") or "").casefold())
        return rows

    def _recomp_is_running(self, recomp_id: str) -> bool:
        data_dir = self._discovery.data_dir if self._discovery and self._discovery.found else None
        if data_dir is None:
            return False
        marker = recomp_saves.marker_path(Path(data_dir), recomp_id)
        return marker.is_file() and recomp_saves.marker_alive(marker)

    def get_recomp_saves(self, recomp_id: str) -> dict:
        self._configure_launcher()
        entry = self._installed_recomp_entry(recomp_id)
        plan = self._recomp_save_plan(recomp_id, entry)
        files: list[dict] = []
        local_error: Optional[str] = None
        if plan.status == "ready":
            try:
                files = recomp_saves.scan_save_files(plan, entry, self.env)
            except Exception as exc:
                local_error = str(exc)
        romm_id = self._recomp_romm_id(recomp_id, entry)
        signed_in = bool(self._romm_public().get("signed_in"))
        remote: list[dict] = []
        remote_error: Optional[str] = None
        if signed_in and romm_id:
            try:
                client = self._romm_client(require_token=True)
                raw_saves = [
                    item
                    for item in client.list_saves(romm_id)
                    if recomp_saves.is_recomp_save(item)
                ]
                raw_saves.sort(
                    key=lambda item: (
                        str(item.get("updated_at") or item.get("created_at") or ""),
                        int(item.get("id") or 0),
                    ),
                    reverse=True,
                )
                remote = [saves_lib.save_public(item) for item in raw_saves]
            except Exception as exc:
                remote_error = str(exc)
        state = self._recomp_state_copy(recomp_id)
        total_size = sum(int(item.get("size") or 0) for item in files)
        return {
            "recomp_id": recomp_id,
            "name": str(entry.get("name") or recomp_id),
            "save_status": plan.status,
            "save_source": plan.source,
            "reason": local_error or plan.reason,
            "spots": [spot.public() for spot in plan.spots],
            "warnings": list(plan.warnings),
            "file_count": len(files),
            "total_size": total_size,
            "files": [
                {
                    "spot": int(item["spot"]),
                    "rel": str(item["rel"]),
                    "path": str(item["path"]),
                    "size": int(item["size"]),
                    "modified_at": int(item.get("modified_at") or 0),
                }
                for item in files[:200]
            ],
            "romm_id": romm_id,
            "romm_matched": bool(romm_id),
            "signed_in": signed_in,
            "auto_sync": bool(self.settings.data.get("recomp_saves_auto_sync", True)),
            "sync": {
                "status": self._recomp_sync_status(recomp_id, state),
                "last_sync_at": state.get("last_sync_at")
                or state.get("last_uploaded_at")
                or state.get("last_download_at"),
                "last_save_id": state.get("last_save_id"),
                "error": state.get("error"),
                "pending": bool(state.get("pending")),
            },
            "remote": remote,
            "remote_error": remote_error,
            "running": self._recomp_is_running(recomp_id),
        }

    def _recomp_retry_delay(self, retry_count: int) -> int:
        return min(300, 15 * (2 ** max(0, int(retry_count) - 1)))

    def _start_recomp_upload_job(
        self,
        recomp_id: str,
        entry: dict,
        plan: recomp_saves.SavePlan,
        romm_id: int,
        *,
        auto: bool,
        force: bool,
    ) -> dict:
        name = str(entry.get("name") or recomp_id)
        snapshot_path = (
            self.runtime_dir
            / "recomp-saves"
            / f"recompdeck-{folder_name(recomp_id)}.zip"
        )

        def work(ctx):
            try:
                ctx.phase("snapshot", "Preparing recomp save snapshot...")
                ctx.progress(0.05, "Preparing recomp save snapshot...")
                snap = recomp_saves.create_snapshot(
                    recomp_id, plan, entry, snapshot_path, self.env
                )
                if auto and not force:
                    state = self._recomp_state_copy(recomp_id)
                    if str(state.get("last_hash") or "") == snap["hash"]:
                        self._update_recomp_save_state(
                            recomp_id,
                            last_hash=snap["hash"],
                            status="synced",
                            pending=False,
                            error=None,
                            running=False,
                            next_retry_at=0,
                            retry_count=0,
                        )
                        ctx.phase("done", "Save unchanged; already synced.")
                        ctx.progress(1.0, "Already synced.")
                        return {
                            "skipped": True,
                            "hash": snap["hash"],
                            "file_count": snap["file_count"],
                        }
                ctx.phase("upload", "Uploading recomp save snapshot to RomM...")
                ctx.progress(0.25, "Uploading recomp save snapshot to RomM...")
                client = self._romm_client(require_token=True)
                result = recomp_saves.upload_snapshot(
                    client,
                    romm_id,
                    snapshot_path,
                    recomp_id,
                    log=ctx.log,
                    cancel=ctx.cancel_event,
                )
                save_meta = result.get("save") if isinstance(result.get("save"), dict) else {}
                try:
                    save_id = int(save_meta.get("id") or 0) or None
                except (TypeError, ValueError):
                    save_id = None
                now_ts = int(time.time())
                self._update_recomp_save_state(
                    recomp_id,
                    last_hash=snap["hash"],
                    last_save_id=save_id,
                    last_uploaded_at=now_ts,
                    last_sync_at=now_ts,
                    status="synced",
                    pending=False,
                    error=None,
                    running=False,
                    next_retry_at=0,
                    retry_count=0,
                )
                ctx.phase("done", "Save uploaded to RomM.")
                ctx.progress(1.0, "Save uploaded to RomM.")
                return {
                    "hash": snap["hash"],
                    "file_count": snap["file_count"],
                    "size": snap["size"],
                    "save_id": save_id,
                }
            except Exception as exc:
                message = str(exc) or "Save upload failed."
                if auto:
                    state = self._recomp_state_copy(recomp_id)
                    count = int(state.get("retry_count") or 0) + 1
                    cancelled = isinstance(exc, Cancelled)
                    self._update_recomp_save_state(
                        recomp_id,
                        status="error" if cancelled else "pending",
                        pending=not cancelled,
                        error=message,
                        retry_count=count,
                        next_retry_at=int(time.time()) + self._recomp_retry_delay(count),
                        running=False,
                    )
                else:
                    self._update_recomp_save_state(
                        recomp_id,
                        status="error",
                        pending=False,
                        error=message,
                        running=False,
                    )
                raise
            finally:
                try:
                    snapshot_path.unlink()
                except OSError:
                    pass

        return self.jobs.start(
            "recomp-save-upload", recomp_id, f"Save {name} to RomM", work
        )

    def start_recomp_save_upload(self, recomp_id: str) -> dict:
        self._configure_launcher()
        entry = self._installed_recomp_entry(recomp_id)
        if self._recomp_is_running(recomp_id):
            raise SaveSyncError("Close the game before syncing its saves.")
        plan = self._recomp_save_plan(recomp_id, entry)
        if plan.status != "ready":
            raise SaveSyncError(plan.reason or "The save location is not available.")
        romm_id = self._recomp_romm_id(recomp_id, entry)
        if not romm_id:
            raise SaveSyncError("Connect this recomp to a RomM ROM before syncing saves.")
        self._romm_client(require_token=True)
        return self._start_recomp_upload_job(
            recomp_id, entry, plan, romm_id, auto=False, force=True
        )

    def start_recomp_save_download(self, recomp_id: str, save_id: int) -> dict:
        self._configure_launcher()
        entry = self._installed_recomp_entry(recomp_id)
        if self._recomp_is_running(recomp_id):
            raise SaveSyncError("Close the game before restoring its saves.")
        plan = self._recomp_save_plan(recomp_id, entry)
        if plan.status != "ready":
            raise SaveSyncError(plan.reason or "The save location is not available.")
        romm_id = self._recomp_romm_id(recomp_id, entry)
        if not romm_id:
            raise SaveSyncError("Connect this recomp to a RomM ROM before restoring saves.")
        try:
            chosen_id = int(save_id)
        except (TypeError, ValueError) as exc:
            raise SaveSyncError("The RomM save id is invalid.") from exc
        if chosen_id <= 0:
            raise SaveSyncError("Choose a RomM save snapshot to restore.")
        self._romm_client(require_token=True)
        name = str(entry.get("name") or recomp_id)
        temp_path = (
            self.runtime_dir
            / "recomp-saves"
            / f"download-{folder_name(recomp_id)}-{chosen_id}.zip"
        )

        def work(ctx):
            try:
                ctx.phase("download", "Downloading save snapshot from RomM...")
                ctx.progress(0.05, "Downloading save snapshot from RomM...")
                client = self._romm_client(require_token=True)
                remote = client.list_saves(romm_id)
                save = next(
                    (
                        item
                        for item in remote
                        if str(item.get("id") or "") == str(chosen_id)
                    ),
                    None,
                )
                if save is None:
                    raise SaveSyncError(
                        "That RomM save no longer exists. Refresh the save list and try again."
                    )
                if not recomp_saves.is_recomp_save(save):
                    raise SaveSyncError("That RomM save is not a recomp save snapshot.")

                def on_progress(done: int, total: int) -> None:
                    fraction = (done / total) if total else 0.0
                    ctx.download_progress(
                        done,
                        total,
                        fraction=0.05 + 0.55 * fraction,
                        message="Downloading save snapshot from RomM...",
                    )

                recomp_saves.download_snapshot(
                    client,
                    save,
                    temp_path,
                    progress=on_progress,
                    cancel=ctx.cancel_event,
                )
                ctx.phase("restore", "Restoring local saves...")
                ctx.progress(0.7, "Restoring local saves...")
                result = recomp_saves.restore_snapshot(
                    temp_path,
                    plan,
                    self.runtime_dir,
                    recomp_id,
                    env=self.env,
                    cancel=ctx.cancel_event,
                )
                manifest = result.get("manifest") if isinstance(result.get("manifest"), dict) else {}
                now_ts = int(time.time())
                self._update_recomp_save_state(
                    recomp_id,
                    last_hash=str(manifest.get("hash") or ""),
                    last_save_id=chosen_id,
                    last_download_at=now_ts,
                    last_sync_at=now_ts,
                    status="synced",
                    pending=False,
                    error=None,
                    running=False,
                    next_retry_at=0,
                    retry_count=0,
                )
                files_restored = int(result.get("restored") or 0)
                message = f"Restored {files_restored} save file(s)."
                ctx.phase("done", message)
                ctx.progress(1.0, message)
                return {
                    "save_id": chosen_id,
                    "restored": files_restored,
                    "unchanged": int(result.get("unchanged") or 0),
                    "backed_up": int(result.get("backed_up") or 0),
                    "backup_dir": result.get("backup_dir"),
                }
            except Exception as exc:
                self._update_recomp_save_state(
                    recomp_id,
                    status="error",
                    pending=False,
                    error=str(exc) or "Save restore failed.",
                )
                raise
            finally:
                try:
                    temp_path.unlink()
                except OSError:
                    pass

        return self.jobs.start(
            "recomp-save-download", recomp_id, f"Restore save for {name}", work
        )

    # ---- Automatic recomp save sync watcher ----
    def start_watcher(self) -> None:
        with self._watcher_lock:
            if self._watcher_thread is not None and self._watcher_thread.is_alive():
                return
            self._watcher_stop.clear()
            self._resume_orphaned_suspensions()
            self._watcher_thread = threading.Thread(
                target=self._watcher_loop,
                name="recompdeck-recomp-saves",
                daemon=True,
            )
            self._watcher_thread.start()

    def stop_watcher(self) -> None:
        self._watcher_stop.set()
        thread = self._watcher_thread
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=3)
        self._watcher_thread = None

    def _watcher_loop(self) -> None:
        while not self._watcher_stop.is_set():
            try:
                self._watch_launcher_setup()
            except Exception:
                pass
            try:
                self._watch_pending_builds()
            except Exception:
                pass
            try:
                self._watch_tick()
            except Exception:
                pass
            if self._watcher_stop.wait(self._watcher_interval):
                break

    def _arm_launcher_setup_watch(
        self,
        app_id: int,
        pid: Optional[int],
        library_path: Path,
        *,
        timeout: float = 1800.0,
    ) -> None:
        now = time.monotonic()
        with self._launcher_setup_lock:
            self._launcher_setup_watch = {
                "app_id": int(app_id),
                "pid": pid if isinstance(pid, int) and pid > 1 else None,
                "library_path": str(library_path),
                "started_at": now,
                "deadline": now + timeout,
                "next_check": now,
                "next_process_check": now,
            }

    def _clear_launcher_setup_watch(self) -> None:
        with self._launcher_setup_lock:
            self._launcher_setup_watch = None

    def launcher_setup_status(self) -> dict:
        with self._launcher_setup_lock:
            return {
                "watching": self._launcher_setup_watch is not None,
                "event_id": self._launcher_setup_event_id,
                "completed_at": self._launcher_setup_completed_at,
            }

    def _watch_launcher_setup(self) -> None:
        now = time.monotonic()
        with self._launcher_setup_lock:
            watch = dict(self._launcher_setup_watch) if self._launcher_setup_watch else None
            if watch is None:
                return
            if now < watch["next_check"]:
                return
            if now > watch["deadline"]:
                self._launcher_setup_watch = None
                return
            stage = watch.get("stage") or "setup"
            if stage == "closing":
                self._launcher_setup_watch["next_check"] = now + 0.5
            else:
                self._launcher_setup_watch["next_check"] = now + 0.5

        if stage == "closing":
            try:
                still_running = steam_lib.launcher_running_in_steam(watch["app_id"])
            except Exception:
                still_running = False
            closing_for = now - float(watch.get("close_started_at") or now)
            if still_running and closing_for < 20.0:
                return
            with self._launcher_setup_lock:
                current = self._launcher_setup_watch
                if (
                    current is None
                    or current.get("app_id") != watch["app_id"]
                    or current.get("started_at") != watch["started_at"]
                ):
                    return
                self._launcher_setup_watch = None
                self._launcher_setup_event_id += 1
                self._launcher_setup_completed_at = time.time()
            return

        setup_done = False
        library_path = Path(watch["library_path"])
        try:
            existing = load_library(library_path)
        except Exception:
            existing = None
        if existing is not None and existing.settings.get("setup_done") is True:
            setup_done = True

        if not setup_done:
            if now >= watch["next_process_check"]:
                with self._launcher_setup_lock:
                    if self._launcher_setup_watch is not None:
                        self._launcher_setup_watch["next_process_check"] = now + 2.0
                if not steam_lib.launcher_running_in_steam(watch["app_id"]):
                    with self._launcher_setup_lock:
                        current = self._launcher_setup_watch
                        if (
                            current is not None
                            and current.get("app_id") == watch["app_id"]
                            and current.get("started_at") == watch["started_at"]
                        ):
                            self._launcher_setup_watch = None
            return

        self._close_launched_launcher()
        try:
            steam_lib.close_launcher_in_steam(
                watch["app_id"], fallback_pid=watch.get("pid")
            )
        except Exception:
            pass
        with self._launcher_setup_lock:
            current = self._launcher_setup_watch
            if (
                current is not None
                and current.get("app_id") == watch["app_id"]
                and current.get("started_at") == watch["started_at"]
            ):
                current["stage"] = "closing"
                current["close_started_at"] = now
                current["next_check"] = now + 0.5

    @staticmethod
    def _entry_needs_rebuild(entry: dict, tag: str) -> bool:
        if not isinstance(entry, dict) or not tag:
            return False
        states: list[tuple[str, bool]] = []
        games = entry.get("games")
        if isinstance(games, dict):
            for played in games.values():
                if not isinstance(played, dict):
                    continue
                set_up = str(played.get("set_up") or "")
                if set_up:
                    states.append((set_up, bool(played.get("build_cut"))))
        if not states:
            set_up = str(entry.get("set_up") or "")
            if set_up:
                states.append((set_up, bool(entry.get("build_cut"))))
        return any((not same_tag(set_up, tag)) or cut for set_up, cut in states)

    @staticmethod
    def _can_auto_rebuild(profile, entry: dict) -> bool:
        setup_inputs = entry.get("setup_inputs") if isinstance(entry.get("setup_inputs"), dict) else {}
        main = profile.main_input()
        if main is not None:
            selected = str(setup_inputs.get(main.id) or "").strip()
            if not selected:
                return False
            keeps_copy = bool(profile.prepare and profile.prepare.keeps_copy)
            if not Path(selected).exists() and not keeps_copy:
                return False
        prepare_opts = entry.get("prepare_opts") if isinstance(entry.get("prepare_opts"), dict) else {}
        try:
            if profile.missing_required_options(prepare_opts, os_name="linux"):
                return False
        except Exception:
            return False
        return True

    def _watch_pending_builds(self, *, force: bool = False) -> None:
        now = time.monotonic()
        with self._pending_build_lock:
            if not force and now - self._pending_build_last_check < self._pending_build_interval:
                return
            self._pending_build_last_check = now
        if self.running_check():
            return
        try:
            if self._notification_game_running():
                return
        except Exception:
            pass
        if self.engine.library_path is None:
            self._configure_launcher()
        library_path = self.engine.library_path
        if library_path is None or not Path(library_path).is_file():
            return
        try:
            lib = load_library(Path(library_path))
        except Exception:
            return
        if lib.read_only_reason:
            return
        if apply_rebuild_after_update_defaults(lib.data):
            try:
                self.engine.ensure_build_after_update_defaults()
            except Exception:
                pass
            try:
                lib = load_library(Path(library_path))
            except Exception:
                return
        active_jobs = self.jobs.list()
        active_targets = {
            str(job.get("target_id"))
            for job in active_jobs
            if job.get("state") in ("queued", "running")
        }
        pending_keys: set[tuple[str, str, str]] = set()
        for recomp_id, entry in lib.installed.items():
            rid = str(recomp_id)
            if rid in active_targets or not isinstance(entry, dict):
                continue
            if entry.get("local") or entry.get("proton"):
                continue
            profile = self._profile_for_installed(rid, copy.deepcopy(entry))
            if profile is None or not profile.needs_setup():
                continue
            tag = str(entry.get("tag") or "")
            if not self._entry_needs_rebuild(entry, tag):
                continue
            if not self._can_auto_rebuild(profile, entry):
                continue
            key = (rid, tag, str(entry.get("set_up") or ""))
            pending_keys.add(key)
            with self._pending_build_lock:
                if key in self._auto_rebuild_attempted:
                    continue
                self._auto_rebuild_attempted.add(key)
            try:
                self.start_rebuild(rid)
            except Exception:
                continue
        with self._pending_build_lock:
            self._auto_rebuild_attempted &= pending_keys

    def _auto_sync_enabled(self) -> bool:
        return bool(self.settings.data.get("recomp_saves_auto_sync", True))

    def _resume_orphaned_suspensions(self) -> None:
        with self._recomp_save_state_lock:
            entries = list(self._recomp_save_state.items())
        for recomp_id, state in entries:
            pgid = state.get("suspended_pgid")
            if isinstance(pgid, int) and pgid > 1:
                self._signal_process_group(pgid, signal.SIGCONT)
                self._update_recomp_save_state(
                    str(recomp_id), suspended_pgid=None, suspended_at=None
                )

    def _signal_process_group(self, pgid: int, sig: int) -> bool:
        if not isinstance(pgid, int) or pgid <= 1:
            return False
        try:
            os.killpg(pgid, sig)
            return True
        except ProcessLookupError:
            return False
        except OSError:
            try:
                os.kill(pgid, sig)
                return True
            except OSError:
                return False

    def _read_proc_stat(self, pid: int) -> Optional[tuple[int, int, int]]:
        try:
            text = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace")
            tail = text.rsplit(")", 1)[1].strip().split()
            return int(tail[1]), int(tail[2]), int(tail[19])
        except (OSError, IndexError, ValueError):
            return None

    def _find_game_process_group(self, marker_file: Path) -> Optional[int]:
        marker_pid: Optional[int] = None
        for _ in range(12):
            try:
                text = marker_file.read_text(encoding="utf-8").strip()
            except OSError:
                text = ""
            if text.isdigit() and int(text) > 1:
                marker_pid = int(text)
                break
            time.sleep(0.02)
        if marker_pid is None:
            return None
        for attempt in range(8):
            candidates: list[tuple[int, int]] = []
            try:
                proc_entries = list(Path("/proc").iterdir())
            except OSError:
                return None
            for entry in proc_entries:
                if not entry.name.isdigit():
                    continue
                pid = int(entry.name)
                if pid <= 1 or pid == marker_pid:
                    continue
                stat = self._read_proc_stat(pid)
                if stat is None:
                    continue
                ppid, pgrp, starttime = stat
                if ppid == marker_pid and pgrp == pid:
                    candidates.append((starttime, pid))
            if candidates:
                candidates.sort()
                return candidates[-1][1]
            if attempt < 7:
                time.sleep(0.02)
        return None

    def _recomp_playing_markers(self) -> tuple[dict[str, Path], set[str]]:
        data_dir = self._discovery.data_dir if self._discovery and self._discovery.found else None
        if data_dir is None or self._library is None:
            return {}, set()
        installed = {
            folder_name(str(recomp_id)): str(recomp_id)
            for recomp_id in self._library.installed
        }
        marker_map: dict[str, Path] = {}
        live: set[str] = set()
        playing_dir = Path(data_dir) / "playing"
        try:
            entries = list(playing_dir.iterdir()) if playing_dir.is_dir() else []
        except OSError:
            entries = []
        for path in entries:
            if not path.is_file() or path.name.endswith(".cancelled"):
                continue
            recomp_id = installed.get(path.name)
            if not recomp_id:
                continue
            if recomp_saves.marker_alive(path):
                live.add(recomp_id)
                marker_map[recomp_id] = path
        return marker_map, live

    def _watch_tick(self) -> None:
        now_mono = time.monotonic()
        if self._watcher_library_refresh <= 0 or now_mono - self._watcher_library_refresh > 5.0:
            if self._library is None:
                self._configure_launcher()
                self._rebuild_match_state()
            else:
                # Refresh installed entries cheaply; a full discovery/engine rebuild
                # can take a second and must not stall the playing-marker watcher.
                try:
                    fresh = load_library(Path(self._library.path))
                    with self._lock:
                        self._library = fresh
                except Exception:
                    pass
            self._watcher_library_refresh = now_mono
        if not self._auto_sync_enabled():
            _, live = self._recomp_playing_markers()
            self._watcher_seen_running = live
            self._watcher_initialized = True
            return
        if (
            self._library is not None
            and not self._romm_roms
            and bool(self._romm_public().get("signed_in"))
            and now_mono - self._recomp_romm_attempt > 30.0
        ):
            self._recomp_romm_attempt = now_mono
            try:
                self._refresh_romm(force=False)
                self._rebuild_match_state()
            except Exception:
                pass
        marker_map, live = self._recomp_playing_markers()
        if not self._watcher_initialized:
            # Do not pause or touch a game that was already running when the plugin
            # started; only remember it so its save uploads when it closes.
            for recomp_id in live:
                self._update_recomp_save_state(recomp_id, running=True)
            self._watcher_seen_running = live
            self._watcher_initialized = True
            self._retry_pending_recomp_uploads(live)
            return
        for recomp_id in sorted(live - self._watcher_seen_running):
            self._update_recomp_save_state(recomp_id, running=True)
            try:
                self._prestart_sync(recomp_id, marker_map[recomp_id])
            except Exception as exc:
                self._update_recomp_save_state(
                    recomp_id,
                    status="error",
                    error=str(exc) or "Automatic save download failed.",
                    running=True,
                )
        known_running = set(self._watcher_seen_running)
        if self._library is not None:
            for recomp_id in list(self._library.installed):
                if recomp_id in live:
                    continue
                state = self._recomp_state_copy(str(recomp_id))
                if state.get("running"):
                    known_running.add(str(recomp_id))
        for recomp_id in sorted(known_running - live):
            self._update_recomp_save_state(recomp_id, running=False)
            self._queue_auto_recomp_upload(recomp_id, reason="exit")
        self._watcher_seen_running = live
        self._retry_pending_recomp_uploads(live)

    def _retry_pending_recomp_uploads(self, live: set[str]) -> None:
        if self._library is None:
            return
        now_ts = time.time()
        for recomp_id in list(self._library.installed):
            recomp_id = str(recomp_id)
            if recomp_id in live:
                continue
            state = self._recomp_state_copy(recomp_id)
            if not state.get("pending"):
                continue
            try:
                next_retry = float(state.get("next_retry_at") or 0)
            except (TypeError, ValueError):
                next_retry = 0.0
            if next_retry > now_ts:
                continue
            self._queue_auto_recomp_upload(recomp_id, reason="retry")

    def _queue_auto_recomp_upload(self, recomp_id: str, *, reason: str = "exit") -> Optional[dict]:
        if not self._auto_sync_enabled():
            return None
        if self._recomp_save_active_job(recomp_id):
            return None
        if self._recomp_is_running(recomp_id):
            return None
        try:
            entry = self._installed_recomp_entry(recomp_id)
        except Exception:
            return None
        plan = self._recomp_save_plan(recomp_id, entry)
        if plan.status != "ready":
            self._update_recomp_save_state(
                recomp_id,
                status="error",
                pending=False,
                error=plan.reason,
                next_retry_at=0,
            )
            return None
        romm_id = self._recomp_romm_id(recomp_id, entry)
        if not romm_id:
            retry_count = int(self._recomp_state_copy(recomp_id).get("retry_count") or 0) + 1
            self._update_recomp_save_state(
                recomp_id,
                status="pending",
                pending=True,
                error="No RomM ROM match for this recomp.",
                retry_count=retry_count,
                next_retry_at=int(time.time()) + self._recomp_retry_delay(retry_count),
            )
            return None
        try:
            self._romm_client(require_token=True)
        except Exception as exc:
            retry_count = int(self._recomp_state_copy(recomp_id).get("retry_count") or 0) + 1
            self._update_recomp_save_state(
                recomp_id,
                status="pending",
                pending=True,
                error=str(exc) or "RomM is not connected.",
                retry_count=retry_count,
                next_retry_at=int(time.time()) + self._recomp_retry_delay(retry_count),
            )
            return None
        self._update_recomp_save_state(
            recomp_id,
            status="pending",
            pending=True,
            error=None,
            running=False,
            next_retry_at=0,
            last_auto_trigger=reason,
        )
        try:
            return self._start_recomp_upload_job(
                recomp_id, entry, plan, romm_id, auto=True, force=False
            )
        except Exception as exc:
            retry_count = int(self._recomp_state_copy(recomp_id).get("retry_count") or 0) + 1
            self._update_recomp_save_state(
                recomp_id,
                status="pending",
                pending=True,
                error=str(exc) or "Automatic save upload failed.",
                retry_count=retry_count,
                next_retry_at=int(time.time()) + self._recomp_retry_delay(retry_count),
            )
            return None

    def _prestart_sync(self, recomp_id: str, marker_file: Path) -> dict:
        if not self._auto_sync_enabled():
            return {"skipped": "auto-sync off"}
        try:
            entry = self._installed_recomp_entry(recomp_id)
        except Exception:
            return {"skipped": "not installed"}
        plan = self._recomp_save_plan(recomp_id, entry)
        if plan.status != "ready":
            return {"skipped": plan.status}
        romm_id = self._recomp_romm_id(recomp_id, entry)
        if not romm_id or not bool(self._romm_public().get("signed_in")):
            return {"skipped": "no RomM match"}
        group = self._find_game_process_group(marker_file)
        if not group:
            return {"skipped": "game process not found"}
        self._update_recomp_save_state(
            recomp_id, suspended_pgid=group, suspended_at=int(time.time())
        )
        if not self._signal_process_group(group, signal.SIGSTOP):
            self._update_recomp_save_state(recomp_id, suspended_pgid=None, suspended_at=None)
            return {"skipped": "could not pause game"}
        try:
            return self._sync_before_play(recomp_id, entry, plan, romm_id)
        except Exception as exc:
            message = str(exc) or "Automatic save download failed."
            self._update_recomp_save_state(
                recomp_id, status="error", error=message, running=True
            )
            return {"error": message}
        finally:
            self._signal_process_group(group, signal.SIGCONT)
            self._update_recomp_save_state(
                recomp_id, suspended_pgid=None, suspended_at=None
            )

    def _sync_before_play(
        self,
        recomp_id: str,
        entry: dict,
        plan: recomp_saves.SavePlan,
        romm_id: int,
    ) -> dict:
        data = recomp_saves.build_save_set(plan, entry, self.env)
        local_hash = str(data.get("hash") or "")
        has_local = bool(data.get("files"))
        state = self._recomp_state_copy(recomp_id)
        last_hash = str(state.get("last_hash") or "")
        if has_local and local_hash != last_hash:
            return {"skipped": "unsynced local save"}
        try:
            client = self._romm_client(require_token=True)
            remote = [
                item
                for item in client.list_saves(romm_id)
                if recomp_saves.is_recomp_save(item)
            ]
        except Exception as exc:
            self._update_recomp_save_state(
                recomp_id, status="error", error=str(exc) or "RomM save lookup failed."
            )
            return {"error": str(exc)}
        if not remote:
            return {"skipped": "no remote saves"}
        newest = max(
            remote,
            key=lambda item: (
                str(item.get("updated_at") or item.get("created_at") or ""),
                int(item.get("id") or 0),
            ),
        )
        try:
            newest_id = int(newest.get("id") or 0)
        except (TypeError, ValueError):
            newest_id = 0
        try:
            last_id = int(state.get("last_save_id") or 0)
        except (TypeError, ValueError):
            last_id = 0
        remote_changed = bool(last_id) and newest_id != last_id
        if has_local and not remote_changed:
            return {"skipped": "up to date"}
        if has_local and not last_id:
            return {"skipped": "local save not synced yet"}
        temp_path = (
            self.runtime_dir
            / "recomp-saves"
            / f"prestart-{folder_name(recomp_id)}.zip"
        )
        try:
            recomp_saves.download_snapshot(client, newest, temp_path)
            result = recomp_saves.restore_snapshot(
                temp_path, plan, self.runtime_dir, recomp_id, env=self.env
            )
            manifest = result.get("manifest") if isinstance(result.get("manifest"), dict) else {}
            now_ts = int(time.time())
            self._update_recomp_save_state(
                recomp_id,
                last_hash=str(manifest.get("hash") or ""),
                last_save_id=newest_id,
                last_download_at=now_ts,
                last_sync_at=now_ts,
                status="synced",
                pending=False,
                error=None,
                next_retry_at=0,
                retry_count=0,
            )
            return {
                "restored": int(result.get("restored") or 0),
                "unchanged": int(result.get("unchanged") or 0),
                "backed_up": int(result.get("backed_up") or 0),
                "save_id": newest_id,
            }
        except Exception as exc:
            message = str(exc) or "Automatic save download failed."
            self._update_recomp_save_state(
                recomp_id, status="error", error=message
            )
            return {"error": message}
        finally:
            try:
                temp_path.unlink()
            except OSError:
                pass

    def list_firmware(self, query: str = "", limit: int = 100) -> dict:
        self._configure_launcher()
        client = self._romm_client(require_token=True)
        rows = client.list_firmware()
        tokens = [token for token in str(query or "").casefold().split() if token]
        if tokens:
            rows = [
                row
                for row in rows
                if all(
                    token
                    in " ".join(
                        [
                            str(row.get("file_name") or ""),
                            str(row.get("platform_name") or ""),
                            str(row.get("platform_slug") or ""),
                            str(row.get("platform_fs_slug") or ""),
                        ]
                    ).casefold()
                    for token in tokens
                )
            ]
        total = len(rows)
        try:
            lim = max(1, min(200, int(limit)))
        except (TypeError, ValueError):
            lim = 100
        return {
            "items": [firmware_lib.firmware_public(row) for row in rows[:lim]],
            "total": total,
            "limit": lim,
            "bios_dir": str(self._retrodeck.bios_dir) if self._retrodeck.bios_dir else None,
        }

    def start_firmware_download(self, firmware_id: int) -> dict:
        self._configure_launcher()
        try:
            chosen_id = int(firmware_id)
        except (TypeError, ValueError) as exc:
            raise RecompDeckError("The RomM firmware id is invalid.") from exc
        if chosen_id <= 0:
            raise RecompDeckError("The RomM firmware id is invalid.")
        self._romm_client(require_token=True)
        if not self._retrodeck.found:
            raise RecompDeckError("RetroDECK was not detected on this device.")
        if self._retrodeck.bios_dir is None:
            raise RecompDeckError("RetroDECK's BIOS folder is not configured (no bios_path).")
        target_id = f"firmware:{chosen_id}"
        active = any(
            j.get("target_id") == target_id and j.get("state") in ("queued", "running")
            for j in self.jobs.list()
        )
        if active:
            raise RecompDeckError("This firmware file is already downloading.")
        info = self._retrodeck

        def work(ctx_job):
            ctx_job.phase("prepare", "Reading RomM firmware list...")
            client = self._romm_client(require_token=True)
            rows = client.list_firmware()
            row = next(
                (item for item in rows if int(item.get("id") or 0) == chosen_id), None
            )
            if row is None:
                raise RecompDeckError("RomM no longer lists this firmware file.")
            ctx_job.phase("download", f"Downloading {row.get('file_name') or 'firmware'}...")
            ctx_job.progress(0.05, f"Downloading {row.get('file_name') or 'firmware'}...")

            def on_progress(done: int, total: int) -> None:
                fraction = (done / total) if total else 0.0
                ctx_job.download_progress(
                    done,
                    total,
                    fraction=0.05 + 0.9 * fraction,
                    message=f"Downloading {row.get('file_name') or 'firmware'}...",
                )

            try:
                result = firmware_lib.download_firmware(
                    client,
                    row,
                    info=info,
                    runtime_dir=self.runtime_dir,
                    progress=on_progress,
                    cancel=ctx_job.cancel_event,
                    log=ctx_job.log,
                )
            except RommError as exc:
                raise RecompDeckError(str(exc)) from exc
            result["firmware"] = firmware_lib.firmware_public(row)
            message = (
                "Firmware file is already up to date."
                if not result.get("downloaded")
                else "Firmware downloaded to RetroDECK's BIOS folder."
            )
            ctx_job.phase("done", message)
            ctx_job.progress(1.0, message)
            return result

        return self.jobs.start(
            "firmware", target_id, f"RomM firmware {chosen_id}", work
        )

    # ---- RomM game list for the Install tab ----
    def list_install_games(
        self,
        query: str = "",
        offset: int = 0,
        limit: int = 12,
        include_non_easy: bool = False,
        mode: str = "",
        show_easy: Optional[bool] = None,
        show_non_easy: Optional[bool] = None,
        show_emulation: Optional[bool] = None,
    ) -> dict:
        tokens = [token for token in str(query or "").casefold().split() if token]
        steam_root = steam_dir(self.env)
        try:
            markers = emulation_marker_ids(steam_root)
        except Exception:
            markers = set()
        try:
            tender_names = {
                normalise_shortcut_name(roms.display_title(value))
                for value in tender_shortcut_names(steam_root)
            }
        except Exception:
            tender_names = set()
        mode_key = str(mode or "").strip().lower()
        if mode_key not in ("easy", "recomps", "emulation"):
            mode_key = ""
        flag_mode = bool(
            mode_key
            or show_easy is not None
            or show_non_easy is not None
            or show_emulation is not None
        )
        if mode_key == "easy":
            filter_easy, filter_non_easy, filter_emulation = True, False, False
        elif mode_key == "recomps":
            filter_easy, filter_non_easy, filter_emulation = True, True, False
        elif mode_key == "emulation":
            filter_easy, filter_non_easy, filter_emulation = False, False, True
        else:
            filter_easy = bool(show_easy) if show_easy is not None else False
            filter_non_easy = bool(show_non_easy) if show_non_easy is not None else False
            filter_emulation = bool(show_emulation) if show_emulation is not None else False

        def is_easy_recomp(item: dict) -> bool:
            return bool(item.get("supported", True) and item.get("easy_install"))

        available: list[tuple[dict, list[dict], list[dict], list[dict]]] = []
        non_easy_total = 0
        for group in self._install_groups:
            if group.get("installed_recomp"):
                continue
            shortcut_id = str(group.get("id") or "")
            if shortcut_id in markers:
                continue
            candidate_names = [str(group.get("name") or "")]
            for match in group.get("matches") or []:
                candidate_names.extend(
                    [str(match.get("title") or ""), str(match.get("name") or "")]
                )
            if any(
                normalise_shortcut_name(roms.display_title(value)) in tender_names
                for value in candidate_names
                if value
            ):
                continue
            recomps_all = list(group.get("recomps_all") or [])
            if tokens:
                parts = [
                    str(group.get("name") or ""),
                    str(group.get("system") or ""),
                    str(group.get("platform_name") or ""),
                    str(group.get("platform_slug") or ""),
                    str(group.get("retrodeck_system") or ""),
                    str(group.get("emulator_label") or ""),
                ]
                for match in group.get("matches") or []:
                    parts.extend(
                        [
                            str(match.get("name") or ""),
                            str(match.get("title") or ""),
                        ]
                    )
                for recomp in recomps_all:
                    parts.append(str(recomp.get("name") or ""))
                haystack = " ".join(parts).casefold()
                if not all(token in haystack for token in tokens):
                    continue
            easy_recomps = [item for item in recomps_all if is_easy_recomp(item)]
            non_easy_recomps = [item for item in recomps_all if not is_easy_recomp(item)]
            non_easy_total += len(non_easy_recomps)
            available.append((group, recomps_all, easy_recomps, non_easy_recomps))

        total_available = len(available)
        easy_count = sum(1 for _g, _all, easy, _non in available if easy)
        non_easy_count = sum(1 for _g, _all, _easy, non in available if non)
        emulation_count = sum(
            1 for group, _all, _easy, _non in available if group.get("emulator_available")
        )
        filter_counts = {
            "easy": {"shown": easy_count, "hidden": total_available - easy_count},
            "recomps": {
                "shown": sum(1 for _g, all_r, _e, _n in available if all_r),
                "hidden": total_available - sum(1 for _g, all_r, _e, _n in available if all_r),
            },
            "emulation": {
                "shown": emulation_count,
                "hidden": total_available - emulation_count,
            },
        }
        selected: list[tuple[dict, list[dict], list[dict], list[dict]]] = []
        for entry in available:
            group, recomps_all, easy_recomps, non_easy_recomps = entry
            if not flag_mode:
                selected.append(entry)
                continue
            has_easy = bool(easy_recomps)
            has_non_easy = bool(non_easy_recomps)
            has_emulation = bool(group.get("emulator_available"))
            all_enabled = filter_easy and filter_non_easy and filter_emulation
            if (
                all_enabled
                or (filter_easy and has_easy)
                or (filter_non_easy and has_non_easy)
                or (filter_emulation and has_emulation)
            ):
                selected.append(entry)

        filtered: list[dict] = []
        for group, recomps_all, easy_recomps, non_easy_recomps in selected:
            has_easy = bool(easy_recomps)
            has_non_easy = bool(non_easy_recomps)
            if not flag_mode:
                recomps = list(recomps_all) if include_non_easy else list(easy_recomps)
                hidden_non_easy = len(non_easy_recomps) if not include_non_easy else 0
                hidden_easy = 0
            else:
                recomps = []
                if filter_easy:
                    recomps.extend(easy_recomps)
                if filter_non_easy:
                    recomps.extend(non_easy_recomps)
                hidden_non_easy = 0 if filter_non_easy else len(non_easy_recomps)
                hidden_easy = 0 if filter_easy else len(easy_recomps)
            item = copy.deepcopy(group)
            item.pop("recomps_all", None)
            item["recomps"] = copy.deepcopy(recomps)
            item["hidden_non_easy_recomps"] = hidden_non_easy
            item["hidden_easy_recomps"] = hidden_easy
            item["has_easy_recomp"] = bool(has_easy)
            item["has_non_easy_recomp"] = bool(has_non_easy)
            item["include_non_easy"] = bool(filter_non_easy if flag_mode else include_non_easy)
            filtered.append(item)
        total = len(filtered)
        try:
            off = max(0, int(offset))
        except (TypeError, ValueError):
            off = 0
        try:
            lim = max(1, min(200, int(limit)))
        except (TypeError, ValueError):
            lim = 12
        signed_in = bool(self._romm_public().get("signed_in"))
        local_dirs = self._local_rom_dirs()
        local_group_count = sum(1 for group in self._install_groups if group.get("has_local"))
        romm_group_count = sum(1 for group in self._install_groups if group.get("has_romm"))
        platforms = {str(group.get("system") or "") for group in self._install_groups if group.get("system")}
        return {
            "items": filtered[off : off + lim],
            "total": total,
            "offset": off,
            "limit": lim,
            "include_non_easy": bool(include_non_easy),
            "mode": mode_key,
            "filter_counts": filter_counts,
            "category_counts": {
                "easy": easy_count,
                "non_easy": non_easy_count,
                "emulation": emulation_count,
            },
            "available_total": total_available,
            "hidden_count": max(0, total_available - total),
            "filters": {
                "easy": filter_easy if flag_mode else True,
                "non_easy": filter_non_easy if flag_mode else bool(include_non_easy),
                "emulation": filter_emulation if flag_mode else False,
            },
            "romm_signed_in": signed_in,
            "romm_configured": bool(str(self.settings.data.get("romm_url") or "").strip()),
            "romm_error": self._romm_error,
            "romm_games": romm_group_count,
            "local_rom_dirs": local_dirs,
            "local_games": local_group_count,
            "platforms": len(platforms),
            "local_warnings": list(self._local_scan.get("warnings") or []),
            "non_easy_total": non_easy_total,
        }

    # ---- RetroDECK installation ----
    def start_retrodeck_install(self) -> dict:
        self._configure_launcher()
        self._refresh_retrodeck()
        if self._retrodeck.installed:
            raise RecompDeckError(
                "RetroDECK is already installed. Open it once to finish setup if needed."
            )
        active = any(
            j.get("target_id") == "retrodeck"
            and j.get("kind") == "retrodeck-install"
            and j.get("state") in ("queued", "running")
            for j in self.jobs.list()
        )
        if active:
            raise RecompDeckError("RetroDECK is already being installed.")

        def work(ctx):
            ctx.phase("install", "Installing RetroDECK from Flathub...")
            ctx.progress(0.0, "Installing RetroDECK from Flathub...")
            try:
                result = retrodeck_lib.install_retrodeck(
                    self.env,
                    progress=ctx.progress,
                    log=ctx.log,
                    cancel=ctx.cancel_event,
                )
            except Cancelled:
                raise
            self._refresh_retrodeck()
            info = self._retrodeck
            result["installed"] = bool(info.installed)
            result["ready"] = bool(info.ready)
            if info.installed and not info.ready:
                ctx.log("Installed RetroDECK. Open it once to finish its first-run setup.")
            ctx.phase(
                "done",
                "RetroDECK installed. Open it once to finish setup."
                if info.installed and not info.ready
                else "RetroDECK installed.",
            )
            ctx.progress(1.0, "RetroDECK installed.")
            return result

        return self.jobs.start("retrodeck-install", "retrodeck", "RetroDECK", work)

    def open_retrodeck(self) -> dict:
        self._configure_launcher()
        self._refresh_retrodeck()
        if not self._retrodeck.installed:
            raise RecompDeckError("RetroDECK is not installed yet.")
        return retrodeck_lib.open_retrodeck(self.env)

    def start_update(
        self,
        recomp_id: str,
        target_tag: Optional[str] = None,
        *,
        prepare_opts: Optional[dict[str, bool]] = None,
    ) -> dict:
        self._configure_launcher()
        if self._library is None:
            raise LibraryError(self._library_error or "No RecompLauncher data folder found.")
        if self._library.read_only_reason:
            raise LibraryError(self._library.read_only_reason)
        entry = self._library.installed.get(recomp_id)
        if not isinstance(entry, dict):
            raise RecompDeckError("This recomp is not installed.")
        if self.running_check():
            raise BusyError("Close RecompLauncher before updating recomps and try again.")
        name = str(entry.get("name") or recomp_id)

        def work(ctx):
            catalog = self._last_catalog.data if self._last_catalog else None
            result = self.engine.update(
                recomp_id,
                target_tag=target_tag,
                ctx=ctx,
                job_id=ctx.job.id,
                catalog=catalog,
                prepare_opts=prepare_opts,
            )
            with self._lock:
                self._update_results[recomp_id] = {"available": False, "status": "updated"}
                self._last_refresh = None
            return result

        return self.jobs.start("update", recomp_id, name, work)

    def _profile_from_entry(self, entry: Optional[dict]) -> Optional[Profile]:
        if not isinstance(entry, dict):
            return None
        try:
            return profile_from_catalog(entry, str(entry.get("tag") or ""))
        except Exception:
            return None

    def _profile_for_installed(self, recomp_id: str, entry: dict) -> Optional[Profile]:
        manifest = entry.get("release_file")
        if isinstance(manifest, dict):
            try:
                profile = parse_profile(manifest)
                if profile.games:
                    return profile
            except Exception:
                profile = None
            catalog_entry = self._catalog_entry_for(recomp_id)
            if isinstance(catalog_entry, dict) and catalog_entry.get("games"):
                try:
                    merged = profile_from_catalog(
                        {
                            "tag": str(entry.get("tag") or ""),
                            "launcher": manifest,
                            "games": catalog_entry.get("games"),
                        },
                        str(entry.get("tag") or ""),
                    )
                    if merged is not None:
                        return merged
                except Exception:
                    pass
            if profile is not None:
                return profile
        catalog_entry = self._catalog_entry_for(recomp_id)
        return self._profile_from_entry(catalog_entry)

    def _catalog_for_game(
        self, catalog_entry: Optional[dict], game_id: Optional[str]
    ) -> Optional[dict]:
        if not isinstance(catalog_entry, dict) or not game_id:
            return catalog_entry
        games = catalog_entry.get("games")
        if not isinstance(games, list):
            return catalog_entry
        match = next(
            (g for g in games if isinstance(g, dict) and str(g.get("id") or "") == game_id),
            None,
        )
        if match is None:
            return catalog_entry
        merged = copy.deepcopy(catalog_entry)
        for key in ("cover", "grid", "hero", "hero_4k", "logo", "icon"):
            value = match.get(key)
            if isinstance(value, str) and value.strip():
                merged[key] = value.strip()
        return merged

    def _installed_games_public(
        self,
        recomp_id: str,
        entry: dict,
        profile: Optional[Profile],
        steam_ids: set[str],
    ) -> list[dict]:
        if profile is None or not profile.is_pack():
            return []
        games_map = entry.get("games") if isinstance(entry.get("games"), dict) else {}
        configured = {str(k) for k in games_map if isinstance(k, str)}
        out: list[dict] = []
        for group in profile.game_groups():
            game = group[0]
            if game.id not in configured:
                continue
            full_id = f"{recomp_id}--{game.id}"
            out.append(
                {
                    "id": game.id,
                    "name": game.name,
                    "full_id": full_id,
                    "in_steam": full_id in steam_ids,
                }
            )
        return out

    def _dump_inputs(
        self,
        profile: Profile,
        input_path: Optional[str],
        input_paths: Optional[dict[str, str]],
    ) -> list[tuple[InputSpec, str]]:
        provided: dict[str, str] = {}
        if isinstance(input_paths, dict):
            for key, value in input_paths.items():
                if isinstance(key, str) and isinstance(value, str) and value:
                    provided[key] = value
        main = profile.main_input()
        if isinstance(input_path, str) and input_path and main is not None:
            provided.setdefault(main.id, input_path)
        out: list[tuple[InputSpec, str]] = []
        for spec in profile.inputs:
            if spec.dumps and spec.id in provided:
                out.append((spec, provided[spec.id]))
        return out

    def _validate_dump_selection(
        self,
        profile: Optional[Profile],
        input_path: Optional[str],
        input_paths: Optional[dict[str, str]],
    ) -> None:
        if profile is None:
            return
        for spec, selected in self._dump_inputs(profile, input_path, input_paths):
            if selected.startswith(romm_library.ROMM_VIRTUAL_PREFIX):
                rom = next(
                    (item for item in self._romm_roms if str(item.get("path") or "") == selected),
                    None,
                )
                if rom is None:
                    continue
                result = dumpcheck.check_romm_entry(rom, spec.dumps)
                if result.status == "mismatch":
                    label = str(rom.get("name") or selected)
                    raise RecompDeckError(dumpcheck.mismatch_message(label, result))
                continue
            path = Path(selected)
            if not path.is_file():
                continue
            result = dumpcheck.check_local(path, spec.dumps)
            if result.status == "mismatch":
                raise RecompDeckError(dumpcheck.mismatch_message(path.name, result))
            if result.status == "unknown":
                raise RecompDeckError(result.error or f"Could not verify the ROM dump '{path.name}'.")

    def _installed_dump_warning(self, recomp_id: str, entry: dict) -> Optional[str]:
        profile: Optional[Profile] = None
        release_manifest = entry.get("release_file")
        if isinstance(release_manifest, dict):
            try:
                profile = parse_profile(release_manifest)
            except Exception:
                profile = None
        if profile is None:
            catalog = self._last_catalog.data if self._last_catalog else None
            catalog_entry = app_by_id(catalog, recomp_id) if catalog else None
            profile = self._profile_from_entry(catalog_entry)
        if profile is None:
            return None
        setup = entry.get("setup_inputs")
        if not isinstance(setup, dict):
            return None
        for spec in profile.inputs:
            if not spec.dumps:
                continue
            value = setup.get(spec.id)
            if not isinstance(value, str) or not value or value.startswith(romm_library.ROMM_VIRTUAL_PREFIX):
                continue
            path = Path(value)
            if not path.is_file():
                continue
            result = dumpcheck.check_local(path, spec.dumps)
            if result.status == "mismatch":
                return dumpcheck.mismatch_message(path.name, result)
        return None

    def start_install(
        self,
        app_id: str,
        input_path: Optional[str] = None,
        *,
        input_paths: Optional[dict[str, str]] = None,
        prepare_opts: Optional[dict[str, bool]] = None,
        add_to_steam: bool = False,
        game_id: Optional[str] = None,
    ) -> dict:
        self._configure_launcher()
        if self._library is None:
            raise LibraryError(self._library_error or "No RecompLauncher data folder found.")
        if self._library.read_only_reason:
            raise LibraryError(self._library.read_only_reason)
        if self.running_check():
            raise BusyError("Close RecompLauncher before installing recomps and try again.")
        catalog = self._last_catalog.data if self._last_catalog else None
        entry = app_by_id(catalog, app_id) if catalog else None
        installed_entry = self._library.installed.get(app_id)
        if isinstance(installed_entry, dict):
            installed_profile = self._profile_for_installed(app_id, installed_entry)
            can_add = bool(
                game_id
                and installed_profile is not None
                and installed_profile.is_pack()
                and installed_profile.game(game_id) is not None
                and isinstance(installed_entry.get("games"), dict)
                and game_id not in installed_entry.get("games", {})
            )
            if not can_add:
                raise RecompDeckError("This recomp is already installed.")
        matching = [c for c in self._candidates if c.get("id") == app_id]
        if game_id:
            candidate = next((c for c in matching if c.get("game_id") == game_id), None)
            if candidate is None:
                candidate = next((c for c in matching if c.get("uid") == f"{app_id}--{game_id}"), None)
        else:
            candidate = None
            if input_path:
                for item in matching:
                    paths = [item.get("selected_path")]
                    for inp in item.get("inputs") or []:
                        if isinstance(inp, dict):
                            paths.append(inp.get("selected_path"))
                            paths.extend(m.get("path") for m in inp.get("matches") or [] if isinstance(m, dict))
                    if input_path in paths:
                        candidate = item
                        break
            if candidate is None:
                candidate = matching[0] if matching else None
        if isinstance(installed_entry, dict) and candidate is not None and candidate.get("game_id"):
            if not game_id:
                game_id = str(candidate.get("game_id") or "")
        if candidate is None:
            if entry is None:
                raise RecompDeckError("Unknown recomp. Refresh the list first.")
            name = str(entry.get("name") or app_id)
        else:
            if not candidate.get("supported", True):
                raise RecompDeckError(candidate.get("unsupported_reason") or "This recomp is not supported yet.")
            name = str(candidate.get("name") or app_id)
            if not game_id and candidate.get("game_id"):
                game_id = str(candidate.get("game_id") or "")
        if not input_path and candidate and isinstance(candidate.get("matches"), list) and candidate["matches"]:
            input_path = candidate["matches"][0].get("path")
        if not input_path and (not input_paths):
            raise RecompDeckError("Choose a ROM for this recomp first.")
        if input_paths is None:
            input_paths = {}
            if input_path:
                input_id = candidate.get("input_id", "game") if candidate else "game"
                input_paths[str(input_id)] = input_path
        profile = self._profile_from_entry(entry or candidate)
        if isinstance(installed_entry, dict) and profile is None:
            profile = self._profile_for_installed(app_id, installed_entry)
        if profile is not None and profile.is_pack():
            if not game_id:
                provided_keys = set(input_paths)
                game_matches = [
                    group[0]
                    for group in profile.game_groups()
                    if set(group[0].inputs) & provided_keys
                ]
                if len(game_matches) == 1:
                    game_id = game_matches[0].id
            if game_id and profile.game(game_id) is None:
                raise RecompDeckError(f"This recomp has no game named '{game_id}'.")
        self._validate_dump_selection(profile, input_path, input_paths)
        input_sources: dict[str, dict[str, Any]] = {}
        main_spec = None
        if profile is not None:
            main_spec = (
                profile.main_input_for_game(game_id)
                if game_id and profile.games
                else profile.main_input()
            )
        main_id = main_spec.id if main_spec is not None else str((candidate or {}).get("input_id") or "game")
        for key, value in (input_paths or {}).items():
            if isinstance(key, str) and isinstance(value, str) and value.startswith(romm_library.ROMM_VIRTUAL_PREFIX):
                input_sources[key] = {"source": "romm", "romm_ref": value}
        if isinstance(input_path, str) and input_path.startswith(romm_library.ROMM_VIRTUAL_PREFIX):
            input_sources.setdefault(main_id, {"source": "romm", "romm_ref": input_path})
        has_remote = any(
            isinstance(value, str) and value.startswith(romm_library.ROMM_VIRTUAL_PREFIX)
            for value in [input_path, *input_paths.values()]
        )
        if has_remote and not str(self.settings.data.get("romm_api_token") or ""):
            raise RommAuthError("Sign in to RomM before installing a ROM from RomM.")
        system_hint = str((candidate or entry or {}).get("origin") or "").strip().lower()
        if not system_hint:
            local_paths = [
                value
                for value in [input_path, *input_paths.values()]
                if isinstance(value, str)
                and value
                and not value.startswith(romm_library.ROMM_VIRTUAL_PREFIX)
            ]
            local_by_path = {
                os.path.normpath(str(item.get("path") or "")): str(item.get("system") or "")
                for item in self._local_roms
                if item.get("path")
            }
            for value in local_paths:
                system_hint = local_by_path.get(os.path.normpath(value), "")
                if not system_hint:
                    system_hint = roms._detect_system(Path(value))
                if system_hint:
                    break
        if not system_hint and candidate:
            for match in candidate.get("matches") or []:
                if isinstance(match, dict) and isinstance(match.get("system"), str):
                    system_hint = match["system"].strip().lower()
                    if system_hint:
                        break

        def work(ctx):
            resolved_input_path = input_path
            resolved_inputs = dict(input_paths or {})
            remote_refs: list[str] = []
            for value in [input_path, *resolved_inputs.values()]:
                if isinstance(value, str) and value.startswith(romm_library.ROMM_VIRTUAL_PREFIX):
                    if value not in remote_refs:
                        remote_refs.append(value)
            if remote_refs:
                client = self._romm_client(require_token=True)
                dest_dir = self._resolve_romm_download_dir(system_hint or None)
                downloaded: dict[str, str] = {}
                created_remote: set[str] = set()
                total_refs = len(remote_refs)
                for index, remote_ref in enumerate(remote_refs):
                    label = remote_ref.rsplit("/", 1)[-1]

                    def on_progress(done: int, total: int, index: int = index, label: str = label) -> None:
                        fraction = (index + ((done / total) if total else 0.0)) / total_refs
                        ctx.download_progress(
                            done,
                            total,
                            fraction=min(0.49, fraction * 0.5),
                            message=f"Downloading {label} from RomM...",
                        )

                    ctx.phase("download", f"Downloading {label} from RomM...")
                    ctx.progress(min(0.49, (index / total_refs) * 0.5), f"Downloading {label} from RomM...")
                    existed = False
                    try:
                        _rom_id, filename = romm_library.parse_virtual_rom_path(remote_ref) or (0, "")
                        if filename:
                            existed = (dest_dir / filename).exists() or (dest_dir / filename).is_symlink()
                    except Exception:
                        existed = False
                    local_path = romm_downloads.download_rom_path(
                        client,
                        remote_ref,
                        dest_dir,
                        progress=on_progress,
                        cancel=ctx.cancel_event,
                        log=ctx.log,
                    )
                    try:
                        parsed_ref = romm_library.parse_virtual_rom_path(remote_ref)
                        ref_id = int(parsed_ref[0]) if parsed_ref else None
                    except Exception:
                        ref_id = None
                    try:
                        ref_size = int(local_path.stat().st_size)
                    except OSError:
                        ref_size = 0
                    self._download_registry.record(
                        local_path,
                        romm_ref=remote_ref,
                        romm_id=ref_id,
                        size=ref_size,
                    )
                    if not existed and str(local_path) not in created_remote:
                        created_remote.add(str(local_path))
                    downloaded[remote_ref] = str(local_path)
                if isinstance(resolved_input_path, str) and resolved_input_path in downloaded:
                    resolved_input_path = downloaded[resolved_input_path]
                resolved_inputs = {
                    key: (downloaded[value] if isinstance(value, str) and value in downloaded else value)
                    for key, value in resolved_inputs.items()
                }
                for key, value in resolved_inputs.items():
                    if (
                        isinstance(key, str)
                        and key in input_sources
                        and isinstance(value, str)
                        and not value.startswith(romm_library.ROMM_VIRTUAL_PREFIX)
                    ):
                        input_sources[key]["local_path"] = value
                if (
                    isinstance(resolved_input_path, str)
                    and not resolved_input_path.startswith(romm_library.ROMM_VIRTUAL_PREFIX)
                    and main_id in input_sources
                ):
                    input_sources[main_id]["local_path"] = resolved_input_path
                try:
                    self._validate_dump_selection(profile, resolved_input_path, resolved_inputs)
                except Exception:
                    for value in created_remote:
                        try:
                            Path(value).unlink(missing_ok=True)
                        except OSError:
                            pass
                    raise
            result = None
            try:
                result = self.engine.install(
                    app_id,
                    input_path=resolved_input_path,
                    input_paths=resolved_inputs,
                    prepare_opts=prepare_opts,
                    ctx=ctx,
                    job_id=ctx.job.id,
                    catalog=catalog,
                    input_sources=input_sources,
                    game_id=game_id,
                )
            except Exception as exc:
                if remote_refs and ("ROM dump" in str(exc) or "supported ROM dump" in str(exc)):
                    for ref in remote_refs:
                        value = downloaded.get(ref)
                        if value and value in created_remote:
                            try:
                                Path(value).unlink(missing_ok=True)
                            except OSError:
                                pass
                raise
            with self._lock:
                self._candidates = [c for c in self._candidates if c.get("id") != app_id]
                self._last_refresh = None
            if remote_refs:
                self._refresh_local_library()
            if add_to_steam:
                ctx.phase("steam", "Adding to Steam...")
                ctx.progress(0.98, "Adding to Steam...")
                try:
                    lib_path = self.engine.library_path
                    installed_lib = load_library(lib_path) if lib_path else None
                    installed_entry = (
                        installed_lib.installed.get(app_id) if installed_lib else None
                    ) or (self._library.installed.get(app_id) if self._library else None) or {}
                    catalog_entry = (
                        app_by_id(catalog, app_id)
                        if isinstance(catalog, dict)
                        else self._catalog_entry_for(app_id)
                    )
                    steam_profile = self._profile_for_installed(app_id, installed_entry) or profile
                    steam_result = None
                    if (
                        steam_profile is not None
                        and steam_profile.is_pack()
                        and isinstance(result.get("game_id"), str)
                    ):
                        selected_gid = str(result.get("game_id") or "")
                        selected_game = steam_profile.game(selected_gid)
                        if selected_game is not None:
                            steam_result = add_game_to_steam(
                                app_id,
                                installed_entry,
                                env=self.env,
                                data_dir=lib_path.parent if lib_path else None,
                                restart=False,
                                catalog_entry=self._catalog_for_game(catalog_entry, selected_gid),
                                http=self.http,
                                asset_cache_dir=self.settings_dir / "steam-art",
                                shortcut_id=f"{app_id}--{selected_gid}",
                                game_name=selected_game.name,
                            )
                    if steam_result is None:
                        steam_result = add_game_to_steam(
                            app_id,
                            installed_entry,
                            env=self.env,
                            data_dir=lib_path.parent if lib_path else None,
                            restart=False,
                            catalog_entry=catalog_entry,
                            http=self.http,
                            asset_cache_dir=self.settings_dir / "steam-art",
                        )
                    for art_error in steam_result.get("art_errors") or []:
                        ctx.log(str(art_error))
                    result["steam"] = steam_result
                    result["steam_restart_required"] = True
                    ctx.log("Added to Steam's Non-Steam Games.")
                    ctx.phase("done", "Installed and added to Steam. Restart Steam to see it.")
                    ctx.progress(1.0, "Installed and added to Steam.")
                except Exception as exc:
                    result["steam_error"] = str(exc)
                    ctx.log(f"Adding to Steam failed: {exc}")
                    ctx.phase("done", "Installed, but adding to Steam failed.")
            self._configure_launcher()
            try:
                self._rebuild_match_state()
            except Exception as exc:  # defensive: refresh can retry later
                ctx.log(f"Library state refresh deferred: {exc}")
            return result

        return self.jobs.start("install", app_id, name, work)

    def start_rebuild(self, recomp_id: str) -> dict:
        self._configure_launcher()
        if self._library is None:
            raise LibraryError(self._library_error or "No RecompLauncher data folder found.")
        if self._library.read_only_reason:
            raise LibraryError(self._library.read_only_reason)
        entry = self._library.installed.get(recomp_id)
        if not isinstance(entry, dict):
            raise RecompDeckError("This recomp is not installed.")
        if entry.get("local"):
            raise RecompDeckError("Local builds cannot be rebuilt from RecompLauncher's setup.")
        if entry.get("proton"):
            raise RecompDeckError("Proton builds cannot be rebuilt in this version.")
        if self.running_check():
            raise BusyError("Close RecompLauncher before rebuilding recomps and try again.")
        if any(
            j.get("target_id") == recomp_id and j.get("state") in ("queued", "running")
            for j in self.jobs.list()
        ):
            raise BusyError("A job is already running for this recomp.")
        profile = self._profile_for_installed(recomp_id, copy.deepcopy(entry))
        if profile is None or not profile.needs_setup():
            raise RecompDeckError("This recomp has no local setup/build to rebuild.")
        name = str(entry.get("name") or recomp_id)

        def work(ctx):
            ctx.phase("setup", "Rebuilding game...")
            ctx.progress(0.0, "Rebuilding game...")
            result = self.engine.rebuild(
                recomp_id,
                profile=profile,
                ctx=ctx,
                job_id=ctx.job.id,
            )
            with self._lock:
                self._last_refresh = None
            return result

        return self.jobs.start("rebuild", recomp_id, name, work)

    def add_installed_to_steam(self, recomp_id: str) -> dict:
        self._configure_launcher()
        if self._library is None:
            raise LibraryError(self._library_error or "No RecompLauncher data folder found.")
        if self._library.read_only_reason:
            raise LibraryError(self._library.read_only_reason)
        entry = self._library.installed.get(recomp_id)
        if not isinstance(entry, dict):
            raise RecompDeckError("This recomp is not installed.")
        if self.running_check():
            raise BusyError("Close RecompLauncher before adding recomps to Steam and try again.")
        name = str(entry.get("name") or recomp_id)
        entry_copy = copy.deepcopy(entry)
        catalog_entry = self._catalog_entry_for(recomp_id)
        lib_path = self.engine.library_path

        profile = self._profile_for_installed(recomp_id, entry_copy)
        games_map = entry_copy.get("games") if isinstance(entry_copy.get("games"), dict) else {}
        targets: list[tuple[Optional[str], Optional[str], Optional[str]]] = []
        if profile is not None and profile.is_pack():
            for group in profile.game_groups():
                game = group[0]
                if game.id in games_map:
                    targets.append((f"{recomp_id}--{game.id}", game.name, game.id))
        if not targets:
            targets = [(None, None, None)]

        def work(ctx):
            ctx.phase("steam", "Adding to Steam...")
            ctx.progress(0.2, "Adding to Steam...")
            results: list[dict] = []
            try:
                for shortcut_id, game_name, game_id in targets:
                    result = add_game_to_steam(
                        recomp_id,
                        entry_copy,
                        env=self.env,
                        data_dir=Path(lib_path).parent if lib_path else None,
                        restart=False,
                        catalog_entry=self._catalog_for_game(catalog_entry, game_id),
                        http=self.http,
                        asset_cache_dir=self.settings_dir / "steam-art",
                        shortcut_id=shortcut_id,
                        game_name=game_name,
                    )
                    for art_error in result.get("art_errors") or []:
                        ctx.log(str(art_error))
                    results.append(result)
            except Exception as exc:
                raise SteamError(str(exc)) from exc
            if len(results) == 1:
                result = results[0]
            else:
                result = dict(results[-1])
                result["games"] = results
                result["added"] = len(results)
            result["steam_restart_required"] = True
            ctx.log("Added to Steam's Non-Steam Games.")
            ctx.phase("done", "Added to Steam. Restart Steam to see it.")
            ctx.progress(1.0, "Added to Steam.")
            return result

        return self.jobs.start("steam", recomp_id, name, work)

    def restart_steam(self) -> dict:
        def work(ctx):
            ctx.phase("steam", "Restarting Steam...")
            ctx.progress(0.2, "Restarting Steam...")
            try:
                info = steam_lib.restart_steam(env=self.env)
            except Exception as exc:
                raise SteamError(str(exc)) from exc
            info = info if isinstance(info, dict) else {}
            if info.get("already_restarted"):
                ctx.log("Steam was already restarted; new Steam instance detected.")
            else:
                ctx.log("Restarted Steam.")
            ctx.phase("done", "Steam restarted.")
            ctx.progress(1.0, "Steam restarted.")
            return {
                "restarted": True,
                "was_running": bool(info.get("was_running")),
                "stopped": bool(info.get("stopped")),
                "already_restarted": bool(info.get("already_restarted")),
                "already_running": bool(info.get("already_running")),
                "started_by_plugin": bool(info.get("started_by_plugin")),
            }

        return self.jobs.start("steam-restart", "steam", "Steam", work)

    def start_launcher_install(self) -> dict:
        self._configure_launcher()
        if self._launcher_command is not None:
            raise RecompDeckError("RecompLauncher is already installed.")
        active = any(
            j.get("target_id") == "recomplauncher" and j.get("state") in ("queued", "running")
            for j in self.jobs.list()
        )
        if active:
            raise RecompDeckError("RecompLauncher is already being downloaded.")

        def work(ctx):
            ctx.phase("metadata", "Checking the latest RecompLauncher...")
            info = launcher.launcher_release_info(self.http, self.api_base)
            ctx.log(f"RecompLauncher {info['version']} is available for Linux.")
            ctx.phase("download", f"Downloading RecompLauncher {info['version']}...")
            ctx.progress(0.0, f"Downloading RecompLauncher {info['version']}...")

            def on_progress(done: int, total: int) -> None:
                fraction = (done / total) if total else 0.0
                ctx.download_progress(
                    done,
                    total,
                    fraction=min(0.99, fraction),
                    message=f"Downloading RecompLauncher {info['version']}...",
                )

            result = launcher.install_launcher(
                self.http,
                self.env,
                info,
                progress=on_progress,
                cancel=ctx.cancel_event,
            )
            ctx.log(f"Installed RecompLauncher {result['version']} at {result['path']}.")
            self._configure_launcher()
            ctx.phase("done", "RecompLauncher installed. Open it once to finish setup.")
            ctx.progress(1.0, "RecompLauncher installed.")
            return result

        return self.jobs.start("launcher", "recomplauncher", "RecompLauncher", work)

    def open_recomp_launcher(self) -> dict:
        self._configure_launcher()
        if self._launcher_command is None:
            raise RecompDeckError("RecompLauncher is not installed yet.")
        data_dir = self._discovery.data_dir if self._discovery and self._discovery.found else None
        setup_already_done = bool(
            self._library is not None and self._library.settings.get("setup_done") is True
        )
        session = launcher.session_env(self.env)
        if launcher.is_gaming_mode(session):
            result = steam_lib.open_launcher_in_steam(
                self._launcher_command,
                self.env,
                self.settings_dir,
                onboarding=not setup_already_done,
            )
            pid = result.get("pid")
            if not setup_already_done and isinstance(pid, int) and pid > 1:
                self._launched_launcher_pid = pid
                self._launched_launcher_process_group = False
                app_id = result.get("steam_app_id")
                self._launched_launcher_steam_app_id = (
                    int(app_id) if isinstance(app_id, int) and app_id > 0 else None
                )
                if self._launched_launcher_steam_app_id is not None:
                    if data_dir is not None:
                        library_path = Path(data_dir) / "library.json"
                    else:
                        override = str(self.settings.data.get("data_dir") or "").strip()
                        if override:
                            library_root = Path(override).expanduser()
                        else:
                            library_root = launcher.default_data_dir(
                                self.env,
                                flatpak=self._launcher_command.kind == "flatpak",
                            )
                        library_path = library_root / "library.json"
                    self._arm_launcher_setup_watch(
                        self._launched_launcher_steam_app_id,
                        pid,
                        library_path,
                    )
            return {key: value for key, value in result.items() if key != "pid"}
        result = launcher.open_launcher(
            self.env, data_dir, setup_done=setup_already_done
        )
        pid = result.get("pid")
        if not setup_already_done and isinstance(pid, int) and pid > 1:
            self._launched_launcher_pid = pid
            self._launched_launcher_process_group = True
            self._launched_launcher_steam_app_id = None
        return {key: value for key, value in result.items() if key != "pid"}

    def _local_rom_root(self) -> Path:
        dirs = self._local_rom_dirs()
        if dirs:
            return Path(dirs[0]).expanduser()
        lib = self._library
        if lib is not None:
            raw_dirs = lib.settings.get("rom_dirs")
            if isinstance(raw_dirs, list):
                for item in raw_dirs:
                    if isinstance(item, str) and item.strip():
                        return Path(item).expanduser()
        home = Path(self.env.get("HOME") or Path.home())
        return home / "ROMs"

    def open_local_rom_folder(self) -> dict:
        self._configure_launcher()
        return launcher.open_folder(self._local_rom_root(), self.env)

    def delete_installed(self, recomp_id: str) -> dict:
        self._configure_launcher()
        if self._library is None:
            raise LibraryError(self._library_error or "No RecompLauncher data folder found.")
        if self._library.read_only_reason:
            raise LibraryError(self._library.read_only_reason)
        entry = self._library.installed.get(recomp_id)
        if not isinstance(entry, dict):
            raise RecompDeckError("This recomp is not installed.")
        if self.running_check():
            raise BusyError("Close RecompLauncher before deleting recomps and try again.")
        active = any(
            j.get("target_id") == recomp_id and j.get("state") in ("queued", "running")
            for j in self.jobs.list()
        )
        if active:
            raise RecompDeckError("A job is already running for this recomp.")
        name = str(entry.get("name") or recomp_id)
        lib_path = self.engine.library_path

        def work(ctx):
            ctx.phase("delete", "Deleting installed files...")
            ctx.progress(0.15, "Deleting installed files...")
            result = self.engine.delete(recomp_id, ctx=ctx, job_id=ctx.job.id)
            ctx.check_cancel()
            rom_results: list[dict[str, Any]] = []
            for raw_rom, source in self._recomp_rom_sources(entry):
                info = self._delete_managed_rom(
                    raw_rom, source=source, recomp_id=recomp_id
                )
                rom_results.append(info)
                if info.get("removed"):
                    ctx.log(f"Removed downloaded RomM ROM: {raw_rom} ({info.get('bytes', 0)} bytes).")
                else:
                    ctx.log(f"Kept downloaded ROM {raw_rom}: {info.get('reason') or 'not removed'}.")
            if rom_results:
                result["rom_cleanup"] = rom_results
                result["rom_removed_bytes"] = sum(int(item.get("bytes") or 0) for item in rom_results if item.get("removed"))
            ctx.phase("steam", "Removing from Steam...")
            extra_ids = set()
            if isinstance(entry.get("games"), dict):
                for game_id in entry.get("games").keys():
                    if isinstance(game_id, str) and game_id:
                        extra_ids.add(f"{recomp_id}--{game_id}")
            try:
                steam_result = remove_game_from_steam(
                    recomp_id,
                    env=self.env,
                    data_dir=Path(lib_path).parent if lib_path else None,
                    restart=False,
                    extra_ids=extra_ids or None,
                )
                result["steam"] = steam_result
                result["steam_restart_required"] = bool(steam_result.get("removed"))
                if steam_result.get("removed"):
                    ctx.log("Removed from Steam's Non-Steam Games.")
                if steam_result.get("errors"):
                    ctx.log("Steam shortcut cleanup: " + "; ".join(str(e) for e in steam_result["errors"]))
            except Exception as exc:
                result["steam_error"] = str(exc)
                ctx.log(f"Removing from Steam failed: {exc}")
            with self._lock:
                self._last_refresh = None
            self._configure_launcher()
            try:
                self._rebuild_match_state()
            except Exception as exc:  # defensive: refresh can retry later
                ctx.log(f"Library state refresh deferred: {exc}")
            message = "Deleted."
            if result.get("kept_files"):
                message = f"Deleted; kept {result['kept_files']} user file(s) in .backups."
            elif result.get("kept_folder"):
                message = "Removed from library; folder kept in .backups."
            removed_roms = [item for item in result.get("rom_cleanup") or [] if item.get("removed")]
            if removed_roms:
                freed_mb = int(result.get("rom_removed_bytes") or 0) / (1024 * 1024)
                message += f" Removed {len(removed_roms)} downloaded ROM(s), freed {freed_mb:.1f} MB."
            if result.get("steam_error"):
                message += " Steam cleanup failed."
            ctx.phase("done", message)
            ctx.progress(1.0, message)
            return result

        return self.jobs.start("delete", recomp_id, name, work)

    def cancel_job(self, job_id: str) -> Optional[dict]:
        return self.jobs.cancel(job_id)

    def clear_jobs(self) -> dict:
        return {"cleared": self.jobs.clear_finished()}

    def get_job(self, job_id: str, include_log: bool = False) -> Optional[dict]:
        return self.jobs.get(job_id, include_log=include_log)

    def save_settings(self, patch: dict) -> dict:
        if not isinstance(patch, dict):
            raise RommConfigError("Settings must be an object.")
        clean: dict[str, Any] = {}
        old_data_dir = str(self.settings.data.get("data_dir") or "")
        data_dir_changed = False
        if isinstance(patch.get("data_dir"), str):
            clean["data_dir"] = patch["data_dir"].strip()
            data_dir_changed = clean["data_dir"] != old_data_dir
        if isinstance(patch.get("romm_download_dir"), str):
            clean["romm_download_dir"] = patch["romm_download_dir"].strip()
        if isinstance(patch.get("romm_allow_insecure_ssl"), bool):
            clean["romm_allow_insecure_ssl"] = patch["romm_allow_insecure_ssl"]
        if isinstance(patch.get("romm_saves_auto_download"), bool):
            clean["romm_saves_auto_download"] = patch["romm_saves_auto_download"]
        if isinstance(patch.get("recomp_saves_auto_sync"), bool):
            clean["recomp_saves_auto_sync"] = patch["recomp_saves_auto_sync"]
        for key in ("notify_updates", "notify_jobs", "notify_save_errors"):
            if isinstance(patch.get(key), bool):
                clean[key] = patch[key]
        old_local_dirs = self._local_rom_dirs()
        local_dirs_changed = False
        if isinstance(patch.get("local_rom_dirs"), list):
            cleaned_dirs: list[str] = []
            home = Path(self.env.get("HOME") or Path.home())
            for item in patch["local_rom_dirs"]:
                if not isinstance(item, str):
                    continue
                normalized = local_library.normalize_rom_dir(item, home=home)
                if normalized and normalized not in cleaned_dirs:
                    cleaned_dirs.append(normalized)
                if len(cleaned_dirs) >= local_library.MAX_LOCAL_DIRS:
                    break
            clean["local_rom_dirs"] = cleaned_dirs
            local_dirs_changed = cleaned_dirs != old_local_dirs
        if isinstance(patch.get("cleanup_whitelist"), list):
            clean["cleanup_whitelist"] = cleanup.normalise_whitelist(patch["cleanup_whitelist"])
        if isinstance(patch.get("setup_wizard_completed"), bool):
            clean["setup_wizard_completed"] = patch["setup_wizard_completed"]
        old_url = str(self.settings.data.get("romm_url") or "").strip()
        old_origin = ""
        if old_url:
            try:
                old_origin = romm_api.romm_origin(old_url)
            except RommError:
                old_origin = ""
        url_changed = False
        new_romm_url = old_url
        if isinstance(patch.get("romm_url"), str):
            raw_url = patch["romm_url"].strip()
            if raw_url:
                new_url = romm_api.normalize_romm_url(raw_url)
                new_origin = romm_api.romm_origin(new_url)
            else:
                new_url = ""
                new_origin = ""
            clean["romm_url"] = new_url
            new_romm_url = new_url
            if new_url != old_url or new_origin != old_origin:
                url_changed = True
                if not new_url or new_origin != old_origin:
                    clean.update(
                        {
                            "romm_api_token": "",
                            "romm_api_token_origin": "",
                            "romm_user": "",
                            "romm_server_version": "",
                        }
                    )
        self.settings.save(clean)
        if url_changed:
            if old_url:
                self._delete_romm_cache(old_url)
            if new_romm_url and new_romm_url != old_url:
                self._delete_romm_cache(new_romm_url)
        if data_dir_changed:
            with self._lock:
                self._override_roms = None
                self._update_results = {}
                self._candidates = []
                self._emulation_games = []
                self._install_groups = []
                self._last_refresh = None
                self._refresh_error = None
            self._configure_launcher()
        if local_dirs_changed:
            self._refresh_local_library()
            self._rebuild_match_state()
        if url_changed:
            with self._lock:
                self._override_roms = None
                self._romm_roms = []
                self._romm_platforms = []
                self._romm_fetched_at = 0
                self._romm_offline = False
                self._romm_error = None
                self._romm_from_cache = False
                self._candidates = []
                self._emulation_games = []
                self._install_groups = []
                self._last_refresh = None
        return self.get_snapshot()

    def close(self) -> None:
        self.stop_watcher()
        self.jobs.close()
