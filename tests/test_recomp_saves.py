import hashlib
import json
import os
import signal
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from recompdeck import checksums, recomp_saves
from recompdeck.errors import SaveSyncError
from recompdeck.service import RecompService
from tests.fake_romm import FakeRommServer, make_romm_library


class RecompSaveResolverTests(unittest.TestCase):
    def test_release_manifest_saves_placeholders_and_precedence(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            install = root / "library" / "demo"
            install.mkdir(parents=True)
            entry = {
                "id": "demo",
                "name": "Demo",
                "path": str(install),
                "tag": "v1",
                "mode": "easy",
                "release_file": {
                    "format": 1,
                    "saves": [
                        "{data}/saves",
                        "{local}/Demo/*.sav",
                        "{config}/Demo/settings.json",
                        "{install}/notes.txt",
                    ],
                },
                "save_place": str(root / "ignored-player"),
            }
            catalog = {"launcher": {"saves": ["{install}/catalog-save"]}}
            env = {
                "HOME": str(root / "home"),
                "XDG_DATA_HOME": str(root / "xdg-data"),
                "XDG_CONFIG_HOME": str(root / "xdg-config"),
            }
            plan = recomp_saves.resolve_save_plan(entry, catalog, env)
            self.assertEqual(plan.status, "ready")
            self.assertEqual(plan.source, "developer")
            self.assertEqual(
                [spot.template for spot in plan.spots],
                entry["release_file"]["saves"],
            )
            self.assertEqual(plan.spots[0].path, install / "recompdata" / "saves")
            self.assertEqual(plan.spots[0].kind, "folder")
            self.assertEqual(plan.spots[1].path, root / "xdg-data" / "Demo" / "*.sav")
            self.assertEqual(plan.spots[1].kind, "pattern")
            self.assertEqual(plan.spots[2].path, root / "xdg-config" / "Demo" / "settings.json")
            self.assertEqual(plan.spots[2].kind, "file")
            self.assertEqual(plan.spots[3].path, install / "notes.txt")

    def test_catalog_player_override_and_unsupported_cases(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            install = root / "demo"
            install.mkdir()
            base = {"id": "demo", "name": "Demo", "path": str(install), "tag": "v1"}
            env = {"HOME": str(root / "home")}

            plan = recomp_saves.resolve_save_plan(
                base, {"launcher": {"saves": ["{data}/cat-save"]}}, env
            )
            self.assertEqual(plan.status, "ready")
            self.assertEqual(plan.source, "catalog")
            self.assertEqual(plan.spots[0].template, "{data}/cat-save")

            player = {
                **base,
                "save_place": "{home}/mine",
                "more_save_places": ["{home}/mine", "{config}/other"],
            }
            plan = recomp_saves.resolve_save_plan(player, None, env)
            self.assertEqual(plan.status, "ready")
            self.assertEqual(plan.source, "player")
            self.assertEqual(
                [spot.template for spot in plan.spots],
                ["{home}/mine", "{config}/other"],
            )

            # Override only applies to a single named place and Own setup.
            catalog = {"launcher": {"saves": ["{data}/named"]}}
            easy = {**base, "mode": "easy", "save_override": "{home}/override"}
            plan = recomp_saves.resolve_save_plan(easy, catalog, env)
            self.assertEqual(plan.spots[0].template, "{data}/named")
            own = {**base, "mode": "own", "save_override": "{home}/override"}
            plan = recomp_saves.resolve_save_plan(own, catalog, env)
            self.assertEqual(plan.spots[0].template, "{home}/override")
            self.assertEqual(plan.spots[0].source, "player")

            unknown = recomp_saves.resolve_save_plan(base, None, env)
            self.assertEqual(unknown.status, "unknown")
            self.assertIn("doesn't know", unknown.reason or "")

            proton = {**base, "proton": True}
            self.assertEqual(recomp_saves.resolve_save_plan(proton, None, env).status, "unsupported")
            multi = {
                **base,
                "release_file": {
                    "format": 1,
                    "saves": ["{data}/saves"],
                    "games": [{"id": "one", "saves": ["{data}/one"]}],
                },
            }
            multi_plan = recomp_saves.resolve_save_plan(multi, None, env)
            self.assertEqual(multi_plan.status, "ready")
            self.assertEqual(multi_plan.source, "developer")
            self.assertEqual(
                [spot.template for spot in multi_plan.spots],
                ["{data}/saves", "{data}/one"],
            )


class RecompSnapshotTests(unittest.TestCase):
    def _plan(self, root, template="{data}/saves"):
        install = root / "game"
        install.mkdir(parents=True, exist_ok=True)
        entry = {
            "id": "demo",
            "name": "Demo",
            "path": str(install),
            "tag": "v1",
            "release_file": {"format": 1, "saves": [template]},
        }
        plan = recomp_saves.resolve_save_plan(
            entry, None, {"HOME": str(root / "home")}
        )
        self.assertEqual(plan.status, "ready")
        return entry, plan, install

    def test_snapshot_filters_cache_and_roundtrips_with_backup(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            entry, plan, install = self._plan(root, "{data}/saves")
            saves = install / "recompdata" / "saves"
            (saves / "sub").mkdir(parents=True)
            (saves / "slot.sav").write_bytes(b"slot-one")
            (saves / "sub" / "config.json").write_text("{}", encoding="utf-8")
            (saves / "cache").mkdir()
            (saves / "cache" / "ignored.sav").write_bytes(b"cache")
            (saves / "debug.log").write_text("log", encoding="utf-8")
            (saves / "archive.zip").write_bytes(b"zip")
            outside = root / "outside.sav"
            outside.write_bytes(b"outside")
            (saves / "link.sav").symlink_to(outside)
            (install / "recompdata" / "options.json").write_text('{"v":1}', encoding="utf-8")
            entry["release_file"]["saves"] = ["{data}/saves", "{data}/options.json"]
            plan = recomp_saves.resolve_save_plan(entry, None, {"HOME": str(root / "home")})
            files = recomp_saves.scan_save_files(plan, entry, {"HOME": str(root / "home")})
            rels = {(item["spot"], item["rel"]) for item in files}
            self.assertEqual(
                rels,
                {(0, "slot.sav"), (0, "sub/config.json"), (1, "options.json")},
            )

            snapshot = root / "snapshot.zip"
            result = recomp_saves.create_snapshot(
                "demo", plan, entry, snapshot, {"HOME": str(root / "home")}
            )
            self.assertEqual(result["file_count"], 3)
            manifest = recomp_saves.read_snapshot_manifest(snapshot)
            self.assertEqual(manifest["game"], "demo")
            self.assertEqual(manifest["spots"], plan.spots and [s.template for s in plan.spots])
            with zipfile.ZipFile(snapshot) as archive:
                self.assertIn("rlsave.json", archive.namelist())
                self.assertIn("0/slot.sav", archive.namelist())
                self.assertNotIn("0/cache/ignored.sav", archive.namelist())
                self.assertNotIn("0/link.sav", archive.namelist())

            # Change local files, then restore: different files are backed up first.
            (saves / "slot.sav").write_bytes(b"slot-two")
            (saves / "extra.sav").write_bytes(b"extra")
            runtime = root / "runtime"
            restored = recomp_saves.restore_snapshot(
                snapshot, plan, runtime, "demo", env={"HOME": str(root / "home")}
            )
            self.assertGreaterEqual(restored["restored"], 1)
            self.assertGreaterEqual(restored["backed_up"], 1)
            self.assertEqual((saves / "slot.sav").read_bytes(), b"slot-one")
            self.assertEqual((saves / "extra.sav").read_bytes(), b"extra")
            backup = Path(restored["backup_dir"]) / "0" / "slot.sav"
            self.assertEqual(backup.read_bytes(), b"slot-two")
            again = recomp_saves.restore_snapshot(
                snapshot, plan, runtime, "demo", env={"HOME": str(root / "home")}
            )
            self.assertEqual(again["restored"], 0)
            self.assertEqual(again["unchanged"], 3)

    def test_snapshot_rejects_traversal_extra_files_and_wrong_spots(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            entry, plan, install = self._plan(root)
            saves = install / "recompdata" / "saves"
            saves.mkdir(parents=True)
            (saves / "slot.sav").write_bytes(b"one")
            snapshot = root / "snapshot.zip"
            recomp_saves.create_snapshot("demo", plan, entry, snapshot, {"HOME": str(root / "home")})
            manifest = recomp_saves.read_snapshot_manifest(snapshot)
            manifest["files"][0]["rel"] = "../outside.sav"
            manifest["hash"] = recomp_saves.snapshot_hash(manifest["files"])
            bad = root / "bad.zip"
            with zipfile.ZipFile(bad, "w") as archive:
                archive.writestr("rlsave.json", json.dumps(manifest))
                archive.writestr("0/../outside.sav", b"bad")
            with self.assertRaises(SaveSyncError):
                recomp_saves.read_snapshot_manifest(bad)

            extra = root / "extra.zip"
            with zipfile.ZipFile(snapshot) as src, zipfile.ZipFile(extra, "w") as dst:
                for name in src.namelist():
                    dst.writestr(name, src.read(name))
                dst.writestr("0/evil.sh", b"evil")
            with self.assertRaises(SaveSyncError):
                recomp_saves.restore_snapshot(
                    extra, plan, root / "runtime", "demo", env={"HOME": str(root / "home")}
                )

            other_entry, other_plan, _ = self._plan(root / "other", "{data}/a")
            other_plan.spots.append(
                recomp_saves.ResolvedSpot(
                    template="{data}/b",
                    source="developer",
                    path=install / "recompdata" / "b",
                    kind="folder",
                )
            )
            with self.assertRaises(SaveSyncError):
                recomp_saves.restore_snapshot(
                    snapshot, other_plan, root / "runtime", "demo", env={"HOME": str(root / "home")}
                )

    def test_marker_and_recomp_save_namespace(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            marker = root / "playing" / "demo"
            marker.parent.mkdir()
            marker.write_text(str(os.getpid()), encoding="utf-8")
            self.assertTrue(recomp_saves.marker_alive(marker))
            marker.write_text("999999999", encoding="utf-8")
            self.assertFalse(recomp_saves.marker_alive(marker))
            marker.write_text("", encoding="utf-8")
            self.assertTrue(recomp_saves.marker_alive(marker))
            self.assertTrue(
                recomp_saves.is_recomp_save(
                    {"emulator": recomp_saves.RECOMP_SAVE_EMULATOR, "slot": "x"}
                )
            )
            self.assertTrue(
                recomp_saves.is_recomp_save(
                    {"emulator": "other", "slot": recomp_saves.slot_for("demo")}
                )
            )
            self.assertFalse(
                recomp_saves.is_recomp_save({"emulator": "recompdeck", "slot": "recompdeck"})
            )


class RecompSaveServiceTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.root = Path(self.td.name)
        self.home = self.root / "home"
        self.home.mkdir()
        self.settings_dir = self.root / "settings"
        self.runtime_dir = self.root / "runtime"
        self.data_dir = self.root / "data"
        self.data_dir.mkdir()
        self.lib_dir = self.root / "library"
        self.lib_dir.mkdir()
        self.rom_dirs = self.root / "roms"
        self.rom_dirs.mkdir()
        self.install = self.lib_dir / "demo"
        self.install.mkdir()
        (self.install / "recompdata" / "saves").mkdir(parents=True)
        self.save_file = self.install / "recompdata" / "saves" / "slot.sav"
        self.save_file.write_bytes(b"local-one")
        self.rom_file = self.rom_dirs / "snes" / "New Game (USA).sfc"
        self.rom_file.parent.mkdir(parents=True)
        self.rom_file.write_bytes(b"rom-data-new")
        self.entry = {
            "id": "demo",
            "name": "Demo Recomp",
            "path": str(self.install),
            "repo": "acme/demo",
            "tag": "v1",
            "version": "1.0",
            "files": ["demo.bin"],
            "played_secs": 72,
            "setup_inputs": {"game": str(self.rom_file)},
            "release_file": {"format": 1, "saves": ["{data}/saves"]},
            "cloud": None,
            "save_place": None,
        }
        self.library = {
            "format": 4,
            "installed": {"demo": self.entry},
            "settings": {
                "library_dir": str(self.lib_dir),
                "rom_dirs": [str(self.rom_dirs)],
                "setup_done": True,
            },
            "roms": [
                {
                    "path": str(self.rom_file),
                    "system": "snes",
                    "title": "New Game (USA)",
                    "name": "New Game (USA).sfc",
                    "region": "US",
                    "size": self.rom_file.stat().st_size,
                }
            ],
        }
        (self.data_dir / "library.json").write_text(json.dumps(self.library))
        self.romm_server = FakeRommServer()
        self.addCleanup(self.romm_server.close)
        make_romm_library(self.romm_server)
        self.service = self.make_service()
        self.service.save_settings({"romm_url": self.romm_server.base_url})
        self.service.romm_sign_in_password("alice", "secret", self.romm_server.base_url)
        self.service.refresh()
        self.assertEqual(self.service._recomp_romm_id("demo", self.entry), 10)

    def make_service(self):
        env = {
            "HOME": str(self.home),
            "PATH": os.environ.get("PATH", ""),
            "RECOMPDECK_DATA_DIR": str(self.data_dir),
            "XDG_CONFIG_HOME": str(self.home / ".config"),
            "XDG_DATA_HOME": str(self.home / ".local" / "share"),
        }
        service = RecompService(
            settings_dir=self.settings_dir,
            runtime_dir=self.runtime_dir,
            api_base="http://127.0.0.1:9",
            github_api="http://127.0.0.1:9",
            launcher_running_check=lambda: False,
            env=env,
        )
        self.addCleanup(service.close)
        return service

    def wait_job(self, job_id, timeout=20):
        deadline = time.time() + timeout
        while time.time() < deadline:
            job = self.service.jobs.get(job_id, include_log=True)
            if job and job["state"] in ("done", "error", "cancelled"):
                return job
            time.sleep(0.05)
        self.fail(f"job {job_id} did not finish: {self.service.jobs.get(job_id)}")

    def test_get_manual_upload_download_and_state(self):
        info = self.service.get_recomp_saves("demo")
        self.assertEqual(info["save_status"], "ready")
        self.assertEqual(info["file_count"], 1)
        self.assertEqual(info["total_size"], len(b"local-one"))
        self.assertTrue(info["romm_matched"])
        self.assertEqual(info["romm_id"], 10)
        self.assertTrue(info["auto_sync"])
        self.assertEqual(info["remote"], [])
        overview = self.service.get_snapshot()["recomp_saves"]
        self.assertEqual(overview[0]["recomp_id"], "demo")
        self.assertEqual(overview[0]["save_status"], "ready")
        self.assertEqual(overview[0]["sync_status"], "not_synced")

        job = self.service.start_recomp_save_upload("demo")
        done = self.wait_job(job["id"])
        self.assertEqual(done["state"], "done", done)
        record = self.romm_server.save_uploads[-1]
        self.assertEqual(record["rom_id"], 10)
        self.assertEqual(record["emulator"], recomp_saves.RECOMP_SAVE_EMULATOR)
        self.assertEqual(record["slot"], recomp_saves.slot_for("demo"))
        self.assertTrue(record["file_name"].endswith(".zip"))
        info = self.service.get_recomp_saves("demo")
        self.assertEqual(len(info["remote"]), 1)
        save_id = info["remote"][0]["id"]
        self.assertEqual(info["sync"]["status"], "synced")
        self.assertEqual(info["sync"]["last_save_id"], save_id)

        self.save_file.write_bytes(b"local-changed")
        job = self.service.start_recomp_save_download("demo", save_id)
        done = self.wait_job(job["id"])
        self.assertEqual(done["state"], "done", done)
        self.assertEqual(self.save_file.read_bytes(), b"local-one")
        backup_dir = Path(done["result"]["backup_dir"])
        self.assertTrue((backup_dir / "0" / "slot.sav").is_file())
        self.assertEqual((backup_dir / "0" / "slot.sav").read_bytes(), b"local-changed")

        # RetroDECK save listings must not show recomp snapshots.
        self.romm_server.add_save(
            500,
            rom_id=10,
            file_name="Emulator.srm",
            data=b"emu",
            emulator="recompdeck",
            slot="recompdeck",
        )
        self.romm_server.add_save(
            501,
            rom_id=10,
            file_name="recompdeck-demo.zip",
            data=b"zip",
            emulator=recomp_saves.RECOMP_SAVE_EMULATOR,
            slot=recomp_saves.slot_for("demo"),
        )
        listed = self.service.get_recomp_saves("demo")["remote"]
        self.assertIn(501, [item["id"] for item in listed])
        self.assertNotIn(500, [item["id"] for item in listed])

    def test_manual_errors_no_match_running_and_unsupported(self):
        # Unknown location gives a clear synchronous error.
        self.entry["release_file"] = {"format": 1}
        (self.data_dir / "library.json").write_text(json.dumps(self.library))
        with self.assertRaises(SaveSyncError):
            self.service.start_recomp_save_upload("demo")
        # Game running blocks upload.
        (self.data_dir / "library.json").write_text(
            json.dumps({**self.library, "installed": {"demo": {**self.entry, "release_file": {"format": 1, "saves": ["{data}/saves"]}}}})
        )
        marker = self.data_dir / "playing" / "demo"
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(str(os.getpid()), encoding="utf-8")
        with self.assertRaises(SaveSyncError):
            self.service.start_recomp_save_upload("demo")
        marker.unlink()

    def test_watcher_auto_upload_after_exit_and_skips_unchanged(self):
        self.service._prestart_sync = lambda recomp_id, marker: {"skipped": "test"}
        marker = self.data_dir / "playing" / "demo"
        marker.parent.mkdir(parents=True, exist_ok=True)
        # First tick initializes the watcher without pre-start work.
        self.service._watch_tick()
        self.assertFalse(self.service._recomp_state_copy("demo").get("running"))
        marker.write_text(str(os.getpid()), encoding="utf-8")
        self.service._watch_tick()
        self.assertTrue(self.service._recomp_state_copy("demo").get("running"))
        marker.unlink()
        self.service._watch_tick()
        deadline = time.time() + 10
        uploads = []
        while time.time() < deadline:
            uploads = list(self.romm_server.save_uploads)
            if uploads:
                break
            time.sleep(0.05)
        self.assertEqual(len(uploads), 1)
        # Wait for state persistence after the queued upload completes.
        deadline = time.time() + 5
        while time.time() < deadline:
            state = self.service._recomp_state_copy("demo")
            if state.get("status") == "synced":
                break
            time.sleep(0.05)
        self.assertEqual(self.service._recomp_state_copy("demo").get("status"), "synced")
        # Playing again without changing saves must not create another upload.
        marker.write_text(str(os.getpid()), encoding="utf-8")
        self.service._watch_tick()
        marker.unlink()
        self.service._watch_tick()
        time.sleep(0.5)
        self.assertEqual(len(self.romm_server.save_uploads), 1)
        self.assertTrue(self.service._recomp_state_copy("demo").get("status") == "synced")

    def _remote_snapshot(self, content: bytes) -> Path:
        other = self.root / "remote-game"
        (other / "recompdata" / "saves").mkdir(parents=True, exist_ok=True)
        (other / "recompdata" / "saves" / "slot.sav").write_bytes(content)
        other_entry = {
            "id": "demo",
            "name": "Demo",
            "path": str(other),
            "tag": "v1",
            "release_file": {"format": 1, "saves": ["{data}/saves"]},
        }
        env = {"HOME": str(self.home)}
        plan = recomp_saves.resolve_save_plan(other_entry, None, env)
        snapshot = self.root / f"remote-{len(content)}.zip"
        recomp_saves.create_snapshot("demo", plan, other_entry, snapshot, env)
        return snapshot

    def test_prestart_downloads_newer_snapshot_before_resuming(self):
        env = {"HOME": str(self.home)}
        current = recomp_saves.build_save_set(
            recomp_saves.resolve_save_plan(self.entry, None, env), self.entry, env
        )
        self.service._update_recomp_save_state(
            "demo", last_hash=current["hash"], last_save_id=100, status="synced", running=False
        )
        remote_zip = self._remote_snapshot(b"remote-newer")
        data = remote_zip.read_bytes()
        self.romm_server.add_save(
            101,
            rom_id=10,
            file_name="recompdeck-demo.zip",
            data=data,
            emulator=recomp_saves.RECOMP_SAVE_EMULATOR,
            slot=recomp_saves.slot_for("demo"),
            updated_at="2026-01-04T00:00:00+00:00",
        )
        marker = self.data_dir / "playing" / "demo"
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text("4242", encoding="utf-8")
        signals = []
        with mock.patch.object(self.service, "_find_game_process_group", return_value=4242), \
             mock.patch.object(
                 self.service,
                 "_signal_process_group",
                 side_effect=lambda pgid, sig: signals.append((pgid, sig)) or True,
             ):
            result = self.service._prestart_sync("demo", marker)
        self.assertEqual(result.get("save_id"), 101, result)
        self.assertEqual(self.save_file.read_bytes(), b"remote-newer")
        state = self.service._recomp_state_copy("demo")
        self.assertEqual(state.get("last_save_id"), 101)
        self.assertEqual(state.get("status"), "synced")
        self.assertEqual([sig for _, sig in signals], [signal.SIGSTOP, signal.SIGCONT])

        # With unsynced local changes the automatic download is skipped and local is kept.
        self.save_file.write_bytes(b"local-dirty")
        signals.clear()
        with mock.patch.object(self.service, "_find_game_process_group", return_value=4242), \
             mock.patch.object(
                 self.service,
                 "_signal_process_group",
                 side_effect=lambda pgid, sig: signals.append((pgid, sig)) or True,
             ):
            result = self.service._prestart_sync("demo", marker)
        self.assertEqual(result.get("skipped"), "unsynced local save")
        self.assertEqual(self.save_file.read_bytes(), b"local-dirty")
        self.assertEqual([sig for _, sig in signals], [signal.SIGSTOP, signal.SIGCONT])


if __name__ == "__main__":
    unittest.main()
