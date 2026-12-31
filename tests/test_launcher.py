import hashlib
import json
import os
import pwd
import signal
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from recompdeck import launcher
from recompdeck.errors import RecompDeckError
from recompdeck.errors import LauncherNotFound, NetworkError


class LauncherMetadataTests(unittest.TestCase):
    def test_release_info_reads_linux_appimage_and_checksum(self):
        payload = b"appimage-bytes"
        digest = hashlib.sha256(payload).hexdigest()

        class FakeHttp:
            def request_json(self, url):
                self.url = url
                return {
                    "version": "0.95.0-beta.3",
                    "linux": {
                        "version": "0.95.0-beta.3",
                        "url": "https://github.com/elripalda/RecompLauncher/releases/download/v/RecompLauncher.AppImage",
                        "sha256": digest,
                        "size": len(payload),
                    },
                }

        http = FakeHttp()
        info = launcher.launcher_release_info(http, "https://recomplauncher.com/")
        self.assertEqual(http.url, "https://recomplauncher.com/launcher/version.json")
        self.assertEqual(info["version"], "0.95.0-beta.3")
        self.assertEqual(info["sha256"], digest)
        self.assertEqual(info["size"], len(payload))

    def test_release_info_rejects_incomplete_feed(self):
        class FakeHttp:
            def __init__(self, data):
                self.data = data

            def request_json(self, url):
                return self.data

        bad = [
            {},
            {"version": "1", "linux": {}},
            {"linux": {"url": "https://example.invalid/a.AppImage", "sha256": "0" * 64}},
            {"version": "1", "linux": {"url": "http://example.invalid/a.AppImage", "sha256": "0" * 64}},
            {"version": "1", "linux": {"url": "https://example.invalid/a.AppImage", "sha256": "short"}},
            {"linux": {"url": "https://example.invalid/a.AppImage", "sha256": "0" * 64}},
        ]
        for data in bad:
            with self.subTest(data=data), self.assertRaises(NetworkError):
                launcher.launcher_release_info(FakeHttp(data), "https://recomplauncher.com")


