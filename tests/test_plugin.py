import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path

from main import Plugin
from recompdeck import plugin as plugin_module


class PluginEntrypointTests(unittest.TestCase):
    def test_plugin_main_snapshot_settings_and_unload(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            data = root / "data"
            data.mkdir()
            lib_dir = root / "library"
            (data / "library.json").write_text(
                json.dumps(
                    {
                        "format": 4,
                        "installed": {},
                        "settings": {"library_dir": str(lib_dir), "rom_dirs": []},
                        "roms": [],
                    }
                )
            )
            env = {
                "DECKY_PLUGIN_SETTINGS_DIR": str(root / "settings"),
                "DECKY_PLUGIN_RUNTIME_DIR": str(root / "runtime"),
                "RECOMPDECK_DATA_DIR": str(data),
            }
            old = {k: os.environ.get(k) for k in env}
            os.environ.update(env)
            plugin_module.Plugin._service = None
            try:
                plugin = Plugin()

                async def flow():
                    await plugin._main()
                    snap = await plugin.get_snapshot()
                    assert snap["launcher"]["found"] is True
                    assert snap["launcher"]["data_dir"] == str(data)
                    other = root / "other"
                    other.mkdir()
                    (other / "library.json").write_text(
                        json.dumps({"format": 4, "installed": {}, "settings": {"library_dir": str(lib_dir)}})
                    )
                    snap2 = await plugin.save_settings({"data_dir": str(other)})
                    assert snap2["launcher"]["data_dir"] == str(other)
                    assert await plugin.get_job("missing") is None
                    assert await plugin.cancel_job("missing") is None
                    await plugin._unload()

                asyncio.run(flow())
            finally:
                for k, v in old.items():
                    if v is None:
                        os.environ.pop(k, None)
                    else:
                        os.environ[k] = v
                plugin_module.Plugin._service = None

    def test_plugin_forwards_prepare_options(self):
        calls = []

        class FakeService:
            def start_install(self, app_id, input_path=None, *, input_paths=None, prepare_opts=None, add_to_steam=False, game_id=None):
                calls.append(("install", app_id, input_path, input_paths, prepare_opts, add_to_steam, game_id))
                return {"id": "job1"}

            def start_update(self, recomp_id, target_tag=None, *, prepare_opts=None):
                calls.append(("update", recomp_id, target_tag, prepare_opts))
                return {"id": "job2"}

            def add_installed_to_steam(self, recomp_id):
                calls.append(("steam", recomp_id))
                return {"id": "job3"}

            def restart_steam(self):
                calls.append(("steam-restart",))
                return {"id": "job14"}

            def clear_jobs(self):
                calls.append(("clear-jobs",))
                return {"cleared": 1}

            def delete_installed(self, recomp_id):
                calls.append(("delete", recomp_id))
                return {"id": "job4"}

            def start_launcher_install(self):
                calls.append(("launcher-install",))
                return {"id": "job5"}

            def setup_recomp_launcher(self):
                calls.append(("launcher-setup",))
                return {"created": True}

            def open_recomp_launcher(self):
                calls.append(("launcher-open",))
                return {"launched": True}

            def open_local_rom_folder(self):
                calls.append(("local-rom-folder-open",))
                return {"opened": True, "path": "/tmp/ROMs"}

            def get_recomp_saves(self, recomp_id):
                calls.append(("recomp-saves", recomp_id))
                return {"recomp_id": recomp_id, "remote": []}

            def start_recomp_save_upload(self, recomp_id):
                calls.append(("recomp-save-upload", recomp_id))
                return {"id": "job12"}

            def start_recomp_save_download(self, recomp_id, save_id):
                calls.append(("recomp-save-download", recomp_id, save_id))
                return {"id": "job13"}

            def romm_sign_in_password(self, username, password, romm_url="", allow_insecure_ssl=None):
                calls.append(("romm-password", username, password, romm_url, allow_insecure_ssl))
                return {"signed_in": True}

            def romm_sign_in_token(self, token, romm_url="", allow_insecure_ssl=None):
                calls.append(("romm-token", token, romm_url, allow_insecure_ssl))
                return {"signed_in": True}

            def romm_sign_in_pairing(self, code, romm_url="", allow_insecure_ssl=None):
                calls.append(("romm-pairing", code, romm_url, allow_insecure_ssl))
                return {"signed_in": True}

            def romm_sign_out(self):
                calls.append(("romm-sign-out",))
                return {"signed_in": False}

            def list_emulation(self, query="", offset=0, limit=40):
                calls.append(("emulation-list", query, offset, limit))
                return {"items": [], "total": 0}

            def start_emulation(self, input_path, name="", system=""):
                calls.append(("emulation-start", input_path, name, system))
                return {"id": "job6"}

            def remove_emulation(self, shortcut_id):
                calls.append(("emulation-remove", shortcut_id))
                return {"id": "job7"}

            def get_emulation_saves(self, game_id, input_path="", romm_id=None):
                calls.append(("saves-list", game_id, input_path, romm_id))
                return {"local": [], "remote": []}

            def start_save_upload(self, game_id, input_path="", local_name="", romm_id=None):
                calls.append(("saves-upload", game_id, input_path, local_name, romm_id))
                return {"id": "job8"}

            def start_save_download(self, game_id, input_path="", save_id=None, romm_id=None):
                calls.append(("saves-download", game_id, input_path, save_id, romm_id))
                return {"id": "job9"}

            def list_firmware(self, query="", limit=100):
                calls.append(("firmware-list", query, limit))
                return {"items": [], "total": 0}

            def start_firmware_download(self, firmware_id):
                calls.append(("firmware-download", firmware_id))
                return {"id": "job10"}

            def list_install_games(
                self, query="", offset=0, limit=12, include_non_easy=False, mode="",
                show_easy=None, show_non_easy=None, show_emulation=None,
            ):
                calls.append(
                    (
                        "install-games", query, offset, limit, include_non_easy, mode,
                        show_easy, show_non_easy, show_emulation,
                    )
                )
                return {"items": [], "total": 0}

            def start_retrodeck_install(self):
                calls.append(("retrodeck-install",))
                return {"id": "job11"}

            def open_retrodeck(self):
                calls.append(("retrodeck-open",))
                return {"launched": True}

            def check_setup(self):
                calls.append(("check-setup",))
                return {"ok": True}

            def check_rom_dir(self, path, create=False):
                calls.append(("check-rom-dir", path, create))
                return {"path": path, "exists": True}

        old = plugin_module.Plugin._service
        plugin_module.Plugin._service = FakeService()
        try:
            plugin = Plugin()

            async def flow():
                r1 = await plugin.start_install("app", "/rom", {"game": "/rom"}, {"sdk": True})
                r2 = await plugin.start_update("app", "v2", {"sdk": False})
                r3 = await plugin.start_install("app2", "/rom2", {"game": "/rom2"}, None, True)
                r3b = await plugin.start_install(
                    "pack", "/rom3", {"lostage": "/rom3"}, None, True, "lostage"
                )
                r4 = await plugin.add_installed_to_steam("app")
                r4b = await plugin.restart_steam()
                r4c = await plugin.clear_jobs()
                r5 = await plugin.delete_installed("app2")
                r6 = await plugin.install_recomp_launcher()
                r6b = await plugin.setup_recomp_launcher()
                r7 = await plugin.open_recomp_launcher()
                r8 = await plugin.romm_sign_in_password("alice", "pw", "http://romm.local", True)
                r9 = await plugin.romm_sign_in_token("tok", "http://romm.local", False)
                r10 = await plugin.romm_sign_in_pairing("abc", "http://romm.local", None)
                r11 = await plugin.romm_sign_out()
                r12 = await plugin.list_emulation("mario", 4, 8)
                r13 = await plugin.start_emulation("/rom/game.sfc", "Game", "snes")
                r14 = await plugin.remove_emulation("rd-snes-game-12345678")
                r15 = await plugin.get_emulation_saves("game1", "/rom/game.sfc", 10)
                r16 = await plugin.start_save_upload("game1", "/rom/game.sfc", "Game.srm", 10)
                r17 = await plugin.start_save_download("game1", "/rom/game.sfc", 55, 10)
                r18 = await plugin.list_firmware("bios", 25)
                r19 = await plugin.start_firmware_download(7)
                r20 = await plugin.list_install_games("mario", 2, 10, True)
                r21 = await plugin.install_retrodeck()
                r22 = await plugin.open_retrodeck()
                r23 = await plugin.check_setup()
                r24 = await plugin.check_rom_dir("/tmp/roms", True)
                r25 = await plugin.open_local_rom_folder()
                r26 = await plugin.get_recomp_saves("app")
                r27 = await plugin.start_recomp_save_upload("app")
                r28 = await plugin.start_recomp_save_download("app", 55)
                assert r1 == {"id": "job1"}
                assert r2 == {"id": "job2"}
                assert r3 == {"id": "job1"}
                assert r4 == {"id": "job3"}
                assert r4b == {"id": "job14"}
                assert r4c == {"cleared": 1}
                assert r5 == {"id": "job4"}
                assert r6 == {"id": "job5"}
                assert r6b == {"created": True}
                assert r7 == {"launched": True}
                assert r8 == {"signed_in": True}
                assert r9 == {"signed_in": True}
                assert r10 == {"signed_in": True}
                assert r11 == {"signed_in": False}
                assert r12 == {"items": [], "total": 0}
                assert r13 == {"id": "job6"}
                assert r14 == {"id": "job7"}
                assert r15 == {"local": [], "remote": []}
                assert r16 == {"id": "job8"}
                assert r17 == {"id": "job9"}
                assert r18 == {"items": [], "total": 0}
                assert r19 == {"id": "job10"}
                assert r20 == {"items": [], "total": 0}
                assert r21 == {"id": "job11"}
                assert r22 == {"launched": True}
                assert r23 == {"ok": True}
                assert r24 == {"path": "/tmp/roms", "exists": True}
                assert r25 == {"opened": True, "path": "/tmp/ROMs"}
                assert r26 == {"recomp_id": "app", "remote": []}
                assert r27 == {"id": "job12"}
                assert r28 == {"id": "job13"}

            asyncio.run(flow())
            self.assertEqual(
                calls,
                [
                    ("install", "app", "/rom", {"game": "/rom"}, {"sdk": True}, False, None),
                    ("update", "app", "v2", {"sdk": False}),
                    ("install", "app2", "/rom2", {"game": "/rom2"}, None, True, None),
                    ("install", "pack", "/rom3", {"lostage": "/rom3"}, None, True, "lostage"),
                    ("steam", "app"),
                    ("steam-restart",),
                    ("clear-jobs",),
                    ("delete", "app2"),
                    ("launcher-install",),
                    ("launcher-setup",),
                    ("launcher-open",),
                    ("romm-password", "alice", "pw", "http://romm.local", True),
                    ("romm-token", "tok", "http://romm.local", False),
                    ("romm-pairing", "abc", "http://romm.local", None),
                    ("romm-sign-out",),
                    ("emulation-list", "mario", 4, 8),
                    ("emulation-start", "/rom/game.sfc", "Game", "snes"),
                    ("emulation-remove", "rd-snes-game-12345678"),
                    ("saves-list", "game1", "/rom/game.sfc", 10),
                    ("saves-upload", "game1", "/rom/game.sfc", "Game.srm", 10),
                    ("saves-download", "game1", "/rom/game.sfc", 55, 10),
                    ("firmware-list", "bios", 25),
                    ("firmware-download", 7),
                    ("install-games", "mario", 2, 10, True, "", None, None, None),
                    ("retrodeck-install",),
                    ("retrodeck-open",),
                    ("check-setup",),
                    ("check-rom-dir", "/tmp/roms", True),
                    ("local-rom-folder-open",),
                    ("recomp-saves", "app"),
                    ("recomp-save-upload", "app"),
                    ("recomp-save-download", "app", 55),
                ],
            )
        finally:
            plugin_module.Plugin._service = old


if __name__ == "__main__":
    unittest.main()
