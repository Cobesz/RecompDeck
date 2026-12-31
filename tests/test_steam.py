import json
import os
import signal
import stat
import tempfile
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

from recompdeck import steam
from recompdeck.errors import SteamError


class VdfShortcutTests(unittest.TestCase):
    def test_roundtrip_preserves_other_shortcuts_and_replaces_same_game(self):
        old, app_id = steam.add_shortcut_bytes(
            None,
            recomp_id="othergame",
            name="Other Game",
            exe="/usr/bin/other",
            start_dir="/usr/bin",
            launch="",
            icon="/tmp/icon.png",
            tag="Other",
        )
        parsed = steam.parse_vdf(old)
        self.assertEqual(len(parsed), 1)
        entries = dict(parsed[0][1])
        self.assertEqual(dict(entries["0"])["AppName"], "Other Game")

        new, new_id = steam.add_shortcut_bytes(
            old,
            recomp_id="belthasarproject",
            name="Chrono Trigger (SNES)",
            exe="/home/deck/Applications/recomplauncher.appimage",
            start_dir="/home/deck/Applications",
            launch="--play belthasarproject",
            icon="/tmp/ct.png",
        )
        top = steam.parse_vdf(new)
        shortcuts = dict(top[0][1])
        self.assertEqual(set(shortcuts), {"0", "1"})
        entry = dict(shortcuts["1"])
        self.assertEqual(entry["AppName"], "Chrono Trigger (SNES)")
        self.assertEqual(entry["Exe"], '"/home/deck/Applications/recomplauncher.appimage"')
        self.assertEqual(entry["StartDir"], '"/home/deck/Applications"')
        self.assertEqual(entry["LaunchOptions"], "--play belthasarproject")
        self.assertEqual(entry["icon"], "/tmp/ct.png")
        self.assertEqual(entry["tags"], [("0", "RecompDeck")])
        signed = entry["appid"]
        self.assertEqual(signed & 0xFFFFFFFF, new_id)
        self.assertEqual(
            new_id,
            (steam.steam_app_id('"/home/deck/Applications/recomplauncher.appimage"', "Chrono Trigger (SNES)")),
        )

        updated, updated_id = steam.add_shortcut_bytes(
            new,
            recomp_id="belthasarproject",
            name="Chrono Trigger",
            exe="/home/deck/Applications/recomplauncher.appimage",
            start_dir="/home/deck/Applications",
            launch="--play belthasarproject",
        )
        top = steam.parse_vdf(updated)
        shortcuts = dict(top[0][1])
        self.assertEqual(len(shortcuts), 2)
        entry = dict(shortcuts["1"])
        self.assertEqual(entry["AppName"], "Chrono Trigger")
        self.assertEqual(updated_id, steam.steam_app_id('"/home/deck/Applications/recomplauncher.appimage"', "Chrono Trigger"))
        self.assertEqual(dict(top[0][1])["0"], dict(parsed[0][1])["0"])
        self.assertNotEqual(updated, new)

    def test_invalid_vdf_is_rejected_instead_of_overwritten(self):
        with self.assertRaises(SteamError):
            steam.parse_vdf(b"\x00shortcuts\x00\x00broken\x00")
        with self.assertRaises(SteamError):
            steam.add_shortcut_bytes(
                b"not a vdf file",
                recomp_id="x",
                name="X",
                exe="/bin/x",
                start_dir="/",
                launch="--play x",
            )

    def test_played_id_parses_launch_options(self):
        self.assertEqual(steam.played_id("--play belthasarproject"), "belthasarproject")
        self.assertEqual(steam.played_id('"run" "game" --play "belthasarproject"'), "belthasarproject")
        self.assertIsNone(steam.played_id("--bigpicture"))


class SteamShortcutFileTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.root = Path(self.td.name)
        self.home = self.root / "home"
        self.steam = self.home / ".local" / "share" / "Steam"
        for account in ("111", "222"):
            cfg = self.steam / "userdata" / account / "config"
            cfg.mkdir(parents=True)
            if account == "111":
                old, _ = steam.add_shortcut_bytes(
                    None,
                    recomp_id="existing",
                    name="Existing Game",
                    exe="/usr/bin/existing",
                    start_dir="/usr/bin",
                    launch="",
                    tag="Other",
                )
                (cfg / "shortcuts.vdf").write_bytes(old)

    def tearDown(self):
        self.td.cleanup()

    def test_write_shortcuts_updates_all_accounts_with_backup(self):
        accounts, app_id = steam.write_shortcuts(
            self.steam,
            recomp_id="belthasarproject",
            name="Chrono Trigger",
            exe="/home/deck/Applications/recomplauncher.appimage",
            start_dir="/home/deck/Applications",
            launch="--play belthasarproject",
        )
        self.assertEqual(accounts, 2)
        # Account 111 keeps its old entry and gets a backup; 222 is new.
        cfg111 = self.steam / "userdata" / "111" / "config"
        cfg222 = self.steam / "userdata" / "222" / "config"
        self.assertTrue((cfg111 / "shortcuts.vdf.recompdeck-backup").is_file())
        self.assertFalse((cfg222 / "shortcuts.vdf.recompdeck-backup").exists())
        entries111 = dict(steam.parse_vdf((cfg111 / "shortcuts.vdf").read_bytes())[0][1])
        entries222 = dict(steam.parse_vdf((cfg222 / "shortcuts.vdf").read_bytes())[0][1])
        self.assertEqual(len(entries111), 2)
        self.assertEqual(len(entries222), 1)
        self.assertEqual(dict(entries111["0"])["AppName"], "Existing Game")
        self.assertEqual(dict(entries111["1"])["AppName"], "Chrono Trigger")
        self.assertEqual(dict(entries222["0"])["AppName"], "Chrono Trigger")

    def test_unreadable_file_is_skipped_when_another_account_works(self):
        bad = self.steam / "userdata" / "111" / "config" / "shortcuts.vdf"
        bad.write_bytes(b"broken vdf")
        accounts, _ = steam.write_shortcuts(
            self.steam,
            recomp_id="game",
            name="Game",
            exe="/bin/launcher",
            start_dir="/bin",
            launch="--play game",
        )
        self.assertEqual(accounts, 1)
        self.assertEqual(bad.read_bytes(), b"broken vdf")
        self.assertEqual(len(steam.parse_vdf((self.steam / "userdata" / "222" / "config" / "shortcuts.vdf").read_bytes())[0][1]), 1)

    def test_all_unreadable_files_raise_and_leave_files_alone(self):
        for account in ("111", "222"):
            (self.steam / "userdata" / account / "config" / "shortcuts.vdf").write_bytes(b"broken")
        with self.assertRaises(SteamError):
            steam.write_shortcuts(
                self.steam,
                recomp_id="game",
                name="Game",
                exe="/bin/launcher",
                start_dir="/bin",
                launch="--play game",
            )

    def test_shortcut_ids_include_launch_scripts_and_remove_only_target(self):
        data_dir = self.home / ".local" / "share" / "com.recomplauncher.app"
        scripts = data_dir / "steam-launch"
        scripts.mkdir(parents=True)
        script = scripts / "scriptgame.sh"
        script.write_text(
            "#!/bin/sh\nexec '/home/deck/Applications/RecompLauncher.AppImage' --play 'scriptgame' \"$@\"\n"
        )
        cfg = self.steam / "userdata" / "222" / "config"
        data, _ = steam.add_shortcut_bytes(
            None,
            recomp_id="directgame",
            name="Direct Game",
            exe="/usr/bin/launcher",
            start_dir="/usr/bin",
            launch="--play directgame",
        )
        data, _ = steam.add_shortcut_bytes(
            data,
            recomp_id="scriptgame",
            name="Script Game",
            exe=str(script),
            start_dir=str(scripts),
            launch="",
        )
        (cfg / "shortcuts.vdf").write_bytes(data)
        ids = steam.steam_shortcut_ids(self.steam, data_dir=data_dir)
        self.assertIn("directgame", ids)
        self.assertIn("scriptgame", ids)

        new, removed = steam.remove_shortcut_bytes(data, recomp_id="scriptgame", data_dir=data_dir)
        self.assertEqual(removed, 1)
        entries = dict(steam.parse_vdf(new)[0][1])
        names = [dict(v)["AppName"] for _k, v in entries.items()]
        self.assertIn("Direct Game", names)
        self.assertNotIn("Script Game", names)

    def test_missing_accounts_raise(self):
        empty = self.root / "empty-steam"
        (empty / "userdata" / "0").mkdir(parents=True)
        with self.assertRaises(SteamError):
            steam.write_shortcuts(
                empty,
                recomp_id="game",
                name="Game",
                exe="/bin/launcher",
                start_dir="/bin",
                launch="--play game",
            )

    def test_find_launcher_and_add_game_to_steam_without_restart(self):
        apps = self.home / "Applications"
        apps.mkdir(parents=True)
        launcher = apps / "RecompLauncher.AppImage"
        launcher.write_bytes(b"fake appimage")
        launcher.chmod(0o755)
        env = {"HOME": str(self.home), "PATH": "/usr/bin:/bin"}
        found = steam.find_recomp_launcher(env, self.home / ".local/share/com.recomplauncher.app")
        self.assertIsNotNone(found)
        self.assertEqual(found.path, launcher)

        result = steam.add_game_to_steam(
            "belthasarproject",
            {"name": "Belthasar", "game": "Chrono Trigger (SNES)", "path": str(self.root / "game")},
            env=env,
            data_dir=self.home / ".local/share/com.recomplauncher.app",
            steam_root=self.steam,
            restart=False,
        )
        self.assertEqual(result["name"], "Chrono Trigger (SNES) (Belthasar)")
        self.assertEqual(result["accounts"], 2)
        self.assertEqual(result["launch"], "--play belthasarproject")
        self.assertFalse(result["restarted"])
        entries = dict(steam.parse_vdf((self.steam / "userdata" / "222" / "config" / "shortcuts.vdf").read_bytes())[0][1])
        entry = dict(entries["0"])
        self.assertEqual(entry["Exe"], f'"{launcher}"')
        self.assertEqual(entry["LaunchOptions"], "--play belthasarproject")

    def test_shortcut_game_name_and_catalog_fallback(self):
        self.assertEqual(
            steam.shortcut_game_name(
                {"name": "Dusklight"},
                {"game": "The Legend of Zelda: Twilight Princess"},
            ),
            "The Legend of Zelda: Twilight Princess (Dusklight)",
        )
        self.assertEqual(
            steam.shortcut_game_name({"name": "Same", "game": "Same"}),
            "Same",
        )
        self.assertEqual(
            steam.shortcut_game_name(
                {"name": "Dusklight"},
                {"name": "Dusklight", "about": {"name": "The Legend of Zelda: Twilight Princess"}},
            ),
            "The Legend of Zelda: Twilight Princess (Dusklight)",
        )
        self.assertEqual(
            steam.shortcut_game_name(
                {"name": "Super Metroid Rebirth", "game": "Super Metroid"}
            ),
            "Super Metroid Rebirth",
        )
        self.assertEqual(
            steam.shortcut_game_name(
                {"name": "Super Metroid: Rebirth", "game": "Super Metroid"}
            ),
            "Super Metroid: Rebirth",
        )
        self.assertEqual(
            steam.shortcut_game_name(
                {"name": "Final Fantasy Mystic Quest", "game": "Final Fantasy Mystic Quest"}
            ),
            "Final Fantasy Mystic Quest",
        )
        self.assertEqual(
            steam.shortcut_game_name(
                {
                    "name": "Aladdin (SNES): decompilation and native remaster",
                    "game": "Disney's Aladdin",
                }
            ),
            "Aladdin (SNES): decompilation and native remaster",
        )

    def test_multi_game_shortcut_id_name_and_removal(self):
        apps = self.home / "Applications"
        apps.mkdir(parents=True)
        launcher = apps / "RecompLauncher.AppImage"
        launcher.write_bytes(b"fake appimage")
        launcher.chmod(0o755)
        env = {"HOME": str(self.home), "PATH": "/usr/bin:/bin"}
        result = steam.add_game_to_steam(
            "gsrecomp",
            {"name": "GSRecomp", "path": str(self.root / "game")},
            env=env,
            data_dir=self.home / ".local/share/com.recomplauncher.app",
            steam_root=self.steam,
            restart=False,
            shortcut_id="gsrecomp--lostage",
            game_name="Golden Sun: The Lost Age",
        )
        self.assertEqual(result["shortcut_id"], "gsrecomp--lostage")
        self.assertEqual(result["name"], "Golden Sun: The Lost Age (GSRecomp)")
        self.assertEqual(result["launch"], "--play gsrecomp--lostage")
        ids = steam.steam_shortcut_ids(self.steam)
        self.assertIn("gsrecomp--lostage", ids)
        removed = steam.remove_shortcuts(
            self.steam,
            "gsrecomp",
            extra_ids={"gsrecomp--lostage", "gsrecomp--brokenseal"},
        )
        self.assertEqual(removed["removed"], 2)
        self.assertNotIn("gsrecomp--lostage", steam.steam_shortcut_ids(self.steam))

    def test_add_game_to_steam_downloads_and_writes_grid_art(self):
        apps = self.home / "Applications"
        apps.mkdir(parents=True)
        launcher = apps / "RecompLauncher.AppImage"
        launcher.write_bytes(b"fake appimage")
        launcher.chmod(0o755)
        env = {"HOME": str(self.home), "PATH": "/usr/bin:/bin"}
        png = b"\x89PNG\r\n\x1a\n" + b"png-bytes"
        jpg = b"\xff\xd8\xff\xe0" + b"jpg-bytes"

        class FakeHttp:
            def __init__(self):
                self.calls = []

            def download_public_asset(self, url, dest, *, max_bytes=8 * 1024 * 1024):
                self.calls.append(url)
                data = png if url.endswith(".png") else jpg
                Path(dest).write_bytes(data)
                return len(data)

        catalog = {
            "id": "dusklight",
            "name": "Dusklight",
            "game": "The Legend of Zelda: Twilight Princess",
            "cover": "https://recompstore.com/media/dusk-cover.jpg",
            "project_grid": "https://recompstore.com/media/dusk-grid.jpg",
            "hero": "https://recompstore.com/media/dusk-hero.jpg",
            "logo": "https://recompstore.com/media/dusk-logo.png",
            "icon": "https://recompstore.com/media/dusk-icon.png",
        }
        fake_http = FakeHttp()
        cache_dir = self.root / "art-cache"
        result = steam.add_game_to_steam(
            "dusklight",
            {"name": "Dusklight"},
            env=env,
            steam_root=self.steam,
            restart=False,
            catalog_entry=catalog,
            http=fake_http,
            asset_cache_dir=cache_dir,
        )
        self.assertEqual(result["name"], "The Legend of Zelda: Twilight Princess (Dusklight)")
        self.assertEqual(result["art"], ["cover", "grid", "hero", "icon", "logo"])
        self.assertNotIn("art_errors", result)
        app_id = result["app_id"]
        for account in ("111", "222"):
            grid = self.steam / "userdata" / account / "config" / "grid"
            self.assertTrue((grid / f"{app_id}p.jpg").is_file())
            self.assertTrue((grid / f"{app_id}.jpg").is_file())
            self.assertTrue((grid / f"{app_id}_hero.jpg").is_file())
            self.assertTrue((grid / f"{app_id}_logo.png").is_file())
            self.assertTrue((grid / f"{app_id}_icon.png").is_file())
        shortcuts = dict(
            steam.parse_vdf((self.steam / "userdata" / "222" / "config" / "shortcuts.vdf").read_bytes())[0][1]
        )
        entry = dict(shortcuts["0"])
        self.assertEqual(entry["AppName"], result["name"])
        self.assertTrue(Path(entry["icon"]).is_file())
        self.assertTrue(str(entry["icon"]).startswith(str(cache_dir)))
        # Calling again with the same catalog reuses the cached art.
        calls_before = len(fake_http.calls)
        steam.add_game_to_steam(
            "dusklight",
            {"name": "Dusklight"},
            env=env,
            steam_root=self.steam,
            restart=False,
            catalog_entry=catalog,
            http=fake_http,
            asset_cache_dir=cache_dir,
        )
        self.assertEqual(len(fake_http.calls), calls_before)

    def test_add_game_to_steam_replaces_old_name_and_survives_art_failure(self):
        apps = self.home / "Applications"
        apps.mkdir(parents=True)
        launcher = apps / "RecompLauncher.AppImage"
        launcher.write_bytes(b"fake appimage")
        launcher.chmod(0o755)
        env = {"HOME": str(self.home), "PATH": "/usr/bin:/bin"}
        steam.add_game_to_steam(
            "dusklight",
            {"name": "Dusklight"},
            env=env,
            steam_root=self.steam,
            restart=False,
        )
        class FailingHttp:
            def download_public_asset(self, *args, **kwargs):
                raise RuntimeError("offline")

        catalog = {
            "id": "dusklight",
            "name": "Dusklight",
            "game": "The Legend of Zelda: Twilight Princess",
            "cover": "https://recompstore.com/media/dusk-cover.jpg",
        }
        result = steam.add_game_to_steam(
            "dusklight",
            {"name": "Dusklight"},
            env=env,
            steam_root=self.steam,
            restart=False,
            catalog_entry=catalog,
            http=FailingHttp(),
            asset_cache_dir=self.root / "art-cache",
        )
        self.assertEqual(result["name"], "The Legend of Zelda: Twilight Princess (Dusklight)")
        self.assertTrue(result.get("art_errors"))
        entries = dict(
            steam.parse_vdf((self.steam / "userdata" / "111" / "config" / "shortcuts.vdf").read_bytes())[0][1]
        )
        names = [dict(value).get("AppName") for value in entries.values()]
        self.assertEqual(names.count(result["name"]), 1)
        self.assertNotIn("Dusklight", names)

    def test_path_override_is_used(self):
        exe = self.root / "custom-launcher"
        exe.write_bytes(b"#!/bin/sh\n")
        exe.chmod(0o755)
        env = {"HOME": str(self.home), "PATH": "/usr/bin:/bin", "RECOMPDECK_RECOMPLAUNCHER_PATH": str(exe)}
        found = steam.find_recomp_launcher(env)
        self.assertEqual(found.path, exe)
        self.assertEqual(found.kind, "binary")

    def test_missing_launcher_fails_clearly(self):
        env = {"HOME": str(self.root / "nohome"), "PATH": "/usr/bin:/bin"}
        with self.assertRaises(SteamError):
            steam.add_game_to_steam("x", {"name": "X"}, env=env, steam_root=self.steam, restart=False)


class LauncherSteamShortcutTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.root = Path(self.td.name)
        self.home = self.root / "home"
        self.steam = self.home / ".local" / "share" / "Steam"
        self.cfg = self.steam / "userdata" / "123" / "config"
        self.cfg.mkdir(parents=True)
        self.appimage = self.home / "Applications" / "RecompLauncher.AppImage"
        self.appimage.parent.mkdir(parents=True)
        self.appimage.write_bytes(b"x")
        self.appimage.chmod(0o755)
        self.env = {
            "HOME": str(self.home),
            "PATH": "/usr/bin:/bin",
            "RECOMPDECK_STEAM_DIR": str(self.steam),
        }
        self.command = type(
            "Command",
            (),
            {"path": self.appimage, "prefix_args": [], "kind": "appimage"},
        )()
        self.addCleanup(self.td.cleanup)

    def _write_shortcut(self, name="RecompLauncher", launch="--bigpicture"):
        data, app_id = steam.add_shortcut_bytes(
            None,
            recomp_id="launcher",
            name=name,
            exe=str(self.appimage),
            start_dir=str(self.appimage.parent),
            launch=launch,
        )
        (self.cfg / "shortcuts.vdf").write_bytes(data)
        return app_id

    def test_game_id_format_matches_steam_overview(self):
        self.assertEqual(steam._steam_game_id(2582136580), "11090192164938842112")

    def test_existing_launcher_shortcut_is_reused_and_launched_via_steam(self):
        app_id = self._write_shortcut()
        spawned = []
        with mock.patch("recompdeck.steam._steam_env", return_value=self.env), \
             mock.patch("recompdeck.steam._steam_command", return_value=("steam", "/usr/bin/steam", "/usr/bin/steam")), \
             mock.patch("recompdeck.steam._spawn_detached", side_effect=lambda cmd, env: spawned.append(cmd)), \
             mock.patch("recompdeck.steam._steam_launcher_pids", return_value=[4321]):
            result = steam.open_launcher_in_steam(
                self.command, self.env, self.root / "settings", onboarding=True
            )
        self.assertEqual(result["via"], "steam")
        self.assertEqual(result["steam_app_id"], app_id)
        self.assertEqual(result["pid"], 4321)
        self.assertTrue(result["onboarding"])
        self.assertEqual(
            spawned,
            [["/usr/bin/steam", f"steam://rungameid/{steam._steam_game_id(app_id)}"]],
        )

    def test_missing_launcher_shortcut_is_added_while_steam_is_open(self):
        marker = self.root / "addnonsteamgamefile"
        spawned = []
        added_app_id = 0

        def fake_spawn(cmd, env):
            nonlocal added_app_id
            spawned.append(cmd)
            if len(cmd) > 1 and cmd[1].startswith("steam://addnonsteamgame/"):
                url = cmd[1][len("steam://addnonsteamgame/") :]
                desktop = Path(urllib.parse.unquote(url))
                self.assertTrue(desktop.is_file())
                text = desktop.read_text(encoding="utf-8")
                self.assertIn("Name=RecompLauncher", text)
                script = desktop.parent / "RecompLauncher.sh"
                self.assertIn(f'Exec="{script}"', text)
                script_text = script.read_text(encoding="utf-8")
                self.assertTrue(script.stat().st_mode & 0o111)
                self.assertIn(str(self.appimage), script_text)
                self.assertIn("--bigpicture", script_text)
                added_app_id = self._write_shortcut()

        with mock.patch("recompdeck.steam._steam_env", return_value=self.env), \
             mock.patch("recompdeck.steam._steam_command", return_value=("steam", "/usr/bin/steam", "/usr/bin/steam")), \
             mock.patch("recompdeck.steam.STEAM_ADD_MARKER", marker), \
             mock.patch("recompdeck.steam._spawn_detached", side_effect=fake_spawn), \
             mock.patch("recompdeck.steam._steam_launcher_pids", return_value=[5555]):
            result = steam.open_launcher_in_steam(
                self.command, self.env, self.root / "settings", onboarding=False
            )
        self.assertTrue(marker.is_file())
        self.assertEqual(result["steam_app_id"], added_app_id)
        self.assertEqual(result["pid"], 5555)
        self.assertFalse(result["onboarding"])
        self.assertTrue(spawned[0][1].startswith("steam://addnonsteamgame/"))
        self.assertEqual(
            spawned[1],
            ["/usr/bin/steam", f"steam://rungameid/{steam._steam_game_id(added_app_id)}"],
        )

    def test_play_shortcuts_are_not_mistaken_for_the_launcher_shortcut(self):
        self._write_shortcut(name="Golden Sun (GSRecomp)", launch="--play gsrecomp")
        self.assertIsNone(steam._launcher_shortcut(self.steam))
        app_id = self._write_shortcut()
        found = steam._launcher_shortcut(self.steam)
        self.assertIsNotNone(found)
        self.assertEqual(found[0], app_id)

    def test_missing_steam_folder_fails_clearly(self):
        env = {"HOME": str(self.root / "nohome"), "PATH": "/usr/bin:/bin"}
        with self.assertRaisesRegex(SteamError, "Steam's userdata"):
            steam.ensure_launcher_shortcut(self.command, env, self.root / "settings")

    def test_launcher_running_in_steam_checks_shortcut_scope(self):
        with mock.patch(
            "recompdeck.steam._steam_launcher_processes",
            return_value=[(100, "recomplauncher")],
        ):
            self.assertTrue(steam.launcher_running_in_steam(123))
        with mock.patch("recompdeck.steam._steam_launcher_processes", return_value=[]):
            self.assertFalse(steam.launcher_running_in_steam(123))
        self.assertFalse(steam.launcher_running_in_steam(0))

    def test_close_launcher_in_steam_signals_real_binary_not_wrapper(self):
        processes = [
            (100, "recomplauncher"),
            (101, "RecompLauncher."),
            (102, "reaper"),
        ]
        with mock.patch(
            "recompdeck.steam._steam_launcher_processes", return_value=processes
        ), mock.patch("recompdeck.steam.os.kill") as kill:
            self.assertTrue(steam.close_launcher_in_steam(123, fallback_pid=101))
        kill.assert_called_once_with(100, signal.SIGTERM)

    def test_close_launcher_in_steam_falls_back_to_wrapper_when_binary_is_gone(self):
        processes = [(101, "RecompLauncher."), (102, "reaper")]
        with mock.patch(
            "recompdeck.steam._steam_launcher_processes", return_value=processes
        ), mock.patch("recompdeck.steam.os.kill") as kill:
            self.assertTrue(steam.close_launcher_in_steam(123, fallback_pid=101))
        kill.assert_called_once_with(101, signal.SIGTERM)

    def test_close_launcher_in_steam_uses_fallback_pid_when_no_scope_processes(self):
        with mock.patch("recompdeck.steam._steam_launcher_processes", return_value=[]), \
             mock.patch("recompdeck.steam.os.kill") as kill:
            self.assertTrue(steam.close_launcher_in_steam(123, fallback_pid=4321))
        kill.assert_called_once_with(4321, signal.SIGTERM)

    def test_close_launcher_in_steam_tolerates_already_exited_process(self):
        processes = [(100, "recomplauncher")]
        with mock.patch(
            "recompdeck.steam._steam_launcher_processes", return_value=processes
        ), mock.patch(
            "recompdeck.steam.os.kill", side_effect=ProcessLookupError
        ):
            self.assertTrue(steam.close_launcher_in_steam(123))