class LauncherFilesTests(unittest.TestCase):
    def test_find_launcher_from_home_applications(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            apps = home / "Applications"
            apps.mkdir()
            appimage = apps / "RecompLauncher.AppImage"
            appimage.write_bytes(b"x")
            appimage.chmod(0o755)
            found = launcher.find_recomp_launcher(
                {"HOME": str(home), "PATH": "/usr/bin:/bin"}
            )
            self.assertIsNotNone(found)
            self.assertEqual(found.path, appimage)
            self.assertEqual(found.kind, "appimage")

    def test_install_downloads_verifies_and_marks_executable(self):
        payload = b"official-appimage"
        digest = hashlib.sha256(payload).hexdigest()
        calls = []

        class FakeHttp:
            def download(self, url, dest, **kwargs):
                calls.append((url, Path(dest), kwargs))
                Path(dest).parent.mkdir(parents=True, exist_ok=True)
                Path(dest).write_bytes(payload)
                return digest, len(payload)

        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            info = {
                "url": "https://github.com/elripalda/RecompLauncher/releases/download/v/RecompLauncher.AppImage",
                "sha256": digest,
                "size": len(payload),
                "version": "0.95.0-beta.3",
            }
            result = launcher.install_launcher(FakeHttp(), {"HOME": str(home)}, info)
            target = home / "Applications" / "RecompLauncher.AppImage"
            self.assertEqual(Path(result["path"]), target)
            self.assertEqual(result["sha256"], digest)
            self.assertEqual(target.read_bytes(), payload)
            self.assertTrue(target.stat().st_mode & 0o111)
            self.assertEqual(calls[0][0], info["url"])
            self.assertEqual(calls[0][2]["repo"], launcher.LAUNCHER_REPO)
            self.assertEqual(calls[0][2]["expected_sha256"], digest)
            self.assertEqual(calls[0][2]["expected_size"], len(payload))

    def test_find_launcher_in_gear_lever_default_appimages_folder(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            app_dir = home / "AppImages"
            app_dir.mkdir()
            appimage = app_dir / "recomplauncher.appimage"
            appimage.write_bytes(b"x")
            appimage.chmod(0o755)
            found = launcher.find_recomp_launcher({"HOME": str(home), "PATH": "/usr/bin:/bin"})
            self.assertIsNotNone(found)
            self.assertEqual(found.path, appimage)
            self.assertEqual(found.kind, "appimage")

    def test_find_launcher_from_gearlever_desktop_entry_custom_folder(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            custom = home / "My Apps"
            custom.mkdir()
            appimage = custom / "recomplauncher.appimage"
            appimage.write_bytes(b"x")
            appimage.chmod(0o755)
            desktop_dir = home / ".local" / "share" / "applications"
            desktop_dir.mkdir(parents=True)
            (desktop_dir / "recomplauncher.desktop").write_text(
                "[Desktop Entry]\n"
                "Type=Application\n"
                "Name=RecompLauncher\n"
                f'Exec="{appimage}" %u\n'
                f"TryExec={appimage}\n",
                encoding="utf-8",
            )
            found = launcher.find_recomp_launcher({"HOME": str(home), "PATH": "/usr/bin:/bin"})
            self.assertIsNotNone(found)
            self.assertEqual(found.path, appimage)

    def test_gearlever_desktop_entry_uses_x_appimage_name_for_renamed_file(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            folder = home / "CustomApps"
            folder.mkdir()
            appimage = folder / "custom_app.appimage"
            appimage.write_bytes(b"x")
            appimage.chmod(0o755)
            xdg_data = home / "xdg-data"
            desktop_dir = xdg_data / "applications"
            desktop_dir.mkdir(parents=True)
            (desktop_dir / "custom_app.desktop").write_text(
                "[Desktop Entry]\n"
                "Type=Application\n"
                "Name=Custom App\n"
                "X-AppImage-Name=RecompLauncher\n"
                f"Exec={appimage} %U\n",
                encoding="utf-8",
            )
            found = launcher.find_recomp_launcher(
                {
                    "HOME": str(home),
                    "PATH": "/usr/bin:/bin",
                    "XDG_DATA_HOME": str(xdg_data),
                }
            )
            self.assertIsNotNone(found)
            self.assertEqual(found.path, appimage)

    def test_stale_or_unrelated_desktop_entries_are_skipped(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            folder = home / "Apps"
            folder.mkdir()
            not_appimage = folder / "other-tool"
            not_appimage.write_text("not an appimage", encoding="utf-8")
            not_appimage.chmod(0o755)
            desktop_dir = home / ".local" / "share" / "applications"
            desktop_dir.mkdir(parents=True)
            (desktop_dir / "stale.desktop").write_text(
                "[Desktop Entry]\n"
                "Name=RecompLauncher\n"
                f"Exec={folder / 'missing.AppImage'}\n",
                encoding="utf-8",
            )
            (desktop_dir / "wrong.desktop").write_text(
                "[Desktop Entry]\n"
                "Name=RecompLauncher\n"
                "X-AppImage-Name=RecompLauncher\n"
                f"Exec={not_appimage}\n",
                encoding="utf-8",
            )
            with mock.patch("recompdeck.launcher._flatpak_command", return_value=None):
                found = launcher.find_recomp_launcher({"HOME": str(home), "PATH": "/usr/bin:/bin"})
            self.assertIsNone(found)

    def test_open_launcher_runs_installed_command(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            command = home / "RecompLauncher.AppImage"
            command.write_bytes(b"x")
            command.chmod(0o755)
            env = {
                "HOME": str(home),
                "PATH": "/usr/bin:/bin",
                "XDG_RUNTIME_DIR": str(home / "runtime"),
                "RECOMPDECK_RECOMPLAUNCHER_PATH": str(command),
            }
            with mock.patch("recompdeck.launcher.subprocess.Popen") as popen:
                result = launcher.open_launcher(env)
            self.assertTrue(result["launched"])
            popen.assert_called_once()
            self.assertEqual(popen.call_args.args[0], [str(command)])
            self.assertTrue(popen.call_args.kwargs["start_new_session"])
            launch_env = popen.call_args.kwargs["env"]
            self.assertTrue(launch_env.get("DISPLAY"))
            self.assertEqual(launch_env.get("HOME"), str(home))

    def test_session_env_adds_wayland_dbus_and_display(self):
        with tempfile.TemporaryDirectory() as td:
            runtime = Path(td)
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            sock.bind(str(runtime / "wayland-9"))
            sock.listen(1)
            self.addCleanup(sock.close)
            (runtime / "bus").write_text("", encoding="utf-8")
            env = launcher.session_env(
                {
                    "HOME": td,
                    "XDG_RUNTIME_DIR": str(runtime),
                    "PATH": "/usr/bin:/bin",
                }
            )
            self.assertEqual(env["WAYLAND_DISPLAY"], "wayland-9")
            self.assertEqual(env["DBUS_SESSION_BUS_ADDRESS"], f"unix:path={runtime / 'bus'}")
            self.assertEqual(env["XDG_SESSION_TYPE"], "wayland")
            self.assertTrue(env["DISPLAY"])
            self.assertEqual(env["USER"], pwd.getpwuid(os.getuid()).pw_name)

    def test_session_env_prefers_gamescope_socket_and_marks_gaming_mode(self):
        with tempfile.TemporaryDirectory() as td:
            runtime = Path(td)
            wayland = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            wayland.bind(str(runtime / "wayland-0"))
            wayland.listen(1)
            self.addCleanup(wayland.close)
            gamescope = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            gamescope.bind(str(runtime / "gamescope-0"))
            gamescope.listen(1)
            self.addCleanup(gamescope.close)
            (runtime / "gamescope-environment").write_text(
                "DISPLAY=:7\n"
                "XAUTHORITY=/run/user/1000/xauth_gamescope\n"
                "WAYLAND_DISPLAY=gamescope-0\n"
                "GAMESCOPE_WAYLAND_DISPLAY=gamescope-0\n"
                "XDG_CURRENT_DESKTOP=gamescope\n"
                "UNRELATED_SECRET=do-not-copy\n",
                encoding="utf-8",
            )
            env = launcher.session_env(
                {
                    "HOME": td,
                    "XDG_RUNTIME_DIR": str(runtime),
                    "XDG_CURRENT_DESKTOP": "KDE",
                    "DISPLAY": ":0",
                    "XAUTHORITY": "/old/xauth",
                    "WAYLAND_DISPLAY": "wayland-0",
                    "PATH": "/usr/bin:/bin",
                }
            )
            self.assertTrue(launcher.is_gaming_mode(env))
            self.assertEqual(env["DISPLAY"], ":7")
            self.assertEqual(env["XAUTHORITY"], "/run/user/1000/xauth_gamescope")
            self.assertEqual(env["WAYLAND_DISPLAY"], "gamescope-0")
            self.assertEqual(env["GAMESCOPE_WAYLAND_DISPLAY"], "gamescope-0")
            self.assertEqual(env["XDG_CURRENT_DESKTOP"], "gamescope")
            self.assertNotIn("UNRELATED_SECRET", env)

    def test_session_env_desktop_ignores_stale_gamescope_environment(self):
        with tempfile.TemporaryDirectory() as td:
            runtime = Path(td)
            wayland = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            wayland.bind(str(runtime / "wayland-0"))
            wayland.listen(1)
            self.addCleanup(wayland.close)
            (runtime / "gamescope-environment").write_text(
                "DISPLAY=:7\nXDG_CURRENT_DESKTOP=gamescope\n",
                encoding="utf-8",
            )
            env = launcher.session_env(
                {
                    "HOME": td,
                    "XDG_RUNTIME_DIR": str(runtime),
                    "XDG_CURRENT_DESKTOP": "KDE",
                    "DISPLAY": ":0",
                    "WAYLAND_DISPLAY": "wayland-0",
                    "PATH": "/usr/bin:/bin",
                }
            )
            self.assertFalse(launcher.is_gaming_mode(env))
            self.assertEqual(env["DISPLAY"], ":0")
            self.assertEqual(env["WAYLAND_DISPLAY"], "wayland-0")
            self.assertEqual(env["XDG_CURRENT_DESKTOP"], "KDE")

    def test_stale_gamescope_socket_does_not_look_like_game_mode(self):
        with tempfile.TemporaryDirectory() as td:
            runtime = Path(td)
            stale = runtime / "gamescope-0"
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            sock.bind(str(stale))
            sock.close()
            self.assertTrue(stale.exists())
            env = launcher.session_env(
                {
                    "HOME": td,
                    "XDG_RUNTIME_DIR": str(runtime),
                    "XDG_CURRENT_DESKTOP": "KDE",
                    "DISPLAY": ":0",
                    "PATH": "/usr/bin:/bin",
                }
            )
            self.assertFalse(launcher.is_gaming_mode(env))
            self.assertEqual(env["XDG_CURRENT_DESKTOP"], "KDE")
            self.assertNotIn("GAMESCOPE_WAYLAND_DISPLAY", env)

    def test_default_launcher_paths_are_per_user(self):
        with tempfile.TemporaryDirectory() as td:
            env = {"HOME": td}
            self.assertEqual(
                launcher.default_data_dir(env),
                Path(td) / ".local" / "share" / "com.recomplauncher.app",
            )
            self.assertEqual(
                launcher.default_data_dir({**env, "XDG_DATA_HOME": str(Path(td) / "xdg")}),
                Path(td) / "xdg" / "com.recomplauncher.app",
            )
            self.assertEqual(
                launcher.default_data_dir({**env, "RECOMPDECK_DATA_DIR": str(Path(td) / "custom")}),
                Path(td) / "custom",
            )
            self.assertEqual(
                launcher.default_data_dir(env, flatpak=True),
                Path(td)
                / ".var"
                / "app"
                / "com.recomplauncher.RecompLauncher"
                / "data"
                / "com.recomplauncher.app",
            )
            self.assertEqual(launcher.default_library_dir(env), Path(td) / "Games" / "Recomp Library")

    def _gaming_env(self, home: Path, command: Path, data_dir: Path, setup_done: bool) -> dict:
        runtime = home / "run"
        runtime.mkdir(parents=True)
        gamescope = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        gamescope.bind(str(runtime / "gamescope-0"))
        gamescope.listen(1)
        self.addCleanup(gamescope.close)
        data_dir.mkdir(parents=True)
        (data_dir / "library.json").write_text(
            json.dumps(
                {
                    "format": 4,
                    "installed": {},
                    "settings": {"library_dir": str(home / "lib"), "setup_done": setup_done},
                    "roms": [],
                }
            ),
            encoding="utf-8",
        )
        return {
            "HOME": str(home),
            "PATH": "/usr/bin:/bin",
            "XDG_RUNTIME_DIR": str(runtime),
            "DISPLAY": ":0",
            "RECOMPDECK_RECOMPLAUNCHER_PATH": str(command),
            "LD_LIBRARY_PATH": "/decky/runtime/lib",
            "PYTHONPATH": "/decky/runtime/python",
        }

    def test_open_launcher_game_mode_onboarding_uses_visible_x11_window(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            command = home / "RecompLauncher.AppImage"
            command.write_bytes(b"x")
            command.chmod(0o755)
            env = self._gaming_env(home, command, home / "data", setup_done=False)
            with mock.patch("recompdeck.launcher.subprocess.Popen") as popen, \
                 mock.patch("recompdeck.launcher.threading.Thread") as thread:
                popen.return_value.poll.return_value = None
                result = launcher.open_launcher(env, home / "data")
            self.assertTrue(result["launched"])
            self.assertTrue(result["gaming_mode"])
            self.assertTrue(result["onboarding"])
            self.assertEqual(popen.call_args.args[0], [str(command)])
            child_env = popen.call_args.kwargs["env"]
            self.assertEqual(child_env["GDK_BACKEND"], "x11")
            self.assertEqual(child_env["XDG_CURRENT_DESKTOP"], "gamescope")
            self.assertEqual(child_env["GAMESCOPE_WAYLAND_DISPLAY"], "gamescope-0")
            self.assertEqual(child_env["WEBKIT_DISABLE_DMABUF_RENDERER"], "1")
            self.assertEqual(child_env["WEBKIT_DISABLE_COMPOSITING_MODE"], "1")
            self.assertNotIn("LD_LIBRARY_PATH", child_env)
            self.assertNotIn("PYTHONPATH", child_env)
            thread.assert_called_once()
            self.assertIs(thread.call_args.kwargs["target"], launcher._activate_launcher_window)
            self.assertTrue(thread.call_args.kwargs["daemon"])
            thread.return_value.start.assert_called_once()

    def test_open_launcher_game_mode_after_setup_requests_big_picture(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            command = home / "RecompLauncher.AppImage"
            command.write_bytes(b"x")
            command.chmod(0o755)
            env = self._gaming_env(home, command, home / "data", setup_done=True)
            with mock.patch("recompdeck.launcher.subprocess.Popen") as popen, \
                 mock.patch("recompdeck.launcher.threading.Thread") as thread:
                popen.return_value.poll.return_value = None
                result = launcher.open_launcher(env, home / "data")
            self.assertTrue(result["gaming_mode"])
            self.assertFalse(result["onboarding"])
            self.assertEqual(popen.call_args.args[0], [str(command), "--bigpicture"])
            child_env = popen.call_args.kwargs["env"]
            self.assertEqual(child_env["GDK_BACKEND"], "x11")
            self.assertNotIn("WEBKIT_DISABLE_DMABUF_RENDERER", child_env)
            thread.return_value.start.assert_called_once()

    def test_activate_launcher_window_prefers_xdotool_and_largest_window(self):
        env = {"DISPLAY": ":0", "PATH": "/usr/bin:/bin"}

        def fake_which(name, path=None):
            return "/usr/bin/xdotool" if name == "xdotool" else None

        def fake_run(argv, **kwargs):
            if argv[1] == "search":
                return mock.Mock(returncode=0, stdout="111 222\n")
            if argv[1] == "getwindowgeometry":
                size = "100 100" if argv[-1] == "111" else "800 600"
                width, height = size.split()
                return mock.Mock(
                    returncode=0,
                    stdout=f"WIDTH={width}\nHEIGHT={height}\n",
                )
            if argv[1] == "windowactivate":
                self.assertEqual(argv[-1], "222")
                return mock.Mock(returncode=0, stdout="")
            self.fail(f"unexpected command: {argv}")

        with mock.patch("recompdeck.launcher.shutil.which", side_effect=fake_which), \
             mock.patch("recompdeck.launcher.subprocess.run", side_effect=fake_run) as run, \
             mock.patch("recompdeck.launcher.time.sleep"):
            launcher._activate_launcher_window(env)
        self.assertEqual(
            run.call_args_list[0].args[0],
            ["/usr/bin/xdotool", "search", "--class", "recomplauncher"],
        )
        self.assertIn(
            ["/usr/bin/xdotool", "windowactivate", "--sync", "222"],
            [call.args[0] for call in run.call_args_list],
        )

    def test_activate_launcher_window_falls_back_to_wmctrl(self):
        env = {"DISPLAY": ":0", "PATH": "/usr/bin:/bin"}

        def fake_which(name, path=None):
            return "/usr/bin/wmctrl" if name == "wmctrl" else None

        results = [mock.Mock(returncode=1), mock.Mock(returncode=0)]
        with mock.patch("recompdeck.launcher.shutil.which", side_effect=fake_which), \
             mock.patch("recompdeck.launcher.subprocess.run", side_effect=results) as run, \
             mock.patch("recompdeck.launcher.time.sleep"):
            launcher._activate_launcher_window(env)
        self.assertEqual(run.call_count, 2)
        self.assertEqual(run.call_args_list[0].args[0], ["/usr/bin/wmctrl", "-x", "-a", "recomplauncher"])
        self.assertEqual(run.call_args_list[1].args[0], ["/usr/bin/wmctrl", "-x", "-a", "RecompLauncher"])

    def test_open_launcher_reports_immediate_crash(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            command = home / "RecompLauncher.AppImage"
            command.write_bytes(b"x")
            command.chmod(0o755)
            env = {
                "HOME": str(home),
                "PATH": "/usr/bin:/bin",
                "RECOMPDECK_RECOMPLAUNCHER_PATH": str(command),
            }
            proc = mock.Mock()
            proc.poll.return_value = 1
            with mock.patch("recompdeck.launcher.subprocess.Popen", return_value=proc), \
                 mock.patch("recompdeck.launcher.time.sleep"):
                with self.assertRaises(RecompDeckError) as ctx:
                    launcher.open_launcher(env)
            self.assertIn("closed immediately", str(ctx.exception))

    def test_close_launcher_sends_sigterm_to_process_group(self):
        with mock.patch("recompdeck.launcher.os.killpg") as killpg:
            self.assertTrue(launcher.close_launcher(4321))
            killpg.assert_called_once_with(4321, signal.SIGTERM)
        self.assertFalse(launcher.close_launcher(None))
        self.assertFalse(launcher.close_launcher(1))

    def test_close_launcher_can_signal_only_one_pid_for_steam_child(self):
        with mock.patch("recompdeck.launcher.os.kill") as kill, \
             mock.patch("recompdeck.launcher.os.killpg") as killpg:
            self.assertTrue(launcher.close_launcher(4321, process_group=False))
            kill.assert_called_once_with(4321, signal.SIGTERM)
            killpg.assert_not_called()

    def test_close_launcher_stops_a_real_detached_process(self):
        proc = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(30)"],
            start_new_session=True,
        )
        try:
            self.assertTrue(launcher.close_launcher(proc.pid))
            proc.wait(timeout=5)
            self.assertIsNotNone(proc.returncode)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)

    def test_open_folder_creates_directory_and_starts_file_manager(self):
        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / "ROMs" / "snes"
            env = {
                "HOME": td,
                "PATH": "/usr/bin:/bin",
                "LD_LIBRARY_PATH": "/plugin/runtime/lib",
                "QT_PLUGIN_PATH": "/plugin/runtime/qt",
            }
            proc = mock.Mock()
            proc.poll.return_value = None
            def fake_which(name, path=None):
                return "/usr/bin/dolphin" if name == "dolphin" else None

            with mock.patch("recompdeck.launcher.shutil.which", side_effect=fake_which), \
                 mock.patch("recompdeck.launcher.subprocess.Popen", return_value=proc) as popen, \
                 mock.patch("recompdeck.launcher.time.sleep"):
                result = launcher.open_folder(target, env)
            self.assertTrue(target.is_dir())
            self.assertEqual(result, {"opened": True, "path": str(target)})
            popen.assert_called_once()
            self.assertEqual(popen.call_args.args[0], ["/usr/bin/dolphin", str(target)])
            self.assertTrue(popen.call_args.kwargs["start_new_session"])
            child_env = popen.call_args.kwargs["env"]
            self.assertEqual(child_env["HOME"], td)
            self.assertNotIn("LD_LIBRARY_PATH", child_env)
            self.assertNotIn("QT_PLUGIN_PATH", child_env)
            self.assertEqual(child_env["QT_QPA_PLATFORM"], "xcb")

    def test_open_launcher_without_install_fails_clearly(self):
        with tempfile.TemporaryDirectory() as td:
            env = {"HOME": td, "PATH": "/usr/bin:/bin"}
            with mock.patch("recompdeck.launcher._flatpak_command", return_value=None), \
                 mock.patch("recompdeck.launcher._path_is_launcher", return_value=False), \
                 mock.patch("recompdeck.launcher.Path.iterdir", side_effect=OSError):
                with self.assertRaises(LauncherNotFound):
                    launcher.open_launcher(env)


if __name__ == "__main__":
    unittest.main()
