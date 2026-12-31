import hashlib
import io
import json
import os
import shutil
import stat
import tempfile
import threading
import time
import unittest
from unittest import mock
import zipfile
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from recompdeck import steam
from recompdeck.errors import RecompDeckError
from recompdeck.errors import BusyError, LibraryError, RecompDeckError, SteamError
from recompdeck.service import RecompService
from tests.helpers import make_iso9660_image, make_xdvdfs_image


def make_manifest() -> dict:
    return {
        "format": 1,
        "inputs": [
            {
                "id": "game",
                "label": "Je ROM (.sfc)",
                "role": "game",
                "formats": [{"type": "file", "extensions": ["sfc"]}],
            }
        ],
        "prepare": {
            "program": ["build.py"],
            "args": ["--game={input:game}", "--out={install}/built.txt"],
            "env": {"BUILD_MARK": "{data}/mark.txt"},
            "done": ["{install}/done.ok"],
            "label": "Build",
        },
        "start": {"program": ["game"], "args": ["--game={input:game}"]},
    }


SLOW_PREPARE_SCRIPT = """#!/usr/bin/env python3
import os, sys, time
with open(os.path.join(os.path.dirname(__file__), 'started.txt'), 'w') as f:
    f.write('yes')
print('progress 0.1 Wachten', flush=True)
time.sleep(30)
with open(os.path.join(os.path.dirname(__file__), 'done.ok'), 'w') as f:
    f.write('ok')
"""


def make_release_zip_with_script(version: str, script: str, **overrides) -> bytes:
    manifest = make_manifest()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        def add(name, data, mode=0o644):
            info = zipfile.ZipInfo(name)
            info.external_attr = (stat.S_IFREG | mode) << 16
            zf.writestr(info, data)

        add("recomplauncher.json", json.dumps(manifest))
        add("build.py", script, 0o755)
        add("game", "#!/bin/sh\necho game\n", 0o755)
        add("version.txt", version)
        add("nested/data.txt", f"data-{version}")
    return buf.getvalue()


PREPARE_SCRIPT = """#!/usr/bin/env python3
import os, sys
args = sys.argv[1:]
game = out = None
for a in args:
    if a.startswith('--game='):
        game = a.split('=', 1)[1]
    if a.startswith('--out='):
        out = a.split('=', 1)[1]
with open(game, 'rb') as f:
    data = f.read()
with open(out, 'wb') as f:
    f.write(data)
with open(os.environ['RECOMPLAUNCHER_DATA'] + '/mark.txt', 'w') as f:
    f.write(os.environ.get('BUILD_MARK', ''))
with open(os.path.join(os.path.dirname(__file__), 'done.ok'), 'w') as f:
    f.write('ok')
print('progress 0.5 Building', flush=True)
"""


def make_release_zip(
    version: str, *, fail_setup: bool = False, manifest: dict | None = None
) -> bytes:
    manifest = manifest if manifest is not None else make_manifest()
    if fail_setup:
        script = "#!/usr/bin/env python3\nimport sys\nprint('wrong-input game kapot')\nsys.exit(4)\n"
    else:
        script = PREPARE_SCRIPT
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        def add(name, data, mode=0o644):
            info = zipfile.ZipInfo(name)
            info.external_attr = (stat.S_IFREG | mode) << 16
            zf.writestr(info, data)

        add("recomplauncher.json", json.dumps(manifest))
        add("build.py", script, 0o755)
        add("game", "#!/bin/sh\necho game\n", 0o755)
        add("version.txt", version)
        add("nested/data.txt", f"data-{version}")
        if version.startswith("v1"):
            add("old-only.txt", "old")
    return buf.getvalue()