class SteamRestartTests(unittest.TestCase):
    def test_zombie_steam_process_is_ignored(self):
        with mock.patch("recompdeck.steam._process_state", return_value="Z"):
            self.assertFalse(steam._proc_process_is_steam("12345"))

    def test_restart_closes_waits_and_starts_steam(self):
        spawned = []
        pids = iter([{100}, set(), {200}])

        env = {"HOME": "/home/deck", "PATH": "/usr/bin:/bin"}
        with mock.patch("recompdeck.steam._steam_env", return_value=env), \
             mock.patch("recompdeck.steam._steam_command", return_value=("steam", "/usr/bin/steam", "/usr/bin/steam")), \
             mock.patch("recompdeck.steam._steam_pids", side_effect=lambda: next(pids, {200})), \
             mock.patch("recompdeck.steam._alive_pids", return_value=[]), \
             mock.patch("recompdeck.steam._scoped_start_command", return_value=None), \
             mock.patch("recompdeck.steam._spawn_detached", side_effect=lambda cmd, e: spawned.append(cmd)), \
             mock.patch("recompdeck.steam.time.sleep"):
            result = steam.restart_steam(env=env, steam_root=Path("/home/deck/.local/share/Steam"), timeout=2, settle=0)
        self.assertTrue(result["was_running"])
        self.assertTrue(result["started_by_plugin"])
        self.assertFalse(result["already_restarted"])
        self.assertEqual(spawned, [["/usr/bin/steam", "-shutdown"], ["/usr/bin/steam"]])

    def test_restart_detects_steam_already_restarted_by_session(self):
        spawned = []
        pids = iter([{100}, {200}])
        env = {"HOME": "/home/deck", "PATH": "/usr/bin:/bin"}
        with mock.patch("recompdeck.steam._steam_env", return_value=env), \
             mock.patch("recompdeck.steam._steam_command", return_value=("steam", "/usr/bin/steam", "/usr/bin/steam")), \
             mock.patch("recompdeck.steam._steam_pids", side_effect=lambda: next(pids, {200})), \
             mock.patch("recompdeck.steam._alive_pids", return_value=[]), \
             mock.patch("recompdeck.steam._spawn_detached", side_effect=lambda cmd, e: spawned.append(cmd)), \
             mock.patch("recompdeck.steam.time.sleep"):
            result = steam.restart_steam(env=env, steam_root=Path("/home/deck/.local/share/Steam"), timeout=2, settle=0)
        self.assertTrue(result["was_running"])
        self.assertTrue(result["already_restarted"])
        self.assertTrue(result["already_running"])
        self.assertFalse(result["started_by_plugin"])
        self.assertEqual(spawned, [["/usr/bin/steam", "-shutdown"]])

    def test_restart_without_running_steam_starts_it(self):
        spawned = []
        pids = iter([set(), set(), {200}])
        env = {"HOME": "/home/deck", "PATH": "/usr/bin:/bin"}
        with mock.patch("recompdeck.steam._steam_env", return_value=env), \
             mock.patch("recompdeck.steam._steam_command", return_value=("steam", "/usr/bin/steam", "/usr/bin/steam")), \
             mock.patch("recompdeck.steam._steam_pids", side_effect=lambda: next(pids, {200})), \
             mock.patch("recompdeck.steam._scoped_start_command", return_value=None), \
             mock.patch("recompdeck.steam._spawn_detached", side_effect=lambda cmd, e: spawned.append(cmd)):
            result = steam.restart_steam(env=env, steam_root=Path("/home/deck/.local/share/Steam"), timeout=2, settle=0)
        self.assertFalse(result["was_running"])
        self.assertTrue(result["started_by_plugin"])
        self.assertEqual(spawned, [["/usr/bin/steam"]])

    def test_restart_reports_shutdown_pending_without_starting_another_steam(self):
        spawned = []
        env = {"HOME": "/home/deck", "PATH": "/usr/bin:/bin"}
        with mock.patch("recompdeck.steam._steam_env", return_value=env), \
             mock.patch("recompdeck.steam._steam_command", return_value=("steam", "/usr/bin/steam", "/usr/bin/steam")), \
             mock.patch("recompdeck.steam._steam_pids", return_value={100}), \
             mock.patch("recompdeck.steam._alive_pids", return_value=[100]), \
             mock.patch("recompdeck.steam._spawn_detached", side_effect=lambda cmd, e: spawned.append(cmd)), \
             mock.patch("recompdeck.steam.time.sleep"):
            with self.assertRaises(SteamError) as ctx:
                steam.restart_steam(env=env, steam_root=Path("/tmp/steam"), timeout=0, settle=0)
        self.assertIn("still shutting down", str(ctx.exception))
        self.assertIn("shortcut is already saved", str(ctx.exception))
        self.assertEqual(spawned, [["/usr/bin/steam", "-shutdown"]])


if __name__ == "__main__":
    unittest.main()
