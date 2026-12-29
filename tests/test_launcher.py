import hashlib
import os
import pwd
import socket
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

    def test_open_launcher_runs_installed_command(self):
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
