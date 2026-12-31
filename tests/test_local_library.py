import json
import os
import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path
from unittest import mock

from recompdeck import emulation, local_library, retrodeck
from recompdeck.service import RecompService, SettingsStore


def make_info(*, snes_emulator=True):
    systems = {
        "snes": retrodeck.RetroDeckSystem(
            name="snes",
            recomp_system="snes",
            folder=None,
            extensions=("sfc", "smc"),
            fullname="Super Nintendo",
            commands=("%EMULATOR_RETROARCH% %ROM%",),
            emulator_available=snes_emulator,
            relative_folder="snes",
        ),
        "psx": retrodeck.RetroDeckSystem(
            name="psx",
            recomp_system="ps1",
            folder=None,
            extensions=("cue", "chd"),
            fullname="PlayStation",
            commands=("%EMULATOR_RETROARCH% %ROM%",),
            emulator_available=True,
            relative_folder="psx",
        ),
    }
    return retrodeck.RetroDeckInfo(
        found=True,
        installed=True,
        ready=True,
        flatpak_available=True,
        systems=systems,
    )


class LocalLibraryTests(unittest.TestCase):
    def test_layout_fallback_and_retrodeck_override(self):
        layout = local_library.layout_for(None)
        self.assertEqual(layout.folder_for_canonical("snes"), "snes")
        self.assertEqual(layout.folder_for_canonical("ps1"), "psx")
        self.assertEqual(layout.folder_for_canonical("3ds"), "n3ds")
        self.assertEqual(layout.folder_for_canonical("switch2"), "switch2")
        self.assertEqual(layout.system_for_parts(["snes"]), ("snes", "snes"))
        self.assertEqual(layout.system_for_parts(["Super Nintendo"]), ("snes", "snes"))
        self.assertEqual(layout.system_for_parts(["psx"]), ("ps1", "psx"))
        self.assertEqual(layout.system_for_parts(["n3ds"]), ("3ds", "n3ds"))
        custom = local_library.layout_for(make_info())
        self.assertEqual(custom.system_for_parts(["snes"]), ("snes", "snes"))
        self.assertEqual(custom.system_for_parts(["psx"]), ("ps1", "psx"))
        self.assertEqual(custom.folder_for_canonical("switch2"), "switch2")

    def test_parse_es_systems_exposes_relative_folder(self):
        systems, warnings = retrodeck.parse_es_systems(
            "<systemList><system><name>snes</name><path>%ROMPATH%/snes</path>"
            "<extension>.sfc .smc</extension><command>%EMULATOR_RETROARCH% %ROM%</command>"
            "</system></systemList>",
            rom_root=Path("/roms"),
        )
        self.assertEqual(warnings, [])
        self.assertEqual(systems["snes"].relative_folder, "snes")

    def test_scan_local_dirs_esde_structure_and_fallback(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "ROMs"
            (root / "snes").mkdir(parents=True)
            (root / "psx").mkdir()
            (root / "switch2").mkdir()
            (root / "flat").mkdir()
            (root / "snes" / "Chrono Trigger (USA).sfc").write_bytes(b"snes")
            (root / "psx" / "Xenogears (Disc 1).cue").write_text("FILE x.bin", encoding="utf-8")
            (root / "switch2" / "Game.nsp").write_bytes(b"switch2")
            (root / "flat" / "ActRaiser (USA).sfc").write_bytes(b"flat")
            (root / "snes" / "notes.txt").write_text("not a rom", encoding="utf-8")
            scan = local_library.scan_local_dirs([str(root)], local_library.layout_for(None), {"HOME": td})
            by_name = {Path(item["path"]).name: item for item in scan["roms"]}
            self.assertEqual(set(by_name), {
                "Chrono Trigger (USA).sfc",
                "Xenogears (Disc 1).cue",
                "Game.nsp",
                "ActRaiser (USA).sfc",
            })
            self.assertEqual(by_name["Chrono Trigger (USA).sfc"]["system"], "snes")
            self.assertEqual(by_name["Xenogears (Disc 1).cue"]["system"], "ps1")
            self.assertEqual(by_name["Game.nsp"]["system"], "switch2")
            self.assertEqual(by_name["ActRaiser (USA).sfc"]["system"], "snes")
            self.assertTrue(all(item["source"] == "local" for item in scan["roms"]))
            self.assertEqual(scan["dirs"][0]["games"], 4)
            self.assertEqual(scan["dirs"][0]["systems"].get("snes"), 2)

    def test_scan_skips_network_share_and_reports_missing(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "share"
            root.mkdir()
            (root / "snes").mkdir()
            (root / "snes" / "Game.sfc").write_bytes(b"x")
            with mock.patch("recompdeck.retrodeck.is_network_mount", return_value=True):
                scan = local_library.scan_local_dirs([str(root)], None, {"HOME": td})
            self.assertEqual(scan["roms"], [])
            self.assertTrue(any("network share" in warning for warning in scan["warnings"]))
            missing = local_library.scan_local_dirs([str(Path(td) / "missing")], None, {"HOME": td})
            self.assertEqual(missing["roms"], [])
            self.assertTrue(any("does not exist" in warning for warning in missing["warnings"]))

    def test_resolve_system_folder_reuses_existing_alias_folder(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "switch-2").mkdir()
            (root / "Super Nintendo").mkdir()
            layout = local_library.layout_for(None)
            self.assertEqual(
                local_library.resolve_system_folder(root, "switch2", layout),
                root / "switch-2",
            )
            self.assertEqual(
                local_library.resolve_system_folder(root, "snes", layout),
                root / "Super Nintendo",
            )
            # Missing system folders fall back to the ES-DE name.
            self.assertEqual(
                local_library.resolve_system_folder(root, "ps1", layout),
                root / "psx",
            )

    def test_check_rom_dir_creates_and_scans(self):
        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / "New ROMs"
            created = local_library.check_rom_dir(str(target), env={"HOME": td}, create=True)
            self.assertTrue(created["exists"])
            self.assertTrue(created["created"])
            self.assertTrue(created["is_dir"])
            self.assertEqual(created["games"], 0)
            (target / "snes").mkdir()
            (target / "snes" / "Game.sfc").write_bytes(b"rom")
            checked = local_library.check_rom_dir(str(target), env={"HOME": td})
            self.assertFalse(checked["created"])
            self.assertEqual(checked["games"], 1)
            self.assertEqual(checked["systems"], {"snes": 1})
            self.assertEqual(checked["warnings"], [])

    def test_build_install_games_local_only_and_mixed(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            local_path = str(root / "snes" / "Super Metroid (USA).sfc")
            local_rom = {
                "path": local_path,
                "name": "Super Metroid (USA).sfc",
                "title": "Super Metroid (USA)",
                "system": "snes",
                "region": "US",
                "size": 100,
                "source": "local",
            }
            candidates = [
                {
                    "id": "super-metroid",
                    "name": "Super Metroid Rebirth",
                    "supported": True,
                    "easy_install": True,
                    "matches": [{"path": local_path}],
                    "inputs": [{"id": "game", "matches": [{"path": local_path}], "selected_path": local_path}],
                }
            ]
            info = make_info()
            groups = emulation.build_install_games([], [local_rom], info, candidates, {})
            self.assertEqual(len(groups), 1)
            group = groups[0]
            self.assertEqual(group["name"], "Super Metroid")
            self.assertEqual(group["system"], "snes")
            self.assertEqual(group["sources"], ["local"])
            self.assertTrue(group["has_local"])
            self.assertFalse(group["has_romm"])
            self.assertEqual(group["platform_name"], "Super Nintendo")
            self.assertEqual([r["id"] for r in group["recomps_all"]], ["super-metroid"])
            self.assertTrue(group["emulator_available"])
            self.assertEqual(group["selected_path"], local_path)

            # Same game in RomM is grouped with the local match; local wins the
            # default path and both sources stay represented.
            romm_rom = {
                "path": "romm://10/Super Metroid (USA).sfc",
                "name": "Super Metroid (USA).sfc",
                "title": "Super Metroid (USA)",
                "system": "snes",
                "region": "US",
                "size": 100,
                "source": "romm",
                "romm_id": 10,
                "platform_name": "Super Nintendo",
                "platform_slug": "snes",
                "platform_fs_slug": "snes",
            }
            mixed = emulation.build_install_games([romm_rom], [local_rom, romm_rom], info, candidates, {})
            self.assertEqual(len(mixed), 1)
            self.assertEqual(mixed[0]["sources"], ["local", "romm"])
            self.assertEqual(mixed[0]["selected_path"], local_path)
            self.assertEqual(mixed[0]["romm_id"], 10)
            self.assertEqual(mixed[0]["platform_name"], "Super Nintendo")
            self.assertEqual(
                [Path(match["path"]).name for match in mixed[0]["matches"]],
                ["Super Metroid (USA).sfc", "Super Metroid (USA).sfc"],
            )

    def test_build_install_games_local_emulator_unavailable_and_unsupported(self):
        info = make_info(snes_emulator=False)
        local = {
            "path": "/roms/snes/Game.sfc",
            "name": "Game.sfc",
            "title": "Game",
            "system": "snes",
            "region": "US",
            "size": 10,
            "source": "local",
        }
        groups = emulation.build_install_games([], [local], info, [], {})
        self.assertEqual(groups[0]["emulator_label"], "Emulator not installed")
        self.assertFalse(groups[0]["emulator_available"])


class LocalSettingsTests(unittest.TestCase):
    def test_settings_store_local_dirs_and_wizard_flag(self):
        with tempfile.TemporaryDirectory() as td:
            store = SettingsStore(Path(td))
            self.assertEqual(store.public()["local_rom_dirs"], [])
            self.assertFalse(store.public()["setup_wizard_completed"])
            store.save({"local_rom_dirs": ["/tmp/a", "/tmp/b", "/tmp/a", "  "], "setup_wizard_completed": True})
            self.assertEqual(store.public()["local_rom_dirs"], ["/tmp/a", "/tmp/b"])
            self.assertTrue(store.public()["setup_wizard_completed"])
            loaded = SettingsStore(Path(td))
            self.assertEqual(loaded.public()["local_rom_dirs"], ["/tmp/a", "/tmp/b"])
            self.assertTrue(loaded.public()["setup_wizard_completed"])
            legacy = Path(td) / "legacy"
            legacy.mkdir()
            (legacy / "settings.json").write_text(json.dumps({"romm_url": "http://romm.local"}), encoding="utf-8")
            self.assertFalse(SettingsStore(legacy).public()["setup_wizard_completed"])
            fresh = Path(td) / "fresh"
            fresh.mkdir()
            (fresh / "settings.json").write_text(json.dumps({"setup_wizard_completed": False}), encoding="utf-8")
            self.assertFalse(SettingsStore(fresh).public()["setup_wizard_completed"])
            empty = Path(td) / "empty"
            empty.mkdir()
            store_new = SettingsStore(empty)
            self.assertFalse(store_new.file_existed)
            self.assertFalse(store_new.public()["setup_wizard_completed"])
            self.assertTrue(SettingsStore(legacy).file_existed)

    def test_suggested_local_dir_skips_network_recomp_launcher_dir(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            home = root / "home"
            home.mkdir()
            data = root / "data"
            data.mkdir()
            (data / "library.json").write_text(
                json.dumps(
                    {
                        "format": 4,
                        "installed": {},
                        "settings": {
                            "library_dir": str(root / "lib"),
                            "rom_dirs": ["/mnt/romm/library/roms"],
                            "setup_done": True,
                        },
                        "roms": [],
                    }
                ),
                encoding="utf-8",
            )
            env = {
                "HOME": str(home),
                "PATH": os.environ.get("PATH", ""),
                "XDG_RUNTIME_DIR": str(root / "user-runtime"),
                "RECOMPDECK_DATA_DIR": str(data),
            }
            with mock.patch("recompdeck.retrodeck.is_network_mount", return_value=True):
                service = RecompService(
                    settings_dir=root / "settings",
                    runtime_dir=root / "runtime",
                    api_base="http://127.0.0.1:9",
                    github_api="http://127.0.0.1:9",
                    launcher_running_check=lambda: False,
                    env=env,
                )
                self.addCleanup(service.close)
                snap = service.get_snapshot()
                self.assertEqual(snap["local_roms"]["suggested_dir"], str(home / "ROMs"))

    def test_service_local_library_settings_download_target_and_check_setup(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            home = root / "home"
            home.mkdir()
            roms_root = root / "ROMs"
            (roms_root / "snes").mkdir(parents=True)
            (roms_root / "snes" / "Local Game (USA).sfc").write_bytes(b"rom")
            service = RecompService(
                settings_dir=root / "settings",
                runtime_dir=root / "runtime",
                api_base="http://127.0.0.1:9",
                github_api="http://127.0.0.1:9",
                launcher_running_check=lambda: False,
                env={"HOME": str(home), "PATH": os.environ.get("PATH", "")},
            )
            self.addCleanup(service.close)
            service.refresh()
            self.assertEqual(service._local_roms, [])
            snap = service.save_settings({"local_rom_dirs": [str(roms_root)], "setup_wizard_completed": True})
            self.assertEqual(snap["settings"]["local_rom_dirs"], [str(roms_root)])
            self.assertTrue(snap["settings"]["setup_wizard_completed"])
            self.assertEqual(snap["local_roms"]["count"], 1)
            self.assertEqual(snap["local_roms"]["dirs"], [str(roms_root)])
            listing = service.list_install_games()
            self.assertFalse(listing["romm_signed_in"])
            self.assertFalse(listing["romm_configured"])
            self.assertEqual(listing["local_games"], 1)
            self.assertEqual(listing["total"], 1)
            item = listing["items"][0]
            self.assertEqual(item["sources"], ["local"])
            self.assertTrue(item["has_local"])
            self.assertFalse(item["has_romm"])
            self.assertEqual(service._resolve_romm_download_dir("ps1"), roms_root / "psx")
            self.assertEqual(service._resolve_romm_download_dir("snes"), roms_root / "snes")
            self.assertEqual(service._resolve_romm_download_dir(), roms_root)
            override = root / "override"
            service.save_settings({"romm_download_dir": str(override)})
            self.assertEqual(service._resolve_romm_download_dir("snes"), override)
            checked = service.check_rom_dir(str(root / "brand-new"), create=True)
            self.assertTrue(checked["created"])
            self.assertTrue(checked["exists"])
            check = service.check_setup()
            self.assertIn("local_roms", check)
            self.assertTrue(check["settings"]["setup_wizard_completed"])
            # Removing the folder config is possible and clears the local list.
            snap2 = service.save_settings({"local_rom_dirs": []})
            self.assertEqual(snap2["local_roms"]["count"], 0)
            self.assertEqual(service.list_install_games()["local_games"], 0)

    def test_open_local_rom_folder_uses_primary_extra_folder(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            home = root / "home"
            home.mkdir()
            service = RecompService(
                settings_dir=root / "settings",
                runtime_dir=root / "runtime",
                api_base="http://127.0.0.1:9",
                github_api="http://127.0.0.1:9",
                launcher_running_check=lambda: False,
                env={"HOME": str(home), "PATH": os.environ.get("PATH", "")},
            )
            self.addCleanup(service.close)
            extra = root / "ROMs"
            service.save_settings({"local_rom_dirs": [str(extra)]})
            with mock.patch(
                "recompdeck.launcher.open_folder",
                return_value={"opened": True, "path": str(extra)},
            ) as opened:
                result = service.open_local_rom_folder()
            self.assertEqual(result, {"opened": True, "path": str(extra)})
            opened.assert_called_once()
            self.assertEqual(Path(opened.call_args.args[0]), extra)
            self.assertEqual(opened.call_args.args[1], service.env)

    def test_opened_recomp_launcher_closes_when_setup_completes(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            home = root / "home"
            home.mkdir()
            data = root / "data"
            data.mkdir()
            appimage = home / "Applications" / "RecompLauncher.AppImage"
            appimage.parent.mkdir(parents=True)
            appimage.write_bytes(b"x")
            appimage.chmod(0o755)
            library = data / "library.json"
            library.write_text(
                json.dumps(
                    {
                        "format": 4,
                        "installed": {},
                        "settings": {
                            "library_dir": str(root / "lib"),
                            "rom_dirs": [str(root / "ROMs")],
                            "setup_done": False,
                        },
                        "roms": [],
                    }
                ),
                encoding="utf-8",
            )
            env = {
                "HOME": str(home),
                "PATH": os.environ.get("PATH", ""),
                "XDG_RUNTIME_DIR": str(root / "user-runtime"),
                "RECOMPDECK_DATA_DIR": str(data),
            }
            service = RecompService(
                settings_dir=root / "settings",
                runtime_dir=root / "runtime",
                api_base="http://127.0.0.1:9",
                github_api="http://127.0.0.1:9",
                launcher_running_check=lambda: False,
                env=env,
            )
            self.addCleanup(service.close)
            with mock.patch(
                "recompdeck.launcher.open_launcher",
                return_value={
                    "launched": True,
                    "path": str(appimage),
                    "kind": "appimage",
                    "pid": 4321,
                },
            ):
                opened = service.open_recomp_launcher()
            self.assertEqual(opened, {"launched": True, "path": str(appimage), "kind": "appimage"})
            payload = json.loads(library.read_text())
            payload["settings"]["setup_done"] = True
            library.write_text(json.dumps(payload), encoding="utf-8")
            with mock.patch("recompdeck.launcher.close_launcher") as closed:
                snap = service.check_setup()
            self.assertTrue(snap["launcher"]["ready"])
            closed.assert_called_once_with(4321, process_group=True)
            self.assertIsNone(service._launched_launcher_pid)
            # Opening it again after setup is complete keeps it open.
            with mock.patch(
                "recompdeck.launcher.open_launcher",
                return_value={
                    "launched": True,
                    "path": str(appimage),
                    "kind": "appimage",
                    "pid": 5555,
                },
            ):
                service.open_recomp_launcher()
            self.assertIsNone(service._launched_launcher_pid)

    def test_opened_recomp_launcher_in_game_mode_uses_steam_and_closes_pid_only(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            home = root / "home"
            home.mkdir()
            data = root / "data"
            data.mkdir()
            appimage = home / "Applications" / "RecompLauncher.AppImage"
            appimage.parent.mkdir(parents=True)
            appimage.write_bytes(b"x")
            appimage.chmod(0o755)
            library = data / "library.json"
            library.write_text(
                json.dumps(
                    {
                        "format": 4,
                        "installed": {},
                        "settings": {
                            "library_dir": str(root / "lib"),
                            "rom_dirs": [],
                            "setup_done": False,
                        },
                        "roms": [],
                    }
                ),
                encoding="utf-8",
            )
            env = {
                "HOME": str(home),
                "PATH": os.environ.get("PATH", ""),
                "XDG_RUNTIME_DIR": str(root / "user-runtime"),
                "RECOMPDECK_DATA_DIR": str(data),
            }
            service = RecompService(
                settings_dir=root / "settings",
                runtime_dir=root / "runtime",
                api_base="http://127.0.0.1:9",
                github_api="http://127.0.0.1:9",
                launcher_running_check=lambda: False,
                env=env,
            )
            self.addCleanup(service.close)
            with mock.patch("recompdeck.launcher.is_gaming_mode", return_value=True),                  mock.patch(
                     "recompdeck.steam.open_launcher_in_steam",
                     return_value={
                         "launched": True,
                         "path": str(appimage),
                         "kind": "appimage",
                         "gaming_mode": True,
                         "onboarding": True,
                         "via": "steam",
                         "steam_app_id": 123,
                         "pid": 6789,
                     },
                 ) as opened,                  mock.patch("recompdeck.launcher.open_launcher") as direct:
                result = service.open_recomp_launcher()
            self.assertEqual(result["via"], "steam")
            self.assertNotIn("pid", result)
            opened.assert_called_once()
            self.assertEqual(opened.call_args.args[0].path, appimage)
            self.assertEqual(opened.call_args.kwargs["onboarding"], True)
            direct.assert_not_called()
            self.assertEqual(service._launched_launcher_pid, 6789)
            self.assertFalse(service._launched_launcher_process_group)
            payload = json.loads(library.read_text())
            payload["settings"]["setup_done"] = True
            library.write_text(json.dumps(payload), encoding="utf-8")
            with mock.patch("recompdeck.steam.close_launcher_in_steam") as closed:
                snap = service.check_setup()
            self.assertTrue(snap["launcher"]["ready"])
            closed.assert_called_once_with(123, fallback_pid=6789)
            self.assertIsNone(service._launched_launcher_pid)
            self.assertIsNone(service._launched_launcher_steam_app_id)
            self.assertTrue(service._launched_launcher_process_group)

    def test_launcher_setup_watcher_closes_launcher_and_emits_event(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            home = root / "home"
            home.mkdir()
            data = root / "data"
            data.mkdir()
            appimage = home / "Applications" / "RecompLauncher.AppImage"
            appimage.parent.mkdir(parents=True)
            appimage.write_bytes(b"x")
            appimage.chmod(0o755)
            library = data / "library.json"
            library.write_text(
                json.dumps(
                    {
                        "format": 4,
                        "installed": {},
                        "settings": {"setup_done": False, "library_dir": str(root / "lib")},
                        "roms": [],
                    }
                ),
                encoding="utf-8",
            )
            env = {
                "HOME": str(home),
                "PATH": os.environ.get("PATH", ""),
                "XDG_RUNTIME_DIR": str(root / "user-runtime"),
                "RECOMPDECK_DATA_DIR": str(data),
            }
            service = RecompService(
                settings_dir=root / "settings",
                runtime_dir=root / "runtime",
                api_base="http://127.0.0.1:9",
                github_api="http://127.0.0.1:9",
                launcher_running_check=lambda: False,
                env=env,
            )
            self.addCleanup(service.close)
            service._arm_launcher_setup_watch(123, 6789, library)
            self.assertEqual(
                service.launcher_setup_status(),
                {"watching": True, "event_id": 0, "completed_at": None},
            )
            service._launcher_setup_watch["next_check"] = 0
            with mock.patch("recompdeck.steam.launcher_running_in_steam", return_value=True), \
                 mock.patch("recompdeck.steam.close_launcher_in_steam") as closed:
                service._watch_launcher_setup()
                closed.assert_not_called()
            self.assertTrue(service.launcher_setup_status()["watching"])
            payload = json.loads(library.read_text())
            payload["settings"]["setup_done"] = True
            library.write_text(json.dumps(payload), encoding="utf-8")
            service._launcher_setup_watch["next_check"] = 0
            with mock.patch("recompdeck.steam.close_launcher_in_steam") as closed:
                service._watch_launcher_setup()
            closed.assert_called_once_with(123, fallback_pid=6789)
            # Wait for Steam to finish closing the launch scope before emitting.
            with mock.patch("recompdeck.steam.launcher_running_in_steam", return_value=True):
                service._launcher_setup_watch["next_check"] = 0
                service._watch_launcher_setup()
            self.assertTrue(service.launcher_setup_status()["watching"])
            self.assertEqual(service.launcher_setup_status()["event_id"], 0)
            with mock.patch("recompdeck.steam.launcher_running_in_steam", return_value=False):
                service._launcher_setup_watch["next_check"] = 0
                service._watch_launcher_setup()
            status = service.launcher_setup_status()
            self.assertFalse(status["watching"])
            self.assertEqual(status["event_id"], 1)
            self.assertIsNotNone(status["completed_at"])
            # A second tick does not emit another event.
            with mock.patch("recompdeck.steam.close_launcher_in_steam") as closed:
                service._watch_launcher_setup()
            closed.assert_not_called()
            self.assertEqual(service.launcher_setup_status()["event_id"], 1)

    def test_launcher_setup_watcher_stops_when_launcher_closes_or_times_out(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            home = root / "home"
            home.mkdir()
            data = root / "data"
            data.mkdir()
            appimage = home / "Applications" / "RecompLauncher.AppImage"
            appimage.parent.mkdir(parents=True)
            appimage.write_bytes(b"x")
            appimage.chmod(0o755)
            library = data / "library.json"
            library.write_text(
                json.dumps(
                    {
                        "format": 4,
                        "installed": {},
                        "settings": {"setup_done": False, "library_dir": str(root / "lib")},
                        "roms": [],
                    }
                ),
                encoding="utf-8",
            )
            env = {
                "HOME": str(home),
                "PATH": os.environ.get("PATH", ""),
                "XDG_RUNTIME_DIR": str(root / "user-runtime"),
                "RECOMPDECK_DATA_DIR": str(data),
            }
            service = RecompService(
                settings_dir=root / "settings",
                runtime_dir=root / "runtime",
                api_base="http://127.0.0.1:9",
                github_api="http://127.0.0.1:9",
                launcher_running_check=lambda: False,
                env=env,
            )
            self.addCleanup(service.close)
            service._arm_launcher_setup_watch(123, 6789, library)
            service._launcher_setup_watch["next_check"] = 0
            service._launcher_setup_watch["next_process_check"] = 0
            with mock.patch("recompdeck.steam.launcher_running_in_steam", return_value=False):
                service._watch_launcher_setup()
            self.assertFalse(service.launcher_setup_status()["watching"])
            self.assertEqual(service.launcher_setup_status()["event_id"], 0)
            self.assertIsNone(service.launcher_setup_status()["completed_at"])

            service._arm_launcher_setup_watch(123, 6789, library, timeout=-1)
            service._launcher_setup_watch["next_check"] = 0
            service._watch_launcher_setup()
            self.assertFalse(service.launcher_setup_status()["watching"])
            self.assertEqual(service.launcher_setup_status()["event_id"], 0)


if __name__ == "__main__":
    unittest.main()
