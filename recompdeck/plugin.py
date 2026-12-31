"""Decky Loader plugin backend entry point."""

from __future__ import annotations

import asyncio
import functools
import os
import threading
from typing import Any, Optional

try:  # Decky's loader injects the `decky` module; tests run without it.
    import decky  # type: ignore

    _LOG = getattr(decky, "logger", None)
except Exception:  # pragma: no cover - only in standalone use
    import logging

    decky = None
    _LOG = logging.getLogger("recompdeck")

from .errors import RecompDeckError
from .service import RecompService


def _log(level: str, message: str) -> None:
    if _LOG is not None:
        try:
            getattr(_LOG, level)(f"[RecompDeck] {message}")
            return
        except Exception:
            pass


class Plugin:
    _service: Optional[RecompService] = None
    _service_lock = threading.Lock()

    def _ensure_service(self) -> RecompService:
        if Plugin._service is None:
            with Plugin._service_lock:
                if Plugin._service is None:
                    settings_dir = os.environ.get("DECKY_PLUGIN_SETTINGS_DIR")
                    runtime_dir = os.environ.get("DECKY_PLUGIN_RUNTIME_DIR")
                    Plugin._service = RecompService(settings_dir=settings_dir, runtime_dir=runtime_dir)
        return Plugin._service

    async def _call(self, fn, *args, **kwargs):
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, functools.partial(fn, *args, **kwargs))

    async def _main(self):
        _log("info", "plugin loaded")
        service = await self._call(self._ensure_service)
        try:
            await self._call(service.start_watcher)
        except AttributeError:
            pass
        return None

    async def _unload(self):
        service = Plugin._service
        if service is not None:
            await self._call(service.close)
        Plugin._service = None
        _log("info", "plugin unloaded")
        return None

    async def get_snapshot(self) -> dict:
        service = await self._call(self._ensure_service)
        return await self._call(service.get_snapshot)

    async def refresh(self, force: bool = False) -> dict:
        service = await self._call(self._ensure_service)
        try:
            return await self._call(service.refresh, bool(force))
        except RecompDeckError as exc:
            _log("warning", f"refresh failed: {exc}")
            raise

    async def poll_notifications(self) -> list:
        service = await self._call(self._ensure_service)
        return await self._call(service.poll_notifications)

    async def check_setup(self) -> dict:
        service = await self._call(self._ensure_service)
        return await self._call(service.check_setup)

    async def check_rom_dir(self, path: str, create: bool = False) -> dict:
        service = await self._call(self._ensure_service)
        return await self._call(service.check_rom_dir, path, bool(create))

    async def rescan_roms(self) -> dict:
        service = await self._call(self._ensure_service)
        return await self._call(service.rescan_roms)

    async def start_update(
        self,
        recomp_id: str,
        target_tag: Optional[str] = None,
        prepare_opts: Optional[dict] = None,
    ) -> dict:
        service = await self._call(self._ensure_service)
        return await self._call(
            service.start_update, recomp_id, target_tag, prepare_opts=prepare_opts
        )

    async def start_install(
        self,
        app_id: str,
        input_path: Optional[str] = None,
        input_paths: Optional[dict] = None,
        prepare_opts: Optional[dict] = None,
        add_to_steam: bool = False,
        game_id: Optional[str] = None,
    ) -> dict:
        service = await self._call(self._ensure_service)
        kwargs = {
            "input_paths": input_paths,
            "prepare_opts": prepare_opts,
            "add_to_steam": bool(add_to_steam),
        }
        if game_id is not None:
            kwargs["game_id"] = game_id
        return await self._call(
            service.start_install,
            app_id,
            input_path,
            **kwargs,
        )

    async def start_rebuild(self, recomp_id: str) -> dict:
        service = await self._call(self._ensure_service)
        return await self._call(service.start_rebuild, recomp_id)

    async def add_installed_to_steam(self, recomp_id: str) -> dict:
        service = await self._call(self._ensure_service)
        return await self._call(service.add_installed_to_steam, recomp_id)

    async def restart_steam(self) -> dict:
        service = await self._call(self._ensure_service)
        return await self._call(service.restart_steam)

    async def delete_installed(self, recomp_id: str) -> dict:
        service = await self._call(self._ensure_service)
        return await self._call(service.delete_installed, recomp_id)

    async def install_recomp_launcher(self) -> dict:
        service = await self._call(self._ensure_service)
        return await self._call(service.start_launcher_install)

    async def setup_recomp_launcher(self) -> dict:
        service = await self._call(self._ensure_service)
        return await self._call(service.setup_recomp_launcher)

    async def open_recomp_launcher(self) -> dict:
        service = await self._call(self._ensure_service)
        return await self._call(service.open_recomp_launcher)

    async def open_local_rom_folder(self) -> dict:
        service = await self._call(self._ensure_service)
        return await self._call(service.open_local_rom_folder)

    async def get_recomp_saves(self, recomp_id: str) -> dict:
        service = await self._call(self._ensure_service)
        return await self._call(service.get_recomp_saves, recomp_id)

    async def start_recomp_save_upload(self, recomp_id: str) -> dict:
        service = await self._call(self._ensure_service)
        return await self._call(service.start_recomp_save_upload, recomp_id)

    async def start_recomp_save_download(self, recomp_id: str, save_id: int) -> dict:
        service = await self._call(self._ensure_service)
        return await self._call(service.start_recomp_save_download, recomp_id, int(save_id))

    async def cancel_job(self, job_id: str) -> Optional[dict]:
        service = await self._call(self._ensure_service)
        return await self._call(service.cancel_job, job_id)

    async def clear_jobs(self) -> dict:
        service = await self._call(self._ensure_service)
        return await self._call(service.clear_jobs)

    async def scan_cleanup(self) -> dict:
        service = await self._call(self._ensure_service)
        return await self._call(service.scan_cleanup)

    async def start_cleanup(self) -> dict:
        service = await self._call(self._ensure_service)
        return await self._call(service.start_cleanup)

    async def get_job(self, job_id: str, include_log: bool = False) -> Optional[dict]:
        service = await self._call(self._ensure_service)
        return await self._call(service.get_job, job_id, bool(include_log))

    async def save_settings(self, patch: dict) -> dict:
        service = await self._call(self._ensure_service)
        return await self._call(service.save_settings, patch)

    async def romm_sign_in_password(
        self,
        username: str,
        password: str,
        romm_url: str = "",
        allow_insecure_ssl: Optional[bool] = None,
    ) -> dict:
        service = await self._call(self._ensure_service)
        return await self._call(
            service.romm_sign_in_password,
            username,
            password,
            romm_url,
            allow_insecure_ssl,
        )

    async def romm_sign_in_token(
        self,
        token: str,
        romm_url: str = "",
        allow_insecure_ssl: Optional[bool] = None,
    ) -> dict:
        service = await self._call(self._ensure_service)
        return await self._call(
            service.romm_sign_in_token,
            token,
            romm_url,
            allow_insecure_ssl,
        )

    async def romm_sign_in_pairing(
        self,
        code: str,
        romm_url: str = "",
        allow_insecure_ssl: Optional[bool] = None,
    ) -> dict:
        service = await self._call(self._ensure_service)
        return await self._call(
            service.romm_sign_in_pairing,
            code,
            romm_url,
            allow_insecure_ssl,
        )

    async def romm_sign_out(self) -> dict:
        service = await self._call(self._ensure_service)
        return await self._call(service.romm_sign_out)

    async def list_emulation(self, query: str = "", offset: int = 0, limit: int = 40) -> dict:
        service = await self._call(self._ensure_service)
        return await self._call(service.list_emulation, query, int(offset), int(limit))

    async def start_emulation(
        self, input_path: str, name: str = "", system: str = ""
    ) -> dict:
        service = await self._call(self._ensure_service)
        return await self._call(service.start_emulation, input_path, name, system)

    async def remove_emulation(self, shortcut_id: str) -> dict:
        service = await self._call(self._ensure_service)
        return await self._call(service.remove_emulation, shortcut_id)

    async def get_emulation_saves(
        self, game_id: str, input_path: str = "", romm_id: Optional[int] = None
    ) -> dict:
        service = await self._call(self._ensure_service)
        return await self._call(service.get_emulation_saves, game_id, input_path, romm_id)

    async def start_save_upload(
        self,
        game_id: str,
        input_path: str = "",
        local_name: str = "",
        romm_id: Optional[int] = None,
    ) -> dict:
        service = await self._call(self._ensure_service)
        return await self._call(
            service.start_save_upload, game_id, input_path, local_name, romm_id
        )

    async def start_save_download(
        self,
        game_id: str,
        input_path: str = "",
        save_id: Optional[int] = None,
        romm_id: Optional[int] = None,
    ) -> dict:
        service = await self._call(self._ensure_service)
        return await self._call(
            service.start_save_download, game_id, input_path, save_id, romm_id
        )

    async def list_firmware(self, query: str = "", limit: int = 100) -> dict:
        service = await self._call(self._ensure_service)
        return await self._call(service.list_firmware, query, int(limit))

    async def start_firmware_download(self, firmware_id: int) -> dict:
        service = await self._call(self._ensure_service)
        return await self._call(service.start_firmware_download, int(firmware_id))

    async def list_install_games(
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
        service = await self._call(self._ensure_service)
        return await self._call(
            service.list_install_games,
            query,
            int(offset),
            int(limit),
            bool(include_non_easy),
            str(mode or ""),
            show_easy,
            show_non_easy,
            show_emulation,
        )

    async def install_retrodeck(self) -> dict:
        service = await self._call(self._ensure_service)
        return await self._call(service.start_retrodeck_install)

    async def open_retrodeck(self) -> dict:
        service = await self._call(self._ensure_service)
        return await self._call(service.open_retrodeck)