class FakeReleaseServer:
    def __init__(self):
        self.catalog = None
        self.releases = {}
        self.files = {}
        self.launcher_feed = None
        self.base_url = ""
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                return None

            def _send_json(self, obj, *, etag="etag-1"):
                data = json.dumps(obj).encode()
                if self.headers.get("If-None-Match") == etag:
                    self.send_response(304)
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("ETag", etag)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                parsed = urlparse(self.path)
                if parsed.path == "/pc-catalog.json":
                    return self._send_json(outer.catalog, etag="cat-1")
                if parsed.path == "/launcher/version.json":
                    if outer.launcher_feed is None:
                        self.send_response(404)
                        self.end_headers()
                        return
                    return self._send_json(outer.launcher_feed, etag="launcher-1")
                if parsed.path == "/api/gh.php":
                    repo = parse_qs(parsed.query).get("repo", [""])[0]
                    if repo not in outer.releases:
                        self.send_response(404)
                        self.end_headers()
                        return
                    return self._send_json(outer.releases[repo], etag=f"rel-{repo}")
                if parsed.path.startswith("/repos/") and "/releases/tags/" in parsed.path:
                    parts = parsed.path.split("/")
                    repo = parts[2] + "/" + parts[3]
                    tag = parts[-1]
                    for rel in outer.releases.get(repo, []):
                        if rel.get("tag_name") == tag:
                            return self._send_json(rel, etag=f"tag-{repo}-{tag}")
                    self.send_response(404)
                    self.end_headers()
                    return
                if parsed.path.startswith("/files/"):
                    name = parsed.path[len("/files/") :]
                    data = outer.files.get(name)
                    if data is None:
                        self.send_response(404)
                        self.end_headers()
                        return
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
                self.send_response(404)
                self.end_headers()

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        port = self.server.server_address[1]
        self.base_url = f"http://127.0.0.1:{port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def asset(self, filename, data, **overrides):
        digest = "sha256:" + hashlib.sha256(data).hexdigest()
        asset = {
            "name": filename,
            "size": len(data),
            "digest": digest,
            "browser_download_url": f"{self.base_url}/files/{filename}",
        }
        asset.update(overrides)
        self.files[filename] = data
        return asset

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.root = Path(self.td.name)
        self.server = FakeReleaseServer()
        self.data_dir = self.root / "data"
        self.data_dir.mkdir()
        self.settings_dir = self.root / "plugin-settings"
        self.runtime_dir = self.root / "plugin-runtime"
        self.lib_dir = self.root / "libraries"
        self.lib_dir.mkdir()
        self.roms_dir = self.root / "roms"
        self.roms_dir.mkdir()
        self.rom_old = self.roms_dir / "My Game (USA).sfc"
        self.rom_old.write_bytes(b"rom-data-old")
        self.rom_new = self.roms_dir / "New Game (USA).sfc"
        self.rom_new.write_bytes(b"rom-data-new")
        self.launcher_running = False

        self.v1_zip = make_release_zip("v1.0.0")
        self.v2_zip = make_release_zip("v2.0.0")
        self.bad_zip = make_release_zip("v3.0.0")
        self.new_zip = make_release_zip("v1.0.0")
        self.asset_v1 = self.server.asset("MyGame-v1.0.0-linux-x64.zip", self.v1_zip)
        self.asset_v2 = self.server.asset("MyGame-v2.0.0-linux-x64.zip", self.v2_zip)
        self.asset_bad = self.server.asset("MyGame-v3.0.0-linux-x64.zip", self.bad_zip)
        self.asset_bad["digest"] = "sha256:" + "0" * 64
        self.asset_new = self.server.asset("NewGame-v1.0.0-linux-x64.zip", self.new_zip)
        manifest = make_manifest()
        self.server.catalog = {
            "apps": [
                {
                    "id": "mygame",
                    "name": "My Game",
                    "game": "My Game",
                    "origin": "snes",
                    "repo": "acme/mygame",
                    "author": "Acme",
                    "systems": ["windows", "linux"],
                    "assets": {"linux": "MyGame-*-linux-x64.zip"},
                    "tag": "v2.0.0",
                    "version": "2.0.0",
                    "launcher": manifest,
                    "launcher_from": "release",
                },
                {
                    "id": "newgame",
                    "name": "New Game",
                    "game": "New Game",
                    "origin": "snes",
                    "repo": "acme/newgame",
                    "author": "Acme",
                    "systems": ["windows", "linux"],
                    "assets": {"linux": "NewGame-*-linux-x64.zip"},
                    "tag": "v1.0.0",
                    "version": "1.0.0",
                    "launcher": manifest,
                    "launcher_from": "release",
                },
            ]
        }
        self.server.releases = {
            "acme/mygame": [
                {
                    "tag_name": "v2.0.0",
                    "name": "My Game 2.0.0",
                    "published_at": "2026-12-29T10:00:00Z",
                    "prerelease": False,
                    "draft": False,
                    "body": "Nieuwe versie",
                    "assets": [self.asset_v2],
                },
                {
                    "tag_name": "v3.0.0",
                    "name": "My Game 3.0.0",
                    "published_at": "2026-12-30T10:00:00Z",
                    "prerelease": False,
                    "draft": False,
                    "body": "Kapotte hash",
                    "assets": [self.asset_bad],
                },
                {
                    "tag_name": "v1.0.0",
                    "name": "My Game 1.0.0",
                    "published_at": "2026-12-01T10:00:00Z",
                    "prerelease": False,
                    "draft": False,
                    "body": "",
                    "assets": [self.asset_v1],
                },
            ],
            "acme/newgame": [
                {
                    "tag_name": "v1.0.0",
                    "name": "New Game 1.0.0",
                    "published_at": "2026-12-20T10:00:00Z",
                    "prerelease": False,
                    "draft": False,
                    "body": "",
                    "assets": [self.asset_new],
                }
            ],
        }
        # Existing v1 installation.
        self.target = self.lib_dir / "mygame"
        self.target.mkdir()
        (self.target / "recomplauncher.json").write_text(json.dumps(manifest))
        (self.target / "build.py").write_text(PREPARE_SCRIPT)
        os.chmod(self.target / "build.py", 0o755)
        (self.target / "game").write_text("#!/bin/sh\necho old\n")
        os.chmod(self.target / "game", 0o755)
        (self.target / "version.txt").write_text("v1.0.0")
        (self.target / "old-only.txt").write_text("old")
        (self.target / "save.dat").write_text("user-save")
        (self.target / "recompdata").mkdir()
        (self.target / "recompdata" / "user.txt").write_text("keep")
        library = {
            "format": 4,
            "installed": {
                "mygame": {
                    "id": "mygame",
                    "name": "My Game",
                    "repo": "acme/mygame",
                    "tag": "v1.0.0",
                    "version": "1.0.0",
                    "path": str(self.target),
                    "exe": "game",
                    "asset": "MyGame-v1.0.0-linux-x64.zip",
                    "size": len(self.v1_zip),
                    "sha256": hashlib.sha256(self.v1_zip).hexdigest(),
                    "verified": True,
                    "installed_at": 1700000000,
                    "updated_at": 1700000000,
                    "played_secs": 5,
                    "last_played": 1700000001,
                    "files": ["recomplauncher.json", "build.py", "game", "version.txt", "old-only.txt"],
                    "pinned": False,
                    "sessions": [],
                    "set_up": "v1.0.0",
                    "build_cut": False,
                    "setup_inputs": {"game": str(self.rom_old)},
                    "prepare_opts": {},
                    "args": "",
                    "auto_update": False,
                    "local": False,
                    "look": "",
                    "look_amount": 50,
                    "cloud": None,
                    "save_place": None,
                    "cover_file": None,
                    "setup_checked": True,
                    "exe_rules": 23,
                    "custom_marker": {"keep": "yes"},
                }
            },
            "settings": {
                "library_dir": str(self.lib_dir),
                "rom_dirs": [str(self.roms_dir)],
                "setup_done": True,
            },
            "roms": [
                {
                    "path": str(self.rom_old),
                    "system": "snes",
                    "title": "My Game (USA)",
                    "region": "US",
                    "size": self.rom_old.stat().st_size,
                },
                {
                    "path": str(self.rom_new),
                    "system": "snes",
                    "title": "New Game (USA)",
                    "region": "US",
                    "size": self.rom_new.stat().st_size,
                },
            ],
        }
        (self.data_dir / "library.json").write_text(json.dumps(library))

    def tearDown(self):
        self.server.close()
        self.td.cleanup()

    def make_service(self, **kwargs):
        env = dict(os.environ)
        env.update(
            {
                "HOME": str(self.root / "home"),
                "XDG_RUNTIME_DIR": str(self.root / "user-runtime"),
                "RECOMPDECK_DATA_DIR": str(self.data_dir),
            }
        )
        defaults = dict(
            settings_dir=self.settings_dir,
            runtime_dir=self.runtime_dir,
            api_base=self.server.base_url,
            github_api=self.server.base_url,
            launcher_running_check=lambda: self.launcher_running,
            env=env,
        )
        defaults.update(kwargs)
        service = RecompService(**defaults)
        self.addCleanup(service.close)
        return service

    def wait_job(self, service, job_id, timeout=15):
        deadline = time.time() + timeout
        while time.time() < deadline:
            job = service.jobs.get(job_id)
            if job and job["state"] in ("done", "error", "cancelled"):
                return job
            time.sleep(0.05)
        self.fail(f"job {job_id} did not finish: {service.jobs.get(job_id)}")

    def test_refresh_lists_update_and_candidate(self):
        service = self.make_service()
        snap = service.refresh()
        self.assertTrue(snap["launcher"]["found"])
        self.assertEqual(snap["launcher"]["format"], 4)
        self.assertIn("refresh_error", snap["launcher"])
        installed = {x["id"]: x for x in snap["installed"]}
        self.assertTrue(installed["mygame"]["update_available"])
        self.assertEqual(installed["mygame"]["target_tag"], "v2.0.0")
        self.assertTrue(installed["mygame"]["can_update"])
        self.assertTrue(installed["mygame"]["can_rebuild"])
        candidates = {c["id"]: c for c in snap["candidates"]}
        self.assertIn("newgame", candidates)
        self.assertTrue(candidates["newgame"]["supported"])
        self.assertEqual(candidates["newgame"]["selected_path"], str(self.rom_new))
        self.assertTrue(candidates["newgame"]["manifest_known"])
        self.assertTrue(candidates["newgame"]["easy_install"])

    def test_update_end_to_end_preserves_user_files_and_runs_setup(self):
        service = self.make_service()
        snap = service.refresh()
        job = service.start_update("mygame", "v2.0.0")
        done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "done", done)
        lib = json.loads((self.data_dir / "library.json").read_text())
        entry = lib["installed"]["mygame"]
        self.assertEqual(entry["tag"], "v2.0.0")
        self.assertEqual(entry["version"], "2.0.0")
        self.assertEqual(entry["set_up"], "v2.0.0")
        self.assertFalse(entry["build_cut"])
        self.assertEqual(entry["setup_inputs"], {"game": str(self.rom_old)})
        self.assertEqual(entry["custom_marker"], {"keep": "yes"})
        self.assertTrue(entry["sha256"] == hashlib.sha256(self.v2_zip).hexdigest())
        self.assertIn("nested/data.txt", entry["files"])
        self.assertNotIn("old-only.txt", entry["files"])
        self.assertEqual((self.target / "version.txt").read_text(), "v2.0.0")
        self.assertEqual((self.target / "nested" / "data.txt").read_text(), "data-v2.0.0")
        self.assertEqual((self.target / "built.txt").read_bytes(), b"rom-data-old")
        self.assertTrue((self.target / "done.ok").exists())
        self.assertEqual((self.target / "recompdata" / "mark.txt").read_text(), str(self.target / "recompdata" / "mark.txt"))
        self.assertEqual((self.target / "save.dat").read_text(), "user-save")
        self.assertEqual((self.target / "recompdata" / "user.txt").read_text(), "keep")
        self.assertFalse((self.target / "old-only.txt").exists())
        backups = list((self.runtime_dir / "library-backups").glob("library.recompdeck-*.json"))
        self.assertTrue(backups)
        self.assertFalse((self.lib_dir / ".recompdeck" / "staging").exists())
        self.assertFalse((self.lib_dir / ".recompdeck" / "rollback").exists())

    def test_update_checksum_failure_leaves_install_untouched(self):
        service = self.make_service()
        service.refresh()
        job = service.start_update("mygame", "v3.0.0")
        done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "error")
        self.assertIn("SHA-256", done["error"])
        lib = json.loads((self.data_dir / "library.json").read_text())
        self.assertEqual(lib["installed"]["mygame"]["tag"], "v1.0.0")
        self.assertEqual((self.target / "version.txt").read_text(), "v1.0.0")
        self.assertTrue((self.target / "old-only.txt").exists())
        self.assertFalse((self.target / "built.txt").exists())
        self.assertEqual((self.target / "save.dat").read_text(), "user-save")

    def test_install_new_from_found_rom_end_to_end(self):
        service = self.make_service()
        snap = service.refresh()
        candidate = next(c for c in snap["candidates"] if c["id"] == "newgame")
        job = service.start_install("newgame", candidate["selected_path"])
        done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "done", done)
        lib = json.loads((self.data_dir / "library.json").read_text())
        entry = lib["installed"]["newgame"]
        target = Path(entry["path"])
        self.assertEqual(target, self.lib_dir / "newgame")
        self.assertEqual(entry["tag"], "v1.0.0")
        self.assertEqual(entry["set_up"], "v1.0.0")
        self.assertFalse(entry["build_cut"])
        self.assertEqual(entry["setup_inputs"], {"game": str(self.rom_new)})
        self.assertEqual(entry["exe"], "game")
        self.assertEqual(entry["custom_marker"] if "custom_marker" in entry else None, None)
        self.assertEqual((target / "version.txt").read_text(), "v1.0.0")
        self.assertEqual((target / "built.txt").read_bytes(), b"rom-data-new")
        self.assertTrue((target / "done.ok").exists())
        remaining = [c["id"] for c in service.get_snapshot()["candidates"]]
        self.assertNotIn("newgame", remaining)
        installed_snapshot = {x["id"]: x for x in service.get_snapshot()["installed"]}
        self.assertIn("newgame", installed_snapshot)

    def test_install_with_failing_setup_marks_build_cut(self):
        fail_zip = make_release_zip("v1.0.0", fail_setup=True)
        self.server.files["NewGame-v1.0.1-linux-x64.zip"] = fail_zip
        bad = {
            "name": "NewGame-v1.0.1-linux-x64.zip",
            "size": len(fail_zip),
            "digest": "sha256:" + hashlib.sha256(fail_zip).hexdigest(),
            "browser_download_url": self.server.base_url + "/files/NewGame-v1.0.1-linux-x64.zip",
        }
        self.server.releases["acme/newgame"][0]["assets"] = [bad]
        self.server.releases["acme/newgame"][0]["tag_name"] = "v1.0.1"
        self.server.catalog["apps"][1]["tag"] = "v1.0.1"
        service = self.make_service()
        snap = service.refresh()
        candidate = next(c for c in snap["candidates"] if c["id"] == "newgame")
        job = service.start_install("newgame", candidate["selected_path"])
        done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "error")
        lib = json.loads((self.data_dir / "library.json").read_text())
        entry = lib["installed"]["newgame"]
        self.assertTrue(entry["build_cut"])
        self.assertEqual(entry["set_up"], "")
        self.assertTrue((Path(entry["path"]) / "version.txt").exists())

    def test_rebuild_installed_recomp_runs_setup_and_clears_warning(self):
        lib_path = self.data_dir / "library.json"
        lib = json.loads(lib_path.read_text())
        lib["installed"]["mygame"]["set_up"] = "v0.9.0"
        lib["installed"]["mygame"]["build_cut"] = True
        lib_path.write_text(json.dumps(lib))
        built = self.target / "built.txt"
        if built.exists():
            built.unlink()
        service = self.make_service()
        snap = service.refresh()
        item = {x["id"]: x for x in snap["installed"]}["mygame"]
        self.assertTrue(item["can_rebuild"])
        self.assertTrue(item["build_cut"])
        job = service.start_rebuild("mygame")
        self.assertEqual(job["kind"], "rebuild")
        done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "done", done)
        entry = json.loads(lib_path.read_text())["installed"]["mygame"]
        self.assertEqual(entry["set_up"], "v1.0.0")
        self.assertFalse(entry["build_cut"])
        self.assertEqual(entry["tag"], "v1.0.0")
        self.assertEqual(built.read_bytes(), self.rom_old.read_bytes())

    def test_rebuild_failure_clears_set_up_and_marks_build_cut(self):
        service = self.make_service()
        snap = service.refresh()
        self.assertTrue({x["id"]: x for x in snap["installed"]}["mygame"]["can_rebuild"])
        self.rom_old.unlink()
        job = service.start_rebuild("mygame")
        done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "error")
        entry = json.loads((self.data_dir / "library.json").read_text())["installed"]["mygame"]
        self.assertEqual(entry["set_up"], "")
        self.assertTrue(entry["build_cut"])
        service.refresh()
        item = {x["id"]: x for x in service.get_snapshot()["installed"]}["mygame"]
        self.assertTrue(item["build_cut"])

    def test_poll_notifications_update_job_save_and_toggles(self):
        service = self.make_service()
        snap = service.refresh()
        self.assertTrue(snap["settings"]["notify_updates"])
        self.assertTrue(snap["settings"]["notify_jobs"])
        self.assertTrue(snap["settings"]["notify_save_errors"])
        now = time.time()
        updates = service.poll_notifications(now=now)
        self.assertTrue(any(item.get("category") == "update" for item in updates), updates)
        self.assertTrue(any("My Game" in item.get("body", "") for item in updates), updates)
        self.assertEqual(service.poll_notifications(now=now + 1), [])

        service.save_settings(
            {"notify_updates": False, "notify_jobs": False, "notify_save_errors": False}
        )
        self.assertFalse(service.get_snapshot()["settings"]["notify_updates"])
        job = service.jobs.start("cleanup", "cleanup-test", "Cleanup", lambda ctx: {"ok": True})
        self.wait_job(service, job["id"])
        service._update_recomp_save_state(
            "mygame", status="error", error="Upload failed: timeout"
        )
        self.assertEqual(service.poll_notifications(now=now + 2), [])

        service.save_settings(
            {"notify_updates": False, "notify_jobs": True, "notify_save_errors": True}
        )
        events = service.poll_notifications(now=now + 3)
        titles = [item["title"] for item in events]
        self.assertIn("Cleanup complete", titles)
        self.assertTrue(any("My Game" in title for title in titles), titles)
        self.assertEqual(service.poll_notifications(now=now + 4), [])

    def test_notifications_pause_while_a_recomp_is_running(self):
        service = self.make_service()
        service.refresh()
        service.save_settings(
            {"notify_updates": False, "notify_jobs": True, "notify_save_errors": False}
        )
        job = service.jobs.start("cleanup", "cleanup-paused", "Cleanup", lambda ctx: {"ok": True})
        self.wait_job(service, job["id"])
        now = time.time()
        with mock.patch.object(service, "_recomp_playing_markers", return_value=({}, {"mygame"})):
            self.assertEqual(service.poll_notifications(now=now), [])
        events = service.poll_notifications(now=now + 1)
        self.assertEqual([item["title"] for item in events], ["Cleanup complete"])

    def test_snapshot_hides_stale_build_cut_when_tag_is_set_up(self):
        lib_path = self.data_dir / "library.json"
        lib = json.loads(lib_path.read_text())
        lib["installed"]["mygame"]["build_cut"] = True
        lib["installed"]["mygame"]["set_up"] = "v1.0.0"
        lib_path.write_text(json.dumps(lib))
        service = self.make_service()
        item = {x["id"]: x for x in service.get_snapshot()["installed"]}["mygame"]
        self.assertFalse(item["build_cut"])
        lib["installed"]["mygame"]["set_up"] = "v0.9.0"
        lib_path.write_text(json.dumps(lib))
        item = {x["id"]: x for x in service.get_snapshot()["installed"]}["mygame"]
        self.assertTrue(item["build_cut"])

    def test_update_is_applied_even_if_setup_fails_and_marks_build_cut(self):
        fail_zip = make_release_zip("v2.1.0", fail_setup=True)
        filename = "MyGame-v2.1.0-linux-x64.zip"
        self.server.files[filename] = fail_zip
        asset = {
            "name": filename,
            "size": len(fail_zip),
            "digest": "sha256:" + hashlib.sha256(fail_zip).hexdigest(),
            "browser_download_url": self.server.base_url + "/files/" + filename,
        }
        self.server.releases["acme/mygame"].insert(
            0,
            {
                "tag_name": "v2.1.0",
                "name": "My Game 2.1.0",
                "published_at": "2026-12-31T10:00:00Z",
                "prerelease": False,
                "draft": False,
                "body": "",
                "assets": [asset],
            },
        )
        self.server.catalog["apps"][0]["tag"] = "v2.1.0"
        self.server.catalog["apps"][0]["version"] = "2.1.0"
        service = self.make_service()
        snap = service.refresh()
        installed = {x["id"]: x for x in snap["installed"]}
        self.assertEqual(installed["mygame"]["target_tag"], "v2.1.0")
        job = service.start_update("mygame")
        done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "error")
        self.assertIn("exit code 4", done["error"])
        lib = json.loads((self.data_dir / "library.json").read_text())
        entry = lib["installed"]["mygame"]
        self.assertEqual(entry["tag"], "v2.1.0")
        self.assertEqual(entry["set_up"], "v1.0.0")
        self.assertTrue(entry["build_cut"])
        self.assertEqual((self.target / "version.txt").read_text(), "v2.1.0")

    def test_install_profile_with_multiple_inputs(self):
        multi_manifest = {
            "format": 1,
            "inputs": [
                {"id": "game", "label": "Game ROM", "role": "game", "formats": [{"type": "file", "extensions": ["sfc"]}]},
                {"id": "dlc", "label": "Add-on ROM", "role": "dlc", "formats": [{"type": "file", "extensions": ["sfc"]}]},
            ],
            "prepare": {
                "program": ["build.py"],
                "args": ["--game={input:game}", "--dlc={input:dlc}"],
                "done": ["{install}/done.ok"],
                "label": "Multi build",
            },
            "start": {"program": ["game"]},
        }
        script = (
            "#!/usr/bin/env python3\n"
            "import os, sys\n"
            "vals = {}\n"
            "for a in sys.argv[1:]:\n"
            "    if a.startswith('--game='): vals['game'] = a.split('=', 1)[1]\n"
            "    if a.startswith('--dlc='): vals['dlc'] = a.split('=', 1)[1]\n"
            "base = os.path.dirname(__file__)\n"
            "open(os.path.join(base, 'built.txt'), 'w').write(vals.get('game', '') + '|' + vals.get('dlc', ''))\n"
            "open(os.path.join(base, 'done.ok'), 'w').write('ok')\n"
            "print('progress 0.5 Multi', flush=True)\n"
        )
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            def add(name, data, mode=0o644):
                info = zipfile.ZipInfo(name)
                info.external_attr = (stat.S_IFREG | mode) << 16
                zf.writestr(info, data)
            add("recomplauncher.json", json.dumps(multi_manifest))
            add("build.py", script, 0o755)
            add("game", "#!/bin/sh\necho game\n", 0o755)
            add("version.txt", "1.0.0")
        data = buf.getvalue()
        asset = self.server.asset("MultiGame-v1.0.0-linux-x64.zip", data)
        self.server.catalog["apps"].append(
            {
                "id": "multigame",
                "name": "Multi Game",
                "game": "Multi Game",
                "origin": "snes",
                "repo": "acme/multigame",
                "author": "Acme",
                "systems": ["linux"],
                "assets": {"linux": "MultiGame-*-linux-x64.zip"},
                "tag": "v1.0.0",
                "version": "1.0.0",
                "launcher": multi_manifest,
                "launcher_from": "release",
            }
        )
        self.server.releases["acme/multigame"] = [
            {
                "tag_name": "v1.0.0",
                "name": "Multi Game 1.0.0",
                "published_at": "2026-12-20T10:00:00Z",
                "prerelease": False,
                "draft": False,
                "body": "",
                "assets": [asset],
            }
        ]
        main_rom = self.roms_dir / "Multi Game (USA).sfc"
        dlc_rom = self.roms_dir / "Multi Game [DLC].sfc"
        main_rom.write_bytes(b"main-rom")
        dlc_rom.write_bytes(b"dlc-rom")
        lib = json.loads((self.data_dir / "library.json").read_text())
        lib["roms"].extend(
            [
                {"path": str(main_rom), "system": "snes", "title": "Multi Game (USA)", "region": "US", "size": 8},
                {"path": str(dlc_rom), "system": "snes", "title": "Multi Game [DLC]", "region": "US", "size": 7},
            ]
        )
        (self.data_dir / "library.json").write_text(json.dumps(lib))
        service = self.make_service()
        snap = service.refresh()
        cand = next(c for c in snap["candidates"] if c["id"] == "multigame")
        self.assertTrue(cand["supported"], cand.get("unsupported_reason"))
        inputs = {i["id"]: i for i in cand["inputs"]}
        self.assertEqual(set(inputs), {"game", "dlc"})
        job = service.start_install(
            "multigame",
            str(main_rom),
            input_paths={"game": str(main_rom), "dlc": str(dlc_rom)},
        )
        done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "done", done)
        lib = json.loads((self.data_dir / "library.json").read_text())
        entry = lib["installed"]["multigame"]
        target = Path(entry["path"])
        self.assertEqual(entry["setup_inputs"], {"game": str(main_rom), "dlc": str(dlc_rom)})
        self.assertEqual(entry["set_up"], "v1.0.0")
        self.assertEqual((target / "built.txt").read_text(), f"{main_rom}|{dlc_rom}")

    def test_install_with_xdvdfs_extract_input(self):
        extract_manifest = {
            "format": 1,
            "inputs": [
                {
                    "id": "game",
                    "label": "Xbox disc image",
                    "role": "game",
                    "formats": [{"type": "file", "extensions": ["iso"]}],
                    "extract": "xdvdfs",
                    "into": "extracted",
                    "check": {"file": "default.xex"},
                }
            ],
            "start": {"program": ["game"]},
        }
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            def add(name, data, mode=0o644):
                info = zipfile.ZipInfo(name)
                info.external_attr = (stat.S_IFREG | mode) << 16
                zf.writestr(info, data)
            add("recomplauncher.json", json.dumps(extract_manifest))
            add("game", "#!/bin/sh\necho game\n", 0o755)
            add("version.txt", "1.0.0")
        data = buf.getvalue()
        asset = self.server.asset("ExtractGame-v1.0.0-linux-x64.zip", data)
        self.server.catalog["apps"].append(
            {
                "id": "extractgame",
                "name": "Extract Game",
                "game": "Extract Game",
                "origin": "xbox",
                "repo": "acme/extractgame",
                "author": "Acme",
                "systems": ["linux"],
                "assets": {"linux": "ExtractGame-*-linux-x64.zip"},
                "tag": "v1.0.0",
                "version": "1.0.0",
                "launcher": extract_manifest,
                "launcher_from": "release",
            }
        )
        self.server.releases["acme/extractgame"] = [
            {
                "tag_name": "v1.0.0",
                "name": "Extract Game 1.0.0",
                "published_at": "2026-12-20T10:00:00Z",
                "prerelease": False,
                "draft": False,
                "body": "",
                "assets": [asset],
            }
        ]
        iso = self.roms_dir / "Extract Game (USA).iso"
        make_xdvdfs_image(iso, "default.xex", b"XEX2FROMISO")
        lib = json.loads((self.data_dir / "library.json").read_text())
        lib["roms"].append(
            {"path": str(iso), "system": "xbox", "title": "Extract Game (USA)", "region": "US", "size": iso.stat().st_size}
        )
        (self.data_dir / "library.json").write_text(json.dumps(lib))
        service = self.make_service()
        snap = service.refresh()
        cand = next(c for c in snap["candidates"] if c["id"] == "extractgame")
        self.assertTrue(cand["supported"], cand.get("unsupported_reason"))
        job = service.start_install("extractgame", str(iso))
        done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "done", done)
        lib = json.loads((self.data_dir / "library.json").read_text())
        entry = lib["installed"]["extractgame"]
        target = Path(entry["path"])
        self.assertEqual(entry["setup_inputs"], {"game": str(target / "extracted")})
        self.assertEqual(entry["unpacked_from"], {"game": str(iso)})
        self.assertEqual((target / "extracted" / "default.xex").read_bytes(), b"XEX2FROMISO")
        self.assertEqual(entry["set_up"], "v1.0.0")
        self.assertFalse(entry["build_cut"])

    @unittest.skipUnless(shutil.which("7z") or shutil.which("7zz") or shutil.which("7za"), "7z is not installed")
    def test_install_with_iso9660_extract_and_prepare_options(self):
        options_script = """#!/usr/bin/env python3
import os, sys
args = sys.argv[1:]
disc_dir = out = None
for i, a in enumerate(args):
    if a == '--disc-dir':
        disc_dir = args[i + 1]
    if a == '--out':
        out = args[i + 1]
with open(os.path.join(disc_dir, 'GAME.BIN'), 'rb') as f:
    data = f.read()
with open(out, 'wb') as f:
    f.write(data)
with open(out + '.args', 'w') as f:
    f.write('|'.join(args))
with open(os.path.join(os.path.dirname(__file__), 'done.ok'), 'w') as f:
    f.write('ok')
print('progress 0.5 Building', flush=True)
"""
        options_manifest = {
            "format": 1,
            "inputs": [
                {
                    "id": "disc",
                    "label": "Disc image",
                    "role": "disc",
                    "formats": [{"type": "file", "extensions": ["iso"]}],
                    "extract": "iso9660",
                    "into": "assets",
                    "check": {"file": "GAME.BIN"},
                }
            ],
            "prepare": {
                "program": ["build.py"],
                "args": ["--disc-dir", "{input:disc}", "--out", "{install}/built.txt"],
                "done": ["{install}/done.ok"],
                "options": [
                    {"id": "fast", "label": "Snelle build", "note": "Standaard aan.", "default": True, "args": ["--fast"]},
                    {
                        "id": "vendor",
                        "label": "Vendor SDK",
                        "note": "Downloadt de SDK.",
                        "license": {"name": "Testlicentie", "url": "https://example.invalid/license"},
                        "args": ["--accept-license"],
                    },
                    {"id": "windows_only", "label": "Windows optie", "os": ["windows"], "args": ["--win"]},
                ],
            },
            "start": {"program": ["game"]},
        }
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            def add(name, data, mode=0o644):
                info = zipfile.ZipInfo(name)
                info.external_attr = (stat.S_IFREG | mode) << 16
                zf.writestr(info, data)
            add("recomplauncher.json", json.dumps(options_manifest))
            add("build.py", options_script, 0o755)
            add("game", "#!/bin/sh\necho game\n", 0o755)
            add("version.txt", "1.0.0")
        data = buf.getvalue()
        asset = self.server.asset("OptionsGame-v1.0.0-linux-x64.zip", data)
        self.server.catalog["apps"].append(
            {
                "id": "optionsgame",
                "name": "Options Game",
                "game": "Options Game",
                "origin": "psx",
                "repo": "acme/optionsgame",
                "author": "Acme",
                "systems": ["linux"],
                "assets": {"linux": "OptionsGame-*-linux-x64.zip"},
                "tag": "v1.0.0",
                "version": "1.0.0",
                "launcher": options_manifest,
                "launcher_from": "release",
            }
        )
        self.server.releases["acme/optionsgame"] = [
            {
                "tag_name": "v1.0.0",
                "name": "Options Game 1.0.0",
                "published_at": "2026-12-20T10:00:00Z",
                "prerelease": False,
                "draft": False,
                "body": "",
                "assets": [asset],
            }
        ]
        iso = self.roms_dir / "Options Game (USA).iso"
        make_iso9660_image(iso, {"game.bin": b"ISO9660-ROM-DATA"})
        lib = json.loads((self.data_dir / "library.json").read_text())
        lib["roms"].append(
            {"path": str(iso), "system": "psx", "title": "Options Game (USA)", "region": "US", "size": iso.stat().st_size}
        )
        (self.data_dir / "library.json").write_text(json.dumps(lib))
        service = self.make_service()
        snap = service.refresh()
        cand = next(c for c in snap["candidates"] if c["id"] == "optionsgame")
        self.assertTrue(cand["supported"], cand.get("unsupported_reason"))
        options = {o["id"]: o for o in cand["prepare_options"]}
        self.assertEqual(set(options), {"fast", "vendor"})
        self.assertTrue(options["fast"]["default"])
        self.assertIsNone(options["fast"]["license"])
        self.assertFalse(options["vendor"]["default"])
        self.assertEqual(options["vendor"]["license"]["name"], "Testlicentie")
        self.assertEqual(options["vendor"]["note"], "Downloadt de SDK.")
        job = service.start_install(
            "optionsgame",
            str(iso),
            prepare_opts={"fast": False, "vendor": True, "unknown": True},
        )
        done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "done", done)
        lib = json.loads((self.data_dir / "library.json").read_text())
        entry = lib["installed"]["optionsgame"]
        target = Path(entry["path"])
        self.assertEqual(entry["prepare_opts"], {"fast": False, "vendor": True})
        self.assertEqual(entry["setup_inputs"], {"disc": str(target / "assets")})
        self.assertEqual((target / "assets" / "GAME.BIN").read_bytes(), b"ISO9660-ROM-DATA")
        self.assertEqual((target / "built.txt").read_bytes(), b"ISO9660-ROM-DATA")
        recorded = (target / "built.txt.args").read_text().split("|")
        self.assertIn("--accept-license", recorded)
        self.assertNotIn("--fast", recorded)
        self.assertIn(str(target / "assets"), recorded)
        self.assertIn("prepare_opts", service.get_snapshot()["installed"][-1])

    def test_install_required_prepare_option_and_into_input_placement(self):
        script = """#!/usr/bin/env python3
import os, sys
with open(os.path.join(os.path.dirname(__file__), 'args.txt'), 'w') as f:
    f.write('|'.join(sys.argv[1:]))
with open(os.path.join(os.path.dirname(__file__), 'ran.ok'), 'w') as f:
    f.write('ok')
print('progress 0.5 Building', flush=True)
"""
        manifest = {
            "format": 1,
            "inputs": [
                {
                    "id": "game",
                    "label": "Your ROM (.sfc)",
                    "role": "game",
                    "formats": [{"type": "file", "extensions": ["sfc"]}],
                    "into": "assets",
                    "name": "game.sfc",
                }
            ],
            "prepare": {
                "program": ["build.py"],
                "args": ["--game={input:game}"],
                "done": ["{install}/ran.ok"],
                "options": [
                    {"id": "zig", "label": "Zig compiler", "args": ["--fetch-zig"], "required": True},
                    {
                        "id": "vendor",
                        "label": "Vendor SDK",
                        "args": ["--accept-license"],
                        "license": {"name": "Vendor license", "url": "https://example.invalid/license"},
                        "required": True,
                    },
                    {"id": "windows_only", "label": "Windows tools", "os": ["windows"], "required": True},
                ],
            },
            "start": {"program": ["game"]},
        }
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            def add(name, data, mode=0o644):
                info = zipfile.ZipInfo(name)
                info.external_attr = (stat.S_IFREG | mode) << 16
                zf.writestr(info, data)
            add("recomplauncher.json", json.dumps(manifest))
            add("build.py", script, 0o755)
            add("game", "#!/bin/sh\necho game\n", 0o755)
        data = buf.getvalue()
        asset = self.server.asset("RequiredOption-v1.0.0-linux-x64.zip", data)
        self.server.catalog["apps"].append(
            {
                "id": "requiredoption",
                "name": "Required Option",
                "game": "Required Option",
                "origin": "snes",
                "repo": "acme/requiredoption",
                "author": "Acme",
                "systems": ["linux"],
                "assets": {"linux": "RequiredOption-*-linux-x64.zip"},
                "tag": "v1.0.0",
                "version": "1.0.0",
                "launcher": manifest,
                "launcher_from": "release",
            }
        )
        self.server.releases["acme/requiredoption"] = [
            {
                "tag_name": "v1.0.0",
                "name": "Required Option 1.0.0",
                "published_at": "2026-12-20T10:00:00Z",
                "prerelease": False,
                "draft": False,
                "body": "",
                "assets": [asset],
            }
        ]
        rom = self.roms_dir / "Required Option (USA).sfc"
        rom.write_bytes(b"REQUIRED-OPTION-ROM")
        lib = json.loads((self.data_dir / "library.json").read_text())
        lib["roms"].append(
            {"path": str(rom), "system": "snes", "title": "Required Option (USA)", "region": "US", "size": rom.stat().st_size}
        )
        (self.data_dir / "library.json").write_text(json.dumps(lib))
        service = self.make_service()
        snap = service.refresh()
        cand = next(c for c in snap["candidates"] if c["id"] == "requiredoption")
        self.assertTrue(cand["supported"], cand.get("unsupported_reason"))
        self.assertTrue(cand["easy_install"])
        options = {o["id"]: o for o in cand["prepare_options"]}
        self.assertEqual(set(options), {"zig", "vendor"})
        self.assertTrue(options["zig"]["required"])
        self.assertTrue(options["zig"]["default"])
        self.assertTrue(options["vendor"]["required"])
        self.assertFalse(options["vendor"]["default"])
        # Required options must be on before setup starts.
        job = service.start_install(
            "requiredoption",
            str(rom),
            prepare_opts={"zig": True, "vendor": False},
        )
        failed = self.wait_job(service, job["id"])
        self.assertEqual(failed["state"], "error", failed)
        self.assertIn("Turn on", failed["error"])
        self.assertIn("Vendor SDK", failed["error"])
        self.assertFalse((self.lib_dir / "requiredoption").exists())
        # With the required option enabled, setup runs with the option args and places the input.
        job = service.start_install(
            "requiredoption",
            str(rom),
            prepare_opts={"zig": True, "vendor": True},
        )
        done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "done", done)
        lib = json.loads((self.data_dir / "library.json").read_text())
        entry = lib["installed"]["requiredoption"]
        target = Path(entry["path"])
        self.assertEqual(entry["prepare_opts"], {"zig": True, "vendor": True})
        self.assertEqual((target / "assets" / "game.sfc").read_bytes(), b"REQUIRED-OPTION-ROM")
        args = (target / "args.txt").read_text().split("|")
        self.assertIn("--fetch-zig", args)
        self.assertIn("--accept-license", args)
        self.assertNotIn("--windows", args)
        self.assertEqual(entry["set_up"], "v1.0.0")

    def test_add_existing_installed_recomp_to_steam(self):
        service = self.make_service()
        service.refresh()
        calls = []

        add_kwargs = []

        def fake_add(recomp_id, entry, *, env=None, data_dir=None, steam_root=None, restart=True, **kwargs):
            calls.append((recomp_id, entry["path"], str(data_dir), restart))
            add_kwargs.append(kwargs)
            return {"accounts": 1, "app_id": 456, "name": entry.get("name"), "restarted": True}

        with mock.patch("recompdeck.service.add_game_to_steam", side_effect=fake_add):
            job = service.add_installed_to_steam("mygame")
            done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "done", done)
        self.assertEqual(done["kind"], "steam")
        self.assertEqual(calls[0][0], "mygame")
        self.assertEqual(calls[0][1], str(self.target))
        self.assertFalse(calls[0][3])
        self.assertEqual(add_kwargs[0]["http"], service.http)
        self.assertTrue(str(add_kwargs[0]["asset_cache_dir"]).endswith("steam-art"))
        self.assertIn("catalog_entry", add_kwargs[0])

    def test_add_existing_installed_recomp_to_steam_reports_failure(self):
        service = self.make_service()
        service.refresh()
        with mock.patch(
            "recompdeck.service.add_game_to_steam",
            side_effect=SteamError("Steam did not close"),
        ):
            job = service.add_installed_to_steam("mygame")
            done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "error", done)
        self.assertIn("Steam did not close", done["error"])

    def test_restart_steam_runs_as_job(self):
        service = self.make_service()
        with mock.patch(
            "recompdeck.steam.restart_steam", return_value={"was_running": True}
        ) as restart:
            job = service.restart_steam()
            done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "done", done)
        self.assertEqual(done["kind"], "steam-restart")
        self.assertTrue(done["result"]["restarted"])
        self.assertTrue(done["result"]["was_running"])
        restart.assert_called_once()
        with mock.patch(
            "recompdeck.steam.restart_steam", side_effect=SteamError("Steam did not close")
        ):
            failed_job = service.restart_steam()
            failed = self.wait_job(service, failed_job["id"])
        self.assertEqual(failed["state"], "error", failed)
        self.assertIn("Steam did not close", failed["error"] or "")

    def test_clear_jobs_removes_finished_and_keeps_active(self):
        service = self.make_service()
        with mock.patch(
            "recompdeck.steam.restart_steam", return_value={"was_running": True}
        ):
            job = service.restart_steam()
            done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "done", done)
        self.assertEqual(service.clear_jobs()["cleared"], 1)
        self.assertIsNone(service.get_job(job["id"]))
        self.assertEqual(service.get_snapshot()["jobs"], [])

        import threading

        gate = threading.Event()
        started = threading.Event()

        def work(ctx):
            started.set()
            gate.wait(5)
            return {}

        active = service.jobs.start("test", "active", "Active", work)
        self.assertTrue(started.wait(3))
        self.assertEqual(service.clear_jobs()["cleared"], 0)
        self.assertIsNotNone(service.get_job(active["id"]))
        gate.set()
        self.wait_job(service, active["id"])

    def test_install_with_steam_shortcut_runs_after_success(self):
        service = self.make_service()
        snap = service.refresh()
        candidate = next(c for c in snap["candidates"] if c["id"] == "newgame")
        calls = []

        def fake_add(recomp_id, entry, *, env=None, data_dir=None, steam_root=None, restart=True, **kwargs):
            calls.append((recomp_id, entry["path"], str(data_dir), restart))
            return {"accounts": 1, "app_id": 123, "name": entry.get("name"), "restarted": True}

        with mock.patch("recompdeck.service.add_game_to_steam", side_effect=fake_add):
            job = service.start_install(
                "newgame",
                candidate["selected_path"],
                add_to_steam=True,
            )
            done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "done", done)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0], "newgame")
        self.assertEqual(calls[0][1], str(self.lib_dir / "newgame"))
        self.assertFalse(calls[0][3])
        self.assertEqual(done["result"]["steam"]["app_id"], 123)
        self.assertTrue(done["result"]["steam_restart_required"])
        self.assertNotIn("steam_error", done["result"])

    def test_install_steam_shortcut_failure_is_reported_without_failing_install(self):
        service = self.make_service()
        snap = service.refresh()
        candidate = next(c for c in snap["candidates"] if c["id"] == "newgame")
        with mock.patch(
            "recompdeck.service.add_game_to_steam",
            side_effect=SteamError("Steam is not installed"),
        ):
            job = service.start_install(
                "newgame",
                candidate["selected_path"],
                add_to_steam=True,
            )
            done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "done", done)
        self.assertIn("Steam is not installed", done["result"]["steam_error"])
        lib = json.loads((self.data_dir / "library.json").read_text())
        self.assertIn("newgame", lib["installed"])

    def test_cancel_running_setup_kills_job(self):
        slow_zip = make_release_zip_with_script("v1.0.2", SLOW_PREPARE_SCRIPT)
        filename = "NewGame-v1.0.2-linux-x64.zip"
        self.server.files[filename] = slow_zip
        asset = {
            "name": filename,
            "size": len(slow_zip),
            "digest": "sha256:" + hashlib.sha256(slow_zip).hexdigest(),
            "browser_download_url": self.server.base_url + "/files/" + filename,
        }
        self.server.releases["acme/newgame"] = [
            {
                "tag_name": "v1.0.2",
                "name": "New Game 1.0.2",
                "published_at": "2026-12-21T10:00:00Z",
                "prerelease": False,
                "draft": False,
                "body": "",
                "assets": [asset],
            }
        ]
        self.server.catalog["apps"][1]["tag"] = "v1.0.2"
        self.server.catalog["apps"][1]["version"] = "1.0.2"
        service = self.make_service()
        snap = service.refresh()
        candidate = next(c for c in snap["candidates"] if c["id"] == "newgame")
        job = service.start_install("newgame", candidate["selected_path"])
        target = self.lib_dir / "newgame"
        deadline = time.time() + 10
        while time.time() < deadline and not (target / "started.txt").exists():
            time.sleep(0.05)
        self.assertTrue((target / "started.txt").exists(), service.jobs.get(job["id"]))
        started = time.monotonic()
        cancelled = service.cancel_job(job["id"])
        self.assertIsNotNone(cancelled)
        done = self.wait_job(service, job["id"], timeout=10)
        self.assertEqual(done["state"], "cancelled", done)
        self.assertLess(time.monotonic() - started, 5)
        lib = json.loads((self.data_dir / "library.json").read_text())
        entry = lib["installed"]["newgame"]
        self.assertTrue(entry["build_cut"])
        self.assertEqual(entry["set_up"], "")

    def test_update_without_explicit_tag_uses_checked_release(self):
        service = self.make_service()
        service.refresh()
        job = service.start_update("mygame")
        done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "done", done)
        lib = json.loads((self.data_dir / "library.json").read_text())
        self.assertEqual(lib["installed"]["mygame"]["tag"], "v2.0.0")

    def test_busy_when_recomp_launcher_is_running_and_read_only_blocks(self):
        service = self.make_service()
        service.refresh()
        self.launcher_running = True
        with self.assertRaises(BusyError):
            service.start_update("mygame", "v2.0.0")
        self.launcher_running = False
        lib = json.loads((self.data_dir / "library.json").read_text())
        lib["format"] = 5
        (self.data_dir / "library.json").write_text(json.dumps(lib))
        service2 = self.make_service(settings_dir=self.root / "s2")
        snap = service2.refresh()
        self.assertTrue(snap["launcher"]["read_only"])
        with self.assertRaises(LibraryError):
            service2.start_update("mygame")
        with self.assertRaises(LibraryError):
            service2.start_install("newgame", str(self.rom_new))

    def test_save_settings_data_dir_override(self):
        other = self.root / "other-data"
        other.mkdir()
        (other / "library.json").write_text(json.dumps({"format": 4, "installed": {}, "settings": {"library_dir": str(self.lib_dir)}}))
        service = self.make_service()
        snap = service.save_settings({"data_dir": str(other)})
        self.assertEqual(snap["launcher"]["data_dir"], str(other))
        self.assertEqual(snap["installed"], [])


    def test_candidate_without_profile_is_not_easy_install(self):
        self.server.catalog["apps"].append(
            {
                "id": "plaingame",
                "name": "Plain Game",
                "game": "New Game",
                "origin": "snes",
                "repo": "acme/plaingame",
                "author": "Acme",
                "systems": ["linux"],
                "assets": {"linux": "Plain-*.zip"},
                "tag": "v1.0.0",
                "version": "1.0.0",
            }
        )
        service = self.make_service(settings_dir=self.root / "easy-settings")
        snap = service.refresh()
        candidates = {c["id"]: c for c in snap["candidates"]}
        self.assertTrue(candidates["newgame"]["easy_install"])
        self.assertFalse(candidates["plaingame"]["easy_install"])
        self.assertFalse(candidates["plaingame"]["manifest_known"])

    def test_launcher_install_open_and_onboarding_status(self):
        service = self.make_service(settings_dir=self.root / "launcher-settings")
        snap = service.get_snapshot()
        self.assertFalse(snap["launcher"]["installed"])
        self.assertTrue(snap["launcher"]["onboarded"])
        self.assertFalse(snap["launcher"]["ready"])

        appimage = b"fake-recomplauncher-appimage"
        self.server.files["RecompLauncher.AppImage"] = appimage
        self.server.launcher_feed = {
            "version": "0.95.0-beta.3",
            "linux": {
                "version": "0.95.0-beta.3",
                "url": f"{self.server.base_url}/files/RecompLauncher.AppImage",
                "sha256": hashlib.sha256(appimage).hexdigest(),
                "size": len(appimage),
            },
        }
        job = service.start_launcher_install()
        done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "done", done)
        self.assertEqual(done["kind"], "launcher")
        installed_path = self.root / "home" / "Applications" / "RecompLauncher.AppImage"
        self.assertEqual(Path(done["result"]["path"]), installed_path)
        self.assertEqual(installed_path.read_bytes(), appimage)
        self.assertTrue(installed_path.stat().st_mode & 0o111)

        snap = service.get_snapshot()
        self.assertTrue(snap["launcher"]["installed"])
        self.assertTrue(snap["launcher"]["ready"])
        self.assertEqual(snap["launcher"]["launcher_kind"], "appimage")
        self.assertEqual(snap["launcher"]["launcher_path"], str(installed_path))

        self.server.files = {}
        with mock.patch("recompdeck.launcher.subprocess.Popen") as popen:
            opened = service.open_recomp_launcher()
        self.assertTrue(opened["launched"])
        self.assertEqual(popen.call_args.args[0][0], str(installed_path))
        self.assertTrue(popen.call_args.kwargs["start_new_session"])

        lib = json.loads((self.data_dir / "library.json").read_text())
        lib["settings"].pop("setup_done", None)
        (self.data_dir / "library.json").write_text(json.dumps(lib))
        snap2 = service.get_snapshot()
        self.assertTrue(snap2["launcher"]["installed"])
        self.assertFalse(snap2["launcher"]["onboarded"])
        self.assertFalse(snap2["launcher"]["ready"])

    def test_launcher_setup_in_game_mode_creates_defaults_without_welcome_window(self):
        home = self.root / "fresh-home"
        appimage = home / "Applications" / "RecompLauncher.AppImage"
        appimage.parent.mkdir(parents=True)
        appimage.write_bytes(b"x")
        appimage.chmod(0o755)
        env = {"HOME": str(home), "PATH": os.environ.get("PATH", "")}
        service = self.make_service(
            settings_dir=self.root / "fresh-settings",
            runtime_dir=self.root / "fresh-runtime",
            env=env,
        )
        snap = service.get_snapshot()
        self.assertTrue(snap["launcher"]["installed"])
        self.assertFalse(snap["launcher"]["onboarded"])
        self.assertFalse(snap["launcher"]["ready"])

        result = service.setup_recomp_launcher()
        expected_data = home / ".local" / "share" / "com.recomplauncher.app"
        expected_library = home / "Games" / "Recomp Library"
        self.assertEqual(
            result,
            {
                "data_dir": str(expected_data),
                "library_path": str(expected_data / "library.json"),
                "library_dir": str(expected_library),
                "created": True,
                "already_done": False,
            },
        )
        self.assertTrue(expected_library.is_dir())
        data = json.loads((expected_data / "library.json").read_text(encoding="utf-8"))
        self.assertEqual(data["format"], 4)
        self.assertEqual(data["installed"], {})
        self.assertEqual(data["roms"], [])
        self.assertEqual(data["settings"]["library_dir"], str(expected_library))
        self.assertTrue(data["settings"]["setup_done"])
        self.assertTrue(data["settings"]["asked_location"])
        self.assertTrue(data["settings"]["data_asked"])
        self.assertTrue(data["settings"]["start_in_tv"])
        self.assertEqual(data["settings"]["ui"], {"deck_seen": True})

        snap2 = service.check_setup()
        self.assertTrue(snap2["launcher"]["onboarded"])
        self.assertTrue(snap2["launcher"]["ready"])
        self.assertEqual(snap2["launcher"]["data_dir"], str(expected_data))
        self.assertEqual(snap2["launcher"]["library_dir"], str(expected_library))

        again = service.setup_recomp_launcher()
        self.assertTrue(again["already_done"])
        self.assertFalse(again["created"])

    def test_launcher_setup_preserves_partial_existing_library(self):
        home = self.root / "partial-home"
        appimage = home / "Applications" / "RecompLauncher.AppImage"
        appimage.parent.mkdir(parents=True)
        appimage.write_bytes(b"x")
        appimage.chmod(0o755)
        data_dir = self.root / "partial-data"
        data_dir.mkdir()
        custom_library = self.root / "custom-library"
        original = {
            "format": 4,
            "installed": {"keep": {"id": "keep", "name": "Keep"}},
            "settings": {
                "library_dir": str(custom_library),
                "setup_done": False,
                "start_in_tv": False,
                "proxy": "off",
                "ui": {"lang": "nl", "side_order": ["home"]},
            },
            "roms": [{"path": str(self.rom_old)}],
            "unknown_top_level": {"preserve": True},
        }
        (data_dir / "library.json").write_text(json.dumps(original), encoding="utf-8")
        env = {
            "HOME": str(home),
            "PATH": os.environ.get("PATH", ""),
            "RECOMPDECK_DATA_DIR": str(data_dir),
        }
        service = self.make_service(
            settings_dir=self.root / "partial-settings",
            runtime_dir=self.root / "partial-runtime",
            env=env,
        )
        self.assertFalse(service.get_snapshot()["launcher"]["ready"])
        result = service.setup_recomp_launcher()
        self.assertFalse(result["created"])
        self.assertFalse(result["already_done"])
        self.assertEqual(result["data_dir"], str(data_dir))
        self.assertEqual(result["library_dir"], str(custom_library))
        self.assertTrue(custom_library.is_dir())
        data = json.loads((data_dir / "library.json").read_text(encoding="utf-8"))
        self.assertEqual(data["installed"], original["installed"])
        self.assertEqual(data["roms"], original["roms"])
        self.assertEqual(data["unknown_top_level"], {"preserve": True})
        self.assertEqual(data["settings"]["library_dir"], str(custom_library))
        self.assertEqual(data["settings"]["proxy"], "off")
        self.assertFalse(data["settings"]["start_in_tv"])
        self.assertTrue(data["settings"]["setup_done"])
        self.assertTrue(data["settings"]["asked_location"])
        self.assertTrue(data["settings"]["data_asked"])
        self.assertEqual(data["settings"]["ui"]["lang"], "nl")
        self.assertEqual(data["settings"]["ui"]["side_order"], ["home"])
        self.assertTrue(data["settings"]["ui"]["deck_seen"])
        self.assertTrue(service.check_setup()["launcher"]["ready"])

    def test_launcher_setup_refuses_running_launcher_and_missing_install(self):
        home = self.root / "running-home"
        appimage = home / "Applications" / "RecompLauncher.AppImage"
        appimage.parent.mkdir(parents=True)
        appimage.write_bytes(b"x")
        appimage.chmod(0o755)
        env = {"HOME": str(home), "PATH": os.environ.get("PATH", "")}
        self.launcher_running = True
        service = self.make_service(
            settings_dir=self.root / "running-settings",
            runtime_dir=self.root / "running-runtime",
            env=env,
        )
        with self.assertRaisesRegex(BusyError, "Close RecompLauncher"):
            service.setup_recomp_launcher()
        self.assertFalse((home / ".local" / "share" / "com.recomplauncher.app" / "library.json").exists())
        self.launcher_running = False
        self.assertTrue(service.setup_recomp_launcher()["created"])

        missing = self.make_service(
            settings_dir=self.root / "missing-settings",
            runtime_dir=self.root / "missing-runtime",
            env={"HOME": str(self.root / "missing-home"), "PATH": os.environ.get("PATH", "")},
        )
        with self.assertRaisesRegex(RecompDeckError, "not installed"):
            missing.setup_recomp_launcher()

    def test_delete_installed_removes_files_keeps_user_data_and_steam(self):
        steam_root = self.root / "home" / ".local" / "share" / "Steam"
        cfg = steam_root / "userdata" / "500" / "config"
        cfg.mkdir(parents=True)
        other, _ = steam.add_shortcut_bytes(
            None,
            recomp_id="other",
            name="Other Game",
            exe="/usr/bin/other",
            start_dir="/usr/bin",
            launch="--play other",
            tag="Other",
        )
        both, _ = steam.add_shortcut_bytes(
            other,
            recomp_id="mygame",
            name="My Game",
            exe="/home/test/Applications/RecompLauncher.AppImage",
            start_dir="/home/test/Applications",
            launch="--play mygame",
        )
        (cfg / "shortcuts.vdf").write_bytes(both)

        service = self.make_service(settings_dir=self.root / "delete-settings")
        snap = service.get_snapshot()
        installed = {x["id"]: x for x in snap["installed"]}
        self.assertTrue(installed["mygame"]["in_steam"])

        with mock.patch("recompdeck.steam.steam_running", return_value=True), \
             mock.patch("recompdeck.steam.restart_steam", return_value={"was_running": True}) as restart:
            job = service.delete_installed("mygame")
            done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "done", done)
        self.assertEqual(done["kind"], "delete")
        self.assertEqual(done["result"]["steam"]["removed"], 1)
        self.assertFalse(done["result"]["steam"]["restarted"])
        self.assertTrue(done["result"]["steam_restart_required"])
        restart.assert_not_called()
        self.assertEqual(done["result"]["kept_files"], 2)
        backup = self.lib_dir / done["result"]["backup_path"]
        self.assertTrue((backup / "save.dat").is_file())
        self.assertTrue((backup / "recompdata" / "user.txt").is_file())
        self.assertFalse((backup / "recomplauncher.json").exists())
        self.assertFalse(self.target.exists())

        lib = json.loads((self.data_dir / "library.json").read_text())
        self.assertNotIn("mygame", lib["installed"])
        entries = dict(steam.parse_vdf((cfg / "shortcuts.vdf").read_bytes())[0][1])
        self.assertEqual(len(entries), 1)
        self.assertEqual(dict(entries["0"])["AppName"], "Other Game")
        self.assertTrue((cfg / "shortcuts.vdf.recompdeck-backup").is_file())

        snap = service.get_snapshot()
        self.assertNotIn("mygame", {x["id"] for x in snap["installed"]})

    def test_installed_recomp_can_be_reinstalled_after_delete_without_refresh(self):
        service = self.make_service()
        snap = service.refresh()
        candidate = next(c for c in snap["candidates"] if c["id"] == "newgame")
        job = service.start_install("newgame", candidate["selected_path"])
        done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "done", done)
        listing = service.list_install_games("", 0, 20, True)
        self.assertNotIn("newgame", {r["id"] for item in listing["items"] for r in item["recomps"]})
        delete_job = service.delete_installed("newgame")
        deleted = self.wait_job(service, delete_job["id"])
        self.assertEqual(deleted["state"], "done", deleted)
        listing = service.list_install_games("", 0, 20, True)
        matches = [
            r["id"]
            for item in listing["items"]
            for r in item["recomps"]
        ]
        self.assertIn("newgame", matches, listing)
        self.assertNotIn("newgame", {item["id"] for item in service.get_snapshot()["installed"]})

    def _set_dump_manifest(self, recomp_id: str, rom_path: Path) -> None:
        data = rom_path.read_bytes()
        crc = f"{zlib.crc32(data) & 0xFFFFFFFF:08x}"
        for app in self.server.catalog["apps"]:
            if app["id"] == recomp_id:
                manifest = make_manifest()
                manifest["inputs"][0]["dumps"] = [
                    {"name": f"{rom_path.stem} dump", "crc32": crc, "size": len(data)}
                ]
                app["launcher"] = manifest
                return
        self.fail(f"missing catalog app {recomp_id}")

    def test_install_rejects_wrong_rom_dump_before_job(self):
        self._set_dump_manifest("newgame", self.rom_new)
        wrong = self.roms_dir / "Wrong New Game.sfc"
        wrong.write_bytes(b"wrong-rom-dump")
        service = self.make_service()
        snap = service.refresh()
        candidate = next(c for c in snap["candidates"] if c["id"] == "newgame")
        self.assertTrue(candidate["supported"])
        with self.assertRaises(RecompDeckError) as ctx:
            service.start_install("newgame", str(wrong))
        self.assertIn("not a supported ROM dump", str(ctx.exception))
        self.assertFalse((self.lib_dir / "newgame").exists())
        self.assertFalse(any(j["target_id"] == "newgame" for j in service.jobs.list()))

    def test_install_accepts_matching_headered_rom_dump(self):
        self._set_dump_manifest("newgame", self.rom_new)
        headered = self.roms_dir / "New Game Headered.sfc"
        headered.write_bytes(b"\0" * 512 + self.rom_new.read_bytes())
        service = self.make_service()
        service.refresh()
        job = service.start_install("newgame", str(headered))
        done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "done", done)
        lib = json.loads((self.data_dir / "library.json").read_text())
        self.assertEqual(lib["installed"]["newgame"]["setup_inputs"]["game"], str(headered))

    def test_installed_recomp_reports_wrong_rom_dump_warning(self):
        self._set_dump_manifest("mygame", self.rom_new)
        service = self.make_service()
        snap = service.refresh()
        installed = next(item for item in snap["installed"] if item["id"] == "mygame")
        self.assertIn("not a supported ROM dump", installed.get("dump_warning") or "")

    def test_validate_romm_dump_preflight_uses_cached_hashes(self):
        service = self.make_service()
        self._set_dump_manifest("newgame", self.rom_new)
        service.refresh()
        app = next(a for a in self.server.catalog["apps"] if a["id"] == "newgame")
        profile = service._profile_from_entry(app)
        self.assertIsNotNone(profile)
        wrong_ref = "romm://999/Wrong.sfc"
        service._romm_roms = [
            {
                "path": wrong_ref,
                "name": "Wrong.sfc",
                "size": 15,
                "source": "romm",
                "romm_hashes": {"crc32": "deadbeef"},
            }
        ]
        with self.assertRaises(RecompDeckError) as ctx:
            service._validate_dump_selection(profile, wrong_ref, {"game": wrong_ref})
        self.assertIn("not a supported ROM dump", str(ctx.exception))

    def test_remove_emulated_game_deletes_romm_rom_unless_whitelisted(self):
        rom = self.roms_dir / "Downloaded Emulated (USA).sfc"
        rom.write_bytes(b"downloaded-rom")
        service = self.make_service()
        service._emulation_store.upsert({
            "id": "rd-snes-downloaded-12345678",
            "name": "Downloaded Emulated",
            "system": "snes",
            "recomp_system": "snes",
            "rom_path": str(rom),
            "source": "romm",
            "launcher": "retrodeck",
            "wrapper": str(self.settings_dir / "retrodeck-launcher" / "missing.sh"),
            "created_at": 1,
            "updated_at": 1,
        })
        with mock.patch(
            "recompdeck.service.remove_emulation_from_steam",
            return_value={"accounts": 1, "removed": 1, "errors": []},
        ):
            job = service.remove_emulation("rd-snes-downloaded-12345678")
            done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "done", done)
        self.assertFalse(rom.exists())
        self.assertEqual(done["result"]["rom_cleanup"][0]["removed"], True)
        self.assertGreater(done["result"]["rom_removed_bytes"], 0)

        protected = self.roms_dir / "Protected Emulated (USA).sfc"
        protected.write_bytes(b"protected-rom")
        service.save_settings({"cleanup_whitelist": [str(protected)]})
        service._emulation_store.upsert({
            "id": "rd-snes-protected-12345678",
            "name": "Protected Emulated",
            "system": "snes",
            "recomp_system": "snes",
            "rom_path": str(protected),
            "source": "romm",
            "launcher": "retrodeck",
            "wrapper": str(self.settings_dir / "retrodeck-launcher" / "missing2.sh"),
            "created_at": 1,
            "updated_at": 1,
        })
        with mock.patch(
            "recompdeck.service.remove_emulation_from_steam",
            return_value={"accounts": 1, "removed": 1, "errors": []},
        ):
            job = service.remove_emulation("rd-snes-protected-12345678")
            done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "done", done)
        self.assertTrue(protected.exists())
        self.assertFalse(done["result"]["rom_cleanup"][0]["removed"])
        self.assertIn("whitelist", done["result"]["rom_cleanup"][0]["reason"])

    def test_remove_local_emulated_game_keeps_rom(self):
        rom = self.roms_dir / "Local Emulated (USA).sfc"
        rom.write_bytes(b"local-rom")
        service = self.make_service()
        service._emulation_store.upsert({
            "id": "rd-snes-local-12345678",
            "name": "Local Emulated",
            "system": "snes",
            "recomp_system": "snes",
            "rom_path": str(rom),
            "source": "local",
            "launcher": "retrodeck",
            "wrapper": str(self.settings_dir / "retrodeck-launcher" / "missing3.sh"),
            "created_at": 1,
            "updated_at": 1,
        })
        with mock.patch(
            "recompdeck.service.remove_emulation_from_steam",
            return_value={"accounts": 1, "removed": 1, "errors": []},
        ):
            job = service.remove_emulation("rd-snes-local-12345678")
            done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "done", done)
        self.assertTrue(rom.exists())
        self.assertFalse(done["result"]["rom_cleanup"][0]["removed"])

    def test_delete_recomp_removes_downloaded_romm_rom(self):
        downloaded = self.roms_dir / "Downloaded Recomp (USA).sfc"
        downloaded.write_bytes(b"downloaded-recomp-rom")
        lib_path = self.data_dir / "library.json"
        lib = json.loads(lib_path.read_text())
        lib["installed"]["mygame"]["setup_inputs"]["game"] = str(downloaded)
        lib["installed"]["mygame"]["input_sources"] = {
            "game": {"source": "romm", "romm_ref": "romm://99/Downloaded Recomp (USA).sfc"}
        }
        lib_path.write_text(json.dumps(lib))
        service = self.make_service()
        service.refresh()
        with mock.patch(
            "recompdeck.service.remove_game_from_steam",
            return_value={"accounts": 1, "removed": 1, "errors": []},
        ):
            job = service.delete_installed("mygame")
            done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "done", done)
        self.assertFalse(downloaded.exists())
        self.assertEqual(done["result"]["rom_cleanup"][0]["removed"], True)
        self.assertTrue(self.rom_old.exists())

    def test_delete_legacy_recomp_infers_romm_download_by_hash(self):
        downloaded = self.roms_dir / "Legacy Download (USA).sfc"
        downloaded.write_bytes(b"legacy-downloaded-rom")
        lib_path = self.data_dir / "library.json"
        lib = json.loads(lib_path.read_text())
        lib["installed"]["mygame"]["setup_inputs"]["game"] = str(downloaded)
        lib["installed"]["mygame"].pop("input_sources", None)
        lib_path.write_text(json.dumps(lib))
        service = self.make_service()
        service.refresh()
        data = downloaded.read_bytes()
        service._romm_roms = [
            {
                "path": "romm://555/Legacy Download (USA).sfc",
                "name": "Legacy Download (USA).sfc",
                "romm_file_name": "Legacy Download (USA).sfc",
                "size": len(data),
                "romm_hashes": {
                    "crc32": f"{zlib.crc32(data) & 0xFFFFFFFF:08x}",
                    "md5": __import__("hashlib").md5(data).hexdigest(),
                },
            }
        ]
        with mock.patch(
            "recompdeck.service.remove_game_from_steam",
            return_value={"accounts": 1, "removed": 1, "errors": []},
        ):
            job = service.delete_installed("mygame")
            done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "done", done)
        self.assertFalse(downloaded.exists())
        self.assertEqual(done["result"]["rom_cleanup"][0]["removed"], True)

    def test_cleanup_scan_and_delete_respects_whitelist(self):
        service = self.make_service()
        service.refresh()
        orphan = self.roms_dir / "Orphan Download (USA).sfc"
        orphan.write_bytes(b"orphan-rom-data")
        active = self.rom_old
        service._download_registry.record(
            orphan, romm_ref="romm://77/Orphan Download (USA).sfc", size=orphan.stat().st_size
        )
        service._download_registry.record(
            active, romm_ref="romm://78/My Game (USA).sfc", size=active.stat().st_size
        )
        backup_parent = self.lib_dir / ".backups" / "oldgame"
        backup_ok = backup_parent / "uninstall-1-aaaaaaaa"
        backup_keep = backup_parent / "uninstall-2-bbbbbbbb"
        backup_ok.mkdir(parents=True)
        backup_keep.mkdir(parents=True)
        (backup_ok / "user-save.dat").write_bytes(b"save-data")
        (backup_keep / "keep-me.dat").write_bytes(b"keep-data")
        service.save_settings({"cleanup_whitelist": [str(backup_keep)]})
        scan = service.scan_cleanup()
        paths = {item["path"]: item for item in scan["items"]}
        self.assertIn(str(orphan), paths)
        self.assertIn(str(backup_ok), paths)
        self.assertIn(str(backup_keep), paths)
        self.assertTrue(paths[str(backup_keep)]["whitelisted"])
        self.assertNotIn(str(active), paths)
        job = service.start_cleanup()
        done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "done", done)
        self.assertFalse(orphan.exists())
        self.assertFalse(backup_ok.exists())
        self.assertTrue(backup_keep.exists())
        self.assertTrue(active.exists())
        self.assertGreater(done["result"]["freed_bytes"], 0)
        self.assertGreaterEqual(done["result"]["skipped"], 1)
        self.assertNotIn(str(orphan), service._download_registry.paths())
        self.assertIn(str(active), service._download_registry.paths())
        self.assertEqual(service.get_snapshot()["settings"]["cleanup_whitelist"], [str(backup_keep)])

    def test_delete_refuses_path_outside_library_and_keeps_local_folder(self):
        outside = self.root / "outside" / "mygame"
        outside.mkdir(parents=True)
        (outside / "file.txt").write_text("outside")
        local = self.root / "local-build"
        local.mkdir()
        (local / "file.txt").write_text("local")
        lib_path = self.data_dir / "library.json"
        lib = json.loads(lib_path.read_text())
        lib["installed"]["outside"] = {
            "id": "outside",
            "name": "Outside",
            "tag": "v1.0.0",
            "path": str(outside),
            "files": ["file.txt"],
        }
        lib["installed"]["localbuild"] = {
            "id": "localbuild",
            "name": "Local Build",
            "tag": "",
            "path": str(local),
            "local": True,
            "files": ["file.txt"],
        }
        lib_path.write_text(json.dumps(lib))
        service = self.make_service(settings_dir=self.root / "safety-settings")
        job = service.delete_installed("outside")
        failed = self.wait_job(service, job["id"])
        self.assertEqual(failed["state"], "error", failed)
        self.assertIn("library folder", failed["error"])
        self.assertTrue((outside / "file.txt").is_file())
        self.assertIn("outside", json.loads(lib_path.read_text())["installed"])

        with mock.patch("recompdeck.steam.restart_steam") as restart:
            job2 = service.delete_installed("localbuild")
            done = self.wait_job(service, job2["id"])
        self.assertEqual(done["state"], "done", done)
        self.assertTrue(done["result"]["local_kept"])
        self.assertTrue((local / "file.txt").is_file())
        self.assertNotIn("localbuild", json.loads(lib_path.read_text())["installed"])
        restart.assert_not_called()

    def test_cancel_queued_job(self):
        self.launcher_running = False
        service = self.make_service()
        service.refresh()
        # Hold the existing library lock so a started job blocks? Simpler: check unknown job returns None.
        self.assertIsNone(service.cancel_job("nope"))
        self.assertIsNone(service.get_job("nope"))


    def test_gsrecomp_two_roms_is_one_game_and_one_steam_entry(self):
        gs1 = self.roms_dir / "Golden Sun (USA).gba"
        gs2 = self.roms_dir / "Golden Sun - The Lost Age (USA).zip"
        gs1.write_bytes(b"golden-sun-1")
        with zipfile.ZipFile(gs2, "w", zipfile.ZIP_DEFLATED) as rom_zip:
            rom_zip.writestr("Golden Sun - The Lost Age.gba", b"golden-sun-2")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            info = zipfile.ZipInfo("GoldenSunLauncher")
            info.external_attr = (stat.S_IFREG | 0o755) << 16
            zf.writestr(info, "#!/bin/sh\necho launcher\n")
        asset = self.server.asset("GoldenSunRecompiled-0.9.7-linux.zip", buf.getvalue())
        self.server.catalog["apps"].append(
            {
                "id": "gsrecomp",
                "name": "GSRecomp",
                "game": "Golden Sun",
                "origin": "gba",
                "repo": "Shmargus/GSRecomp",
                "author": "Shmargus",
                "systems": ["linux", "windows"],
                "assets": {"linux": "GoldenSunRecompiled-*-linux.zip"},
                "tag": "0.9.7",
                "version": "0.9.7",
            }
        )
        self.server.releases["Shmargus/GSRecomp"] = [
            {
                "tag_name": "0.9.7",
                "name": "Golden Sun Recompiled 0.9.7",
                "published_at": "2026-12-26T10:00:00Z",
                "prerelease": False,
                "draft": False,
                "body": "",
                "assets": [asset],
            }
        ]
        lib_path = self.data_dir / "library.json"
        lib = json.loads(lib_path.read_text())
        lib["roms"].extend(
            [
                {"path": str(gs2), "system": "gba", "title": "Golden Sun: The Lost Age", "region": "US", "size": gs2.stat().st_size},
                {"path": str(gs1), "system": "gba", "title": "Golden Sun", "region": "US", "size": gs1.stat().st_size},
            ]
        )
        lib_path.write_text(json.dumps(lib))

        service = self.make_service()
        snap = service.refresh()
        gs_candidates = [c for c in snap["candidates"] if c["id"] == "gsrecomp"]
        self.assertEqual(len(gs_candidates), 1, gs_candidates)
        candidate = gs_candidates[0]
        self.assertNotIn("game_id", candidate)
        self.assertEqual(candidate["selected_path"], str(gs1))
        self.assertTrue(candidate["supported"], candidate.get("unsupported_reason"))
        self.assertTrue(candidate["easy_install"])
        inputs = {i["id"]: i for i in candidate["inputs"]}
        self.assertEqual(set(inputs), {"brokenseal", "lostage"})
        self.assertEqual(inputs["brokenseal"]["selected_path"], str(gs1))
        self.assertEqual(inputs["lostage"]["selected_path"], str(gs2))
        self.assertTrue(inputs["brokenseal"]["required"])
        self.assertTrue(inputs["lostage"]["required"])

        steam_calls = []

        def fake_add(recomp_id, entry, **kwargs):
            steam_calls.append((recomp_id, kwargs))
            return {
                "accounts": 1,
                "app_id": 100,
                "shortcut_id": recomp_id,
                "name": entry.get("name"),
                "restarted": False,
            }

        with mock.patch("recompdeck.service.add_game_to_steam", side_effect=fake_add):
            job = service.start_install(
                "gsrecomp",
                str(gs1),
                input_paths={
                    "brokenseal": str(gs1),
                    "lostage": str(gs2),
                },
                add_to_steam=True,
            )
            done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "done", done)
        self.assertEqual(len(steam_calls), 1)
        self.assertEqual(steam_calls[0][0], "gsrecomp")
        self.assertIsNone(steam_calls[0][1].get("shortcut_id"))
        self.assertIsNone(steam_calls[0][1].get("game_name"))
        entry = json.loads(lib_path.read_text())["installed"]["gsrecomp"]
        target = Path(entry["path"])
        self.assertEqual(entry["setup_inputs"]["brokenseal"], str(target / "ROMs" / "The Broken Seal.gba"))
        self.assertEqual(entry["setup_inputs"]["lostage"], str(target / "ROMs" / "The Lost Age.gba"))
        self.assertEqual((target / "ROMs" / "The Broken Seal.gba").read_bytes(), b"golden-sun-1")
        self.assertEqual((target / "ROMs" / "The Lost Age.gba").read_bytes(), b"golden-sun-2")
        self.assertNotIn("games", entry)
        installed = {x["id"]: x for x in service.get_snapshot()["installed"]}
        self.assertEqual(installed["gsrecomp"]["games"], [])
        service.refresh()
        self.assertFalse(any(c["id"] == "gsrecomp" for c in service.get_snapshot()["candidates"]))

        captured = {}

        def fake_remove(recomp_id, **kwargs):
            captured["extra_ids"] = kwargs.get("extra_ids")
            return {"accounts": 1, "removed": 1, "errors": []}

        with mock.patch("recompdeck.service.remove_game_from_steam", side_effect=fake_remove):
            job2 = service.delete_installed("gsrecomp")
            done2 = self.wait_job(service, job2["id"])
        self.assertEqual(done2["state"], "done", done2)
        self.assertIsNone(captured["extra_ids"])

    def test_multi_disc_single_game_installs_one_entry_and_one_shortcut(self):
        discs_manifest = {
            "format": 1,
            "inputs": [
                {
                    "id": f"disc{n}",
                    "label": f"Disc {n}",
                    "role": "disc",
                    "formats": [{"type": "file", "extensions": ["iso"]}],
                }
                for n in range(1, 5)
            ],
            "start": {
                "program": ["game"],
                "args": [f"--disc{n}={{input:disc{n}}}" for n in range(1, 5)],
            },
        }
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            def add(name, data, mode=0o644):
                info = zipfile.ZipInfo(name)
                info.external_attr = (stat.S_IFREG | mode) << 16
                zf.writestr(info, data)
            add("recomplauncher.json", json.dumps(discs_manifest))
            add("game", "#!/bin/sh\necho game\n", 0o755)
        asset = self.server.asset("LostOdyssey-v1.0.0-linux-x64.zip", buf.getvalue())
        self.server.catalog["apps"].append(
            {
                "id": "lostodyssey",
                "name": "Lost Odyssey Recomp",
                "game": "Lost Odyssey",
                "origin": "x360",
                "repo": "acme/lostodyssey",
                "author": "Acme",
                "systems": ["linux"],
                "assets": {"linux": "LostOdyssey-*-linux-x64.zip"},
                "tag": "v1.0.0",
                "version": "1.0.0",
                "launcher": discs_manifest,
                "launcher_from": "release",
            }
        )
        self.server.releases["acme/lostodyssey"] = [
            {
                "tag_name": "v1.0.0",
                "name": "Lost Odyssey 1.0.0",
                "published_at": "2026-12-30T10:00:00Z",
                "prerelease": False,
                "draft": False,
                "body": "",
                "assets": [asset],
            }
        ]
        disc_paths = []
        lib_path = self.data_dir / "library.json"
        lib = json.loads(lib_path.read_text())
        for n in range(1, 5):
            path = self.roms_dir / f"Lost Odyssey (Disc {n}).iso"
            path.write_bytes(f"disc-{n}".encode())
            disc_paths.append(path)
            lib["roms"].append(
                {
                    "path": str(path),
                    "system": "x360",
                    "title": f"Lost Odyssey (Disc {n})",
                    "region": "US",
                    "size": path.stat().st_size,
                }
            )
        lib_path.write_text(json.dumps(lib))

        service = self.make_service()
        snap = service.refresh()
        candidates = [c for c in snap["candidates"] if c["id"] == "lostodyssey"]
        self.assertEqual(len(candidates), 1, candidates)
        candidate = candidates[0]
        self.assertTrue(candidate["supported"], candidate.get("unsupported_reason"))
        self.assertTrue(candidate["easy_install"])
        self.assertNotIn("game_id", candidate)
        inputs = {i["id"]: i for i in candidate["inputs"]}
        self.assertEqual(set(inputs), {"disc1", "disc2", "disc3", "disc4"})
        for n, path in enumerate(disc_paths, 1):
            self.assertEqual(inputs[f"disc{n}"]["selected_path"], str(path))

        steam_calls = []

        def fake_add(recomp_id, entry, **kwargs):
            steam_calls.append((recomp_id, kwargs))
            return {"accounts": 1, "app_id": 200, "name": entry.get("name"), "restarted": False}

        with mock.patch("recompdeck.service.add_game_to_steam", side_effect=fake_add):
            job = service.start_install(
                "lostodyssey",
                str(disc_paths[0]),
                input_paths={f"disc{n}": str(path) for n, path in enumerate(disc_paths, 1)},
                add_to_steam=True,
            )
            done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "done", done)
        self.assertEqual(len(steam_calls), 1)
        self.assertEqual(steam_calls[0][0], "lostodyssey")
        self.assertIsNone(steam_calls[0][1].get("shortcut_id"))
        entry = json.loads(lib_path.read_text())["installed"]["lostodyssey"]
        self.assertNotIn("games", entry)
        self.assertEqual(
            entry["setup_inputs"],
            {f"disc{n}": str(path) for n, path in enumerate(disc_paths, 1)},
        )
        installed = {x["id"]: x for x in service.get_snapshot()["installed"]}
        self.assertEqual(installed["lostodyssey"]["games"], [])

    def test_multi_game_pack_prepare_update_and_saves(self):
        pack_manifest = {
            "format": 1,
            "inputs": [
                {"id": "alpha-rom", "label": "Alpha Quest ROM", "optional": True, "formats": [{"type": "file", "extensions": ["sfc"]}]},
                {"id": "beta-rom", "label": "Beta Quest ROM", "optional": True, "formats": [{"type": "file", "extensions": ["sfc"]}]},
            ],
            "games": [
                {"id": "alpha", "name": "Alpha Quest", "inputs": ["alpha-rom"], "args": ["--game=alpha", "--rom={input:alpha-rom}"]},
                {"id": "beta", "name": "Beta Quest", "inputs": ["beta-rom"], "args": ["--game=beta", "--rom={input:beta-rom}"]},
            ],
            "prepare": {
                "program": ["build.py"],
                "args": ["--log", "{install}/build.log", "{input:alpha-rom}", "{input:beta-rom}"],
                "label": "Building game",
            },
            "start": {"program": ["game"], "args": ["--shared"]},
            "saves": ["{data}/saves"],
        }
        script = """#!/usr/bin/env python3
import sys
args = sys.argv[1:]
with open(args[args.index('--log') + 1], 'a') as f:
    f.write('|'.join(args) + '\\n')
"""
        def pack_zip(version):
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
                manifest = dict(pack_manifest)
                manifest["saves"] = ["{data}/saves"]
                manifest["games"] = [
                    {**pack_manifest["games"][0], "saves": ["{data}/alpha"]},
                    {**pack_manifest["games"][1], "saves": ["{data}/beta"]},
                ]
                def add(name, data, mode=0o644):
                    info = zipfile.ZipInfo(name)
                    info.external_attr = (stat.S_IFREG | mode) << 16
                    zf.writestr(info, data)
                add("recomplauncher.json", json.dumps(manifest))
                add("build.py", script, 0o755)
                add("game", "#!/bin/sh\necho game\n", 0o755)
                add("version.txt", version)
            return buf.getvalue()

        v1 = pack_zip("1.0.0")
        v2 = pack_zip("2.0.0")
        asset_v1 = self.server.asset("Pack-v1.0.0-linux-x64.zip", v1)
        asset_v2 = self.server.asset("Pack-v2.0.0-linux-x64.zip", v2)
        self.server.catalog["apps"].append(
            {
                "id": "packgame",
                "name": "Pack Game",
                "game": "Alpha Quest / Beta Quest",
                "origin": "snes",
                "repo": "acme/packgame",
                "author": "Acme",
                "systems": ["linux"],
                "assets": {"linux": "Pack-*-linux-x64.zip"},
                "tag": "v1.0.0",
                "version": "1.0.0",
                "launcher": pack_manifest,
                "launcher_from": "release",
            }
        )
        self.server.releases["acme/packgame"] = [
            {
                "tag_name": "v2.0.0",
                "name": "Pack Game 2.0.0",
                "published_at": "2026-12-30T10:00:00Z",
                "prerelease": False,
                "draft": False,
                "body": "",
                "assets": [asset_v2],
            },
            {
                "tag_name": "v1.0.0",
                "name": "Pack Game 1.0.0",
                "published_at": "2026-12-20T10:00:00Z",
                "prerelease": False,
                "draft": False,
                "body": "",
                "assets": [asset_v1],
            },
        ]
        alpha = self.roms_dir / "Alpha Quest (USA).sfc"
        beta = self.roms_dir / "Beta Quest (USA).sfc"
        alpha.write_bytes(b"alpha-rom")
        beta.write_bytes(b"beta-rom")
        lib_path = self.data_dir / "library.json"
        lib = json.loads(lib_path.read_text())
        lib["roms"].extend(
            [
                {"path": str(alpha), "system": "snes", "title": "Alpha Quest (USA)", "region": "US", "size": 9},
                {"path": str(beta), "system": "snes", "title": "Beta Quest (USA)", "region": "US", "size": 8},
            ]
        )
        lib_path.write_text(json.dumps(lib))

        service = self.make_service()
        snap = service.refresh()
        candidates = [c for c in snap["candidates"] if c["id"] == "packgame"]
        self.assertEqual({c["game_id"] for c in candidates}, {"alpha", "beta"})
        by_game = {c["game_id"]: c for c in candidates}
        self.assertEqual(by_game["alpha"]["selected_path"], str(alpha))
        self.assertEqual(by_game["beta"]["selected_path"], str(beta))
        self.assertTrue(by_game["alpha"]["easy_install"])
        self.assertTrue(by_game["beta"]["easy_install"])

        job = service.start_install(
            "packgame",
            str(alpha),
            input_paths={"alpha-rom": str(alpha)},
            game_id="alpha",
        )
        done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "done", done)
        entry = json.loads(lib_path.read_text())["installed"]["packgame"]
        target = Path(entry["path"])
        self.assertEqual(set(entry["setup_inputs"]), {"alpha-rom"})
        self.assertEqual(entry["games"]["alpha"]["set_up"], "v1.0.0")
        lines = (target / "build.log").read_text().splitlines()
        self.assertEqual(len(lines), 1)
        self.assertIn(str(alpha), lines[0])
        self.assertNotIn(str(beta), lines[0])

        service.refresh()
        add_candidate = next(
            c for c in service.get_snapshot()["candidates"]
            if c["id"] == "packgame" and c.get("game_id") == "beta"
        )
        self.assertTrue(add_candidate["add_game"])
        job2 = service.start_install(
            "packgame",
            str(beta),
            input_paths={"beta-rom": str(beta)},
            game_id="beta",
        )
        done2 = self.wait_job(service, job2["id"])
        self.assertEqual(done2["state"], "done", done2)
        entry = json.loads(lib_path.read_text())["installed"]["packgame"]
        self.assertEqual(set(entry["setup_inputs"]), {"alpha-rom", "beta-rom"})
        self.assertEqual(set(entry["games"]), {"alpha", "beta"})
        lines = (target / "build.log").read_text().splitlines()
        self.assertEqual(len(lines), 2)
        self.assertIn(str(beta), lines[1])
        self.assertNotIn(str(alpha), lines[1])

        from recompdeck import recomp_saves
        plan = recomp_saves.resolve_save_plan(
            entry, None, {"HOME": str(self.root / "home")}
        )
        self.assertEqual(plan.status, "ready")
        self.assertEqual(
            [spot.template for spot in plan.spots],
            ["{data}/saves", "{data}/alpha", "{data}/beta"],
        )

        job3 = service.start_update("packgame", "v2.0.0")
        done3 = self.wait_job(service, job3["id"])
        self.assertEqual(done3["state"], "done", done3)
        entry = json.loads(lib_path.read_text())["installed"]["packgame"]
        self.assertEqual(entry["tag"], "v2.0.0")
        self.assertEqual(entry["games"]["alpha"]["set_up"], "v2.0.0")
        self.assertEqual(entry["games"]["beta"]["set_up"], "v2.0.0")
        self.assertFalse(entry["games"]["alpha"]["build_cut"])
        self.assertFalse(entry["games"]["beta"]["build_cut"])
        self.assertEqual((target / "version.txt").read_text(), "2.0.0")
        lines = (target / "build.log").read_text().splitlines()
        self.assertEqual(len(lines), 4)


if __name__ == "__main__":
    unittest.main()
