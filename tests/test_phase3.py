import hashlib
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from recompdeck import checksums, romm, saves
from recompdeck.candidates import find_candidates
from recompdeck.errors import (
    RecompDeckError,
    RommAuthError,
    RommError,
    SaveSyncError,
)
from recompdeck.service import RecompService
from tests.fake_romm import FakeRommServer, make_romm_library
from tests.test_retrodeck import (
    make_fake_flatpak,
    make_retrodeck_tree,
    make_steam_root,
    shortcut_entries,
)


class ClientSavesFirmwareTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.root = Path(self.td.name)
        self.server = FakeRommServer()
        self.addCleanup(self.server.close)
        make_romm_library(self.server)
        self.token = self.server.add_token("tok-saves")
        self.client = romm.RommClient(
            self.server.base_url,
            token=self.token,
            token_origin=romm.origin if hasattr(romm, "origin") else romm.romm_origin(self.server.base_url),
        )

    def test_list_download_upload_saves_and_multipart_fields(self):
        self.server.add_save(
            101,
            rom_id=10,
            file_name="New Game (USA).srm",
            data=b"server-save",
            updated_at="2026-01-03T00:00:00+00:00",
        )
        self.server.add_save(
            100,
            rom_id=10,
            file_name="New Game (USA) (old).srm",
            data=b"old-server-save",
            updated_at="2026-01-02T00:00:00+00:00",
        )
        listed = self.client.list_saves(10)
        self.assertEqual({item["id"] for item in listed}, {100, 101})
        self.assertEqual(self.client.list_saves(11), [])
        target = self.root / "downloaded.srm"
        count = self.client.download_save_content(101, target)
        self.assertEqual(count, len(b"server-save"))
        self.assertEqual(target.read_bytes(), b"server-save")

        local = self.root / 'My "Save".srm'
        local.write_bytes(b"local-save-data")
        uploaded = self.client.upload_save(
            10,
            local,
            emulator="recompdeck",
            slot="recompdeck",
            autocleanup=True,
            autocleanup_limit=5,
            content_hash=hashlib.md5(b"local-save-data").hexdigest(),
        )
        self.assertEqual(uploaded["file_size_bytes"], len(b"local-save-data"))
        self.assertEqual(uploaded["content_hash"], hashlib.md5(b"local-save-data").hexdigest())
        upload_record = self.server.save_uploads[-1]
        self.assertEqual(upload_record["rom_id"], 10)
        self.assertEqual(upload_record["emulator"], "recompdeck")
        self.assertEqual(upload_record["slot"], "recompdeck")
        self.assertEqual(upload_record["query"]["autocleanup"], ["true"])
        self.assertEqual(upload_record["query"]["autocleanup_limit"], ["5"])
        self.assertNotIn('"', upload_record["file_name"])
        self.assertNotIn("/", upload_record["file_name"])
        # Same bytes in the same slot deduplicate to the existing server save.
        again = self.client.upload_save(10, local, slot="recompdeck", content_hash=hashlib.md5(b"local-save-data").hexdigest())
        self.assertEqual(again["id"], uploaded["id"])
        # Different bytes create a new backup version.
        local.write_bytes(b"newer-local-save")
        newer = self.client.upload_save(10, local, slot="recompdeck")
        self.assertNotEqual(newer["id"], uploaded["id"])
        self.assertIn("(v", newer["file_name"])
        self.assertEqual(len([s for s in self.server.saves if s["rom_id"] == 10]), 4)

        self.server.tokens.pop(self.token)
        with self.assertRaises(RommAuthError):
            self.client.list_saves(10)
        with self.assertRaises(RommAuthError):
            self.client.upload_save(10, local, slot="recompdeck")
        with self.assertRaises(RommAuthError):
            self.client.download_save_content(101, self.root / "nope.srm")

    def test_upload_missing_file_and_size_and_http_errors(self):
        with self.assertRaises(RommError):
            self.client.upload_save(10, self.root / "missing.srm")
        self.server.content_status[10] = 500
        self.server.add_save(50, rom_id=10, file_name="A.srm", data=b"abc")
        self.server.save_contents.pop(50)
        with self.assertRaises(Exception):
            self.client.download_save_content(50, self.root / "x.srm")

    def test_list_firmware_and_download(self):
        p1 = self.server.platforms[0]
        self.server.add_platform(2, "PlayStation", "psx", "psx")
        self.server.add_firmware(7, platform_id=1, file_name="bios.bin", data=b"firmware-data")
        self.server.add_firmware(8, platform_id=1, file_name="gone.bin", data=None)
        self.server.add_firmware(
            9,
            platform_id=2,
            file_name="scph5501.bin",
            data=b"psx-bios",
            platform_id_override=2,
        )
        # Force the row's platform_id mismatch case to test owner lookup by id.
        rows = self.client.list_firmware()
        ids = {row["id"] for row in rows}
        self.assertEqual(ids, {7, 8, 9} - {8})
        bios = next(row for row in rows if row["id"] == 7)
        self.assertEqual(bios["platform_slug"], "snes")
        self.assertEqual(bios["platform_fs_slug"], "snes")
        self.assertEqual(bios["platform_name"], "Super Nintendo")
        target = self.root / "bios.bin"
        count = self.client.download_firmware(7, "bios.bin", target)
        self.assertEqual(count, len(b"firmware-data"))
        self.assertEqual(target.read_bytes(), b"firmware-data")
        with self.assertRaises(RommError):
            self.client.download_firmware(999, "x.bin", self.root / "x.bin")
        self.server.tokens.clear()
        with self.assertRaises(RommAuthError):
            self.client.list_firmware()


class ServiceSaveFirmwareTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.root = Path(self.td.name)
        self.home = self.root / "home"
        self.home.mkdir()
        self.bin_dir = self.root / "bin"
        self.flatpak = make_fake_flatpak(self.bin_dir)
        self.steam_root = make_steam_root(self.root)
        self.settings_dir = self.root / "plugin-settings"
        self.runtime_dir = self.root / "plugin-runtime"
        self.data_dir = self.root / "data"
        self.data_dir.mkdir()
        self.tree = make_retrodeck_tree(self.home)
        self.romm_server = FakeRommServer()
        self.addCleanup(self.romm_server.close)
        make_romm_library(self.romm_server)

    def make_service(self):
        env = dict(os.environ)
        env.update(
            {
                "HOME": str(self.home),
                "PATH": f"{self.bin_dir}{os.pathsep}{os.environ.get('PATH', '')}",
                "RECOMPDECK_STEAM_DIR": str(self.steam_root),
                "RECOMPDECK_DATA_DIR": str(self.data_dir),
            }
        )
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

    def signed_in(self):
        service = self.make_service()
        service.save_settings({"romm_url": self.romm_server.base_url})
        service.romm_sign_in_password("alice", "secret", self.romm_server.base_url)
        service.refresh()
        return service

    def wait_job(self, service, job_id, timeout=20):
        deadline = time.time() + timeout
        while time.time() < deadline:
            job = service.jobs.get(job_id, include_log=True)
            if job and job["state"] in ("done", "error", "cancelled"):
                return job
            time.sleep(0.05)
        self.fail(f"job {job_id} did not finish: {service.jobs.get(job_id)}")

    def write_rom(self, name: str = "New Game (USA).sfc", system: str = "snes", data: bytes = b"rom-data-new"):
        folder = self.tree["roms"] / system
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / name
        path.write_bytes(data)
        return path

    def write_save(self, name: str, data: bytes, system: str = "snes"):
        folder = self.tree["home"] / "saves" / system
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / name
        path.write_bytes(data)
        return path

    def test_manual_saves_list_upload_download_backup_conflict_and_hash(self):
        self.write_rom()
        local_save = self.write_save("New Game (USA).srm", b"local-save-1")
        self.romm_server.add_save(
            101,
            rom_id=10,
            file_name="New Game (USA) (v1).srm",
            data=b"newer-save",
            slot="recompdeck",
            updated_at="2026-01-03T00:00:00+00:00",
        )
        self.romm_server.add_save(
            100,
            rom_id=10,
            file_name="New Game (USA) (old).srm",
            data=b"older-save",
            updated_at="2026-01-02T00:00:00+00:00",
        )
        service = self.signed_in()
        game = service.list_emulation()["items"][0]
        self.assertEqual(game["romm_id"], 10)
        self.assertEqual(game["matches"][0]["romm_id"], 10)
        info = service.get_emulation_saves(game["id"], game["selected_path"])
        self.assertIsNone(info["error"])
        self.assertEqual(len(info["local"]), 1)
        self.assertEqual(info["local"][0]["name"], "New Game (USA).srm")
        self.assertEqual(info["local"][0]["content_hash"], hashlib.md5(b"local-save-1").hexdigest())
        self.assertEqual([s["id"] for s in info["remote"]], [101, 100])
        self.assertEqual(info["remote"][0]["local_name"], "New Game (USA).srm")
        self.assertEqual(info["target_dir"], str(self.tree["home"] / "saves" / "snes"))
        self.assertFalse(info["auto_download"])

        # Upload creates a new slot version; local file stays untouched.
        upload_job = service.start_save_upload(
            game["id"], game["selected_path"], "New Game (USA).srm"
        )
        uploaded = self.wait_job(service, upload_job["id"])
        self.assertEqual(uploaded["state"], "done", uploaded)
        uploaded_save = uploaded["result"]["save"]
        self.assertEqual(uploaded_save["slot"], "recompdeck")
        self.assertEqual(uploaded_save["content_hash"], hashlib.md5(b"local-save-1").hexdigest())
        self.assertEqual(local_save.read_bytes(), b"local-save-1")
        self.assertEqual(self.romm_server.save_uploads[-1]["rom_id"], 10)
        # Unknown local save name is refused synchronously.
        with self.assertRaises(RecompDeckError):
            service.start_save_upload(game["id"], game["selected_path"], "../other.srm")

        # Download a different server save: local file is backed up first.
        download_job = service.start_save_download(
            game["id"], game["selected_path"], 101, 10
        )
        downloaded = self.wait_job(service, download_job["id"])
        self.assertEqual(downloaded["state"], "done", downloaded)
        result = downloaded["result"]
        self.assertFalse(result["unchanged"])
        self.assertEqual(result["path"], str(local_save))
        self.assertEqual(local_save.read_bytes(), b"newer-save")
        backup = Path(result["backup"])
        self.assertTrue(backup.is_file())
        self.assertEqual(backup.read_bytes(), b"local-save-1")
        self.assertIn("save-backups", str(backup))
        self.assertTrue(any("backed up" in line for line in downloaded["log"]))
        info2 = service.get_emulation_saves(game["id"], game["selected_path"])
        self.assertEqual(info2["local"][0]["content_hash"], hashlib.md5(b"newer-save").hexdigest())

        # Downloading the same save again is a no-op and keeps the existing backup.
        job2 = service.start_save_download(game["id"], game["selected_path"], 101, 10)
        second = self.wait_job(service, job2["id"])
        self.assertEqual(second["state"], "done", second)
        self.assertTrue(second["result"]["unchanged"])
        self.assertIsNone(second["result"]["backup"])
        self.assertEqual(local_save.read_bytes(), b"newer-save")
        self.assertEqual(len(list((self.runtime_dir / "file-backups" / "save-backups").iterdir())), 1)

        # Checksum mismatch and size mismatch leave the local file untouched.
        self.romm_server.add_save(
            201,
            rom_id=10,
            file_name="Bad.srm",
            data=b"bad-data",
            content_hash="0" * 32,
        )
        bad_job = service.start_save_download(game["id"], game["selected_path"], 201, 10)
        bad = self.wait_job(service, bad_job["id"])
        self.assertEqual(bad["state"], "error", bad)
        self.assertIn("checksum", (bad["error"] or "").lower())
        self.assertEqual(local_save.read_bytes(), b"newer-save")
        self.assertEqual(list((self.tree["home"] / "saves" / "snes").glob(".*recompdeck-part")), [])
        self.assertFalse((self.tree["home"] / "saves" / "snes" / "Bad.srm").exists())
        self.romm_server.add_save(
            202,
            rom_id=10,
            file_name="Size.srm",
            data=b"size-data",
            file_size_bytes=999,
        )
        size_job = service.start_save_download(game["id"], game["selected_path"], 202, 10)
        size_bad = self.wait_job(service, size_job["id"])
        self.assertEqual(size_bad["state"], "error", size_bad)
        self.assertIn("incomplete", size_bad["error"] or "")
        self.assertFalse((self.tree["home"] / "saves" / "snes" / "Size.srm").exists())

        # A symlink at the target is refused instead of followed.
        unsafe_target = self.tree["home"] / "saves" / "snes" / "New Game (USA).srm"
        outside = self.root / "outside.srm"
        outside.write_bytes(b"outside")
        unsafe_target.unlink()
        try:
            unsafe_target.symlink_to(outside)
        except OSError:
            pass
        else:
            self.romm_server.add_save(
                203,
                rom_id=10,
                file_name="Target.srm",
                data=b"new",
            )
            symlink_job = service.start_save_download(game["id"], game["selected_path"], 203, 10)
            symlink_result = self.wait_job(service, symlink_job["id"])
            self.assertEqual(symlink_result["state"], "error", symlink_result)
            self.assertIn("link already exists", symlink_result["error"] or "")
            self.assertEqual(outside.read_bytes(), b"outside")
            unsafe_target.unlink()

    def test_save_auth_errors_no_romm_match_and_missing_saves_root(self):
        rom = self.write_rom("Local Only.sfc", data=b"local-only")
        service = self.make_service()
        # No sign-in: local saves and local game still listed, but no remote saves.
        snap = service.refresh()
        games = {g["name"]: g for g in service.list_emulation()["items"]}
        local_game = games["Local Only"]
        self.assertIsNone(local_game["romm_id"])
        with self.assertRaises(RecompDeckError) as ctx:
            service.get_emulation_saves(local_game["id"], local_game["selected_path"])
        self.assertIn("Connect this game to a RomM ROM", str(ctx.exception))
        with self.assertRaises(RecompDeckError):
            service.start_save_download(local_game["id"], local_game["selected_path"], 1, None)
        with self.assertRaises(RecompDeckError):
            service.start_save_upload(local_game["id"], local_game["selected_path"], "Local Only.srm")

        # Signed-in game for auth/root tests.
        self.romm_server.add_save(101, rom_id=10, file_name="New.srm", data=b"abc")
        service2 = self.signed_in()
        game2 = next(
            g for g in service2.list_emulation()["items"] if g["name"] == "New Game (USA)"
        )
        self.assertEqual(game2["romm_id"], 10)
        self.write_save("New Game (USA).srm", b"local")
        # Invalid / foreign save ids are refused before creating a job.
        with self.assertRaises(RecompDeckError):
            service2.start_save_download(game2["id"], game2["selected_path"], 0, 10)
        with self.assertRaises(RecompDeckError):
            service2.start_save_download(game2["id"], game2["selected_path"], 101, 999)
        # Remove the saves root entirely: download fails cleanly, local list is empty.
        import shutil

        shutil.rmtree(self.tree["home"] / "saves")
        info2 = service2.get_emulation_saves(game2["id"], game2["selected_path"])
        self.assertEqual(info2["local"], [])
        job = service2.start_save_download(game2["id"], game2["selected_path"], 101, 10)
        done = self.wait_job(service2, job["id"])
        self.assertEqual(done["state"], "error", done)
        self.assertIn("saves folder", done["error"] or "")
        # Revoked token produces an auth error on list and refuses upload.
        self.romm_server.tokens.clear()
        info3 = service2.get_emulation_saves(game2["id"], game2["selected_path"])
        self.assertIn("401", info3["error"] or "")
        (self.tree["home"] / "saves" / "snes").mkdir(parents=True, exist_ok=True)
        (self.tree["home"] / "saves" / "snes" / "New Game (USA).srm").write_bytes(b"local")
        upload_job = service2.start_save_upload(
            game2["id"], game2["selected_path"], "New Game (USA).srm"
        )
        upload_done = self.wait_job(service2, upload_job["id"])
        self.assertEqual(upload_done["state"], "error", upload_done)
        self.assertIn("401", upload_done["error"] or "")
        self.assertTrue(rom.exists())
        self.assertIsNotNone(service2.get_snapshot())

    def test_auto_save_download_only_when_enabled_and_no_local_save(self):
        self.write_rom()
        self.romm_server.add_save(
            100,
            rom_id=10,
            file_name="New Game (USA) (old).srm",
            data=b"old-save",
            updated_at="2026-01-01T00:00:00+00:00",
        )
        self.romm_server.add_save(
            101,
            rom_id=10,
            file_name="New Game (USA) (new).srm",
            data=b"newest-save",
            updated_at="2026-01-02T00:00:00+00:00",
        )
        service = self.signed_in()
        game = service.list_emulation()["items"][0]
        # Default off: adding a shortcut does not download saves.
        with mock.patch("recompdeck.steam.restart_steam", return_value={"was_running": False}):
            job = service.start_emulation(game["selected_path"], game["name"], game["system"])
            done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "done", done)
        self.assertNotIn("auto_save", done["result"])
        self.assertFalse((self.tree["home"] / "saves" / "snes" / "New Game (USA).srm").exists())
        # Remove shortcut so we can add again with auto-download on.
        with mock.patch("recompdeck.steam.steam_running", return_value=False):
            remove_job = service.remove_emulation(game["id"])
            self.wait_job(service, remove_job["id"])
        snap = service.save_settings({"romm_saves_auto_download": True})
        self.assertTrue(snap["settings"]["romm_saves_auto_download"])
        service.refresh()
        game = service.list_emulation()["items"][0]
        with mock.patch("recompdeck.steam.restart_steam", return_value={"was_running": False}):
            job = service.start_emulation(game["selected_path"], game["name"], game["system"])
            done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "done", done)
        auto = done["result"]["auto_save"]
        self.assertEqual(auto["path"], str(self.tree["home"] / "saves" / "snes" / "New Game (USA).srm"))
        self.assertEqual(Path(auto["path"]).read_bytes(), b"newest-save")
        self.assertEqual(len(shortcut_entries(self.steam_root)), 1)
        # With a local save present, auto-download skips and never overwrites.
        local = self.write_save("New Game (USA).srm", b"local-save")
        with mock.patch("recompdeck.steam.restart_steam", return_value={"was_running": False}):
            job2 = service.start_emulation(game["selected_path"], game["name"], game["system"])
            done2 = self.wait_job(service, job2["id"])
        self.assertEqual(done2["state"], "done", done2)
        self.assertIn("local save already exists", done2["result"]["auto_save"]["skipped"])
        self.assertEqual(local.read_bytes(), b"local-save")
        self.assertTrue(any("skipped" in line.lower() for line in done2["log"]))

    def test_auto_save_failure_does_not_block_shortcut(self):
        self.write_rom()
        self.romm_server.add_save(
            101,
            rom_id=10,
            file_name="Bad.srm",
            data=b"bad",
            content_hash="0" * 32,
        )
        service = self.signed_in()
        service.save_settings({"romm_saves_auto_download": True})
        service.refresh()
        game = service.list_emulation()["items"][0]
        with mock.patch("recompdeck.steam.restart_steam", return_value={"was_running": False}):
            job = service.start_emulation(game["selected_path"], game["name"], game["system"])
            done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "done", done)
        self.assertIn("error", done["result"]["auto_save"])
        self.assertTrue(done["result"]["shortcut"]["id"])
        self.assertFalse((self.tree["home"] / "saves" / "snes" / "New Game (USA).srm").exists())
        self.assertEqual(len(shortcut_entries(self.steam_root)), 1)
        self.assertTrue(any("skipped" in line.lower() for line in done["log"]))

    def test_retrodeck_bios_keys_are_discovered_as_recomp_aux_inputs(self):
        from recompdeck import roms as roms_lib

        keys = self.tree["home"] / "bios" / "prod.keys"
        keys.write_bytes(b"keys")
        service = self.make_service()
        service._refresh_retrodeck()
        aux = service._aux_files_for_matching(None)
        found = next(item for item in aux if item["path"] == str(keys))
        self.assertEqual(found["name"], "prod.keys")
        # Direct scanner helper still finds the same keys file.
        scanned = roms_lib.find_aux_key_files([str(self.tree["home"] / "bios")])
        self.assertEqual([item["path"] for item in scanned], [str(keys)])

    def test_firmware_list_and_download_verify_backup_conflicts(self):
        self.romm_server.add_firmware(7, platform_id=1, file_name="bios.bin", data=b"firmware-data")
        self.romm_server.add_firmware(8, platform_id=1, file_name="gone.bin", data=None)
        self.romm_server.add_firmware(9, platform_id=1, file_name="other.bin", data=b"other-data")
        service = self.signed_in()
        listing = service.list_firmware("bios")
        self.assertEqual([item["id"] for item in listing["items"]], [7])
        self.assertEqual(listing["bios_dir"], str(self.tree["home"] / "bios"))
        self.assertEqual(service.list_firmware()["total"], 2)  # missing file is skipped
        bios_dir = self.tree["home"] / "bios"
        with mock.patch("recompdeck.steam.restart_steam"):
            job = service.start_firmware_download(7)
            done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "done", done)
        target = bios_dir / "bios.bin"
        self.assertEqual(target.read_bytes(), b"firmware-data")
        self.assertTrue(done["result"]["downloaded"])
        self.assertEqual(done["result"]["backup"], None)
        # Second run reuses the matching file.
        job2 = service.start_firmware_download(7)
        again = self.wait_job(service, job2["id"])
        self.assertEqual(again["state"], "done", again)
        self.assertFalse(again["result"]["downloaded"])
        self.assertIn("Using existing", "\n".join(again["log"]))
        # A different existing file is backed up before replacement.
        other_target = bios_dir / "other.bin"
        other_target.write_bytes(b"old-other")
        job3 = service.start_firmware_download(9)
        replaced = self.wait_job(service, job3["id"])
        self.assertEqual(replaced["state"], "done", replaced)
        self.assertEqual(other_target.read_bytes(), b"other-data")
        backup = Path(replaced["result"]["backup"])
        self.assertEqual(backup.read_bytes(), b"old-other")
        self.assertIn("firmware-backups", str(backup))
        # Unknown id is a clear job error.
        job4 = service.start_firmware_download(999)
        missing = self.wait_job(service, job4["id"])
        self.assertEqual(missing["state"], "error", missing)
        self.assertIn("no longer lists", missing["error"] or "")

    def test_firmware_checksum_name_and_auth_errors(self):
        row = self.romm_server.add_firmware(7, platform_id=1, file_name="bios.bin", data=b"firmware-data")
        row["md5_hash"] = "0" * 32
        self.romm_server.add_firmware(8, platform_id=1, file_name="../evil.bin", data=b"evil")
        no_hash = self.romm_server.add_firmware(9, platform_id=1, file_name="nohash.bin", data=b"nohash")
        no_hash.update({"md5_hash": "", "sha1_hash": "", "crc_hash": ""})
        service = self.signed_in()
        bios_dir = self.tree["home"] / "bios"
        for firmware_id, phrase in ((7, "checksum"), (8, "safe"), (9, "no checksum")):
            job = service.start_firmware_download(firmware_id)
            done = self.wait_job(service, job["id"])
            self.assertEqual(done["state"], "error", (firmware_id, done))
            self.assertIn(phrase, (done["error"] or "").lower())
        self.assertFalse((bios_dir / "bios.bin").exists())
        self.assertFalse((bios_dir.parent / "evil.bin").exists())
        self.assertFalse((bios_dir / "nohash.bin").exists())
        self.assertEqual(list(bios_dir.glob(".*recompdeck-part")), [])
        self.romm_server.tokens.clear()
        with self.assertRaises(RommAuthError):
            service.list_firmware()
        unauth_job = service.start_firmware_download(7)
        unauth_done = self.wait_job(service, unauth_job["id"])
        self.assertEqual(unauth_done["state"], "error", unauth_done)
        self.assertIn("401", unauth_done["error"] or "")


class AuxiliaryInputTests(unittest.TestCase):
    def test_romm_multi_disc_dlc_and_update_matches(self):
        base = {"source": "romm", "romm_multi_file": False}
        disc_app = {
            "id": "twodisc",
            "name": "Two Disc Game",
            "game": "Two Disc Game",
            "origin": "ps2",
            "repo": "acme/twodisc",
            "systems": ["linux"],
            "assets": {"linux": "TwoDisc-*.zip"},
            "tag": "v1",
            "launcher": {
                "format": 1,
                "inputs": [
                    {"id": "disc1", "label": "Disc 1", "role": "disc", "formats": [{"type": "file", "extensions": ["iso"]}]},
                    {"id": "disc2", "label": "Disc 2", "role": "disc", "formats": [{"type": "file", "extensions": ["iso"]}]},
                ],
            },
            "launcher_from": "release",
        }
        roms = [
            {**base, "path": "romm://20/Two Disc Game (Disc 1).iso", "name": "Two Disc Game (Disc 1).iso", "title": "Two Disc Game (Disc 1)", "system": "ps2", "region": "US", "size": 10, "romm_id": 20},
            {**base, "path": "romm://21/Two Disc Game (Disc 2).iso", "name": "Two Disc Game (Disc 2).iso", "title": "Two Disc Game (Disc 2)", "system": "ps2", "region": "US", "size": 10, "romm_id": 21},
        ]
        cands = find_candidates({"apps": [disc_app]}, roms, set())
        self.assertEqual(len(cands), 1)
        inputs = {i["id"]: i for i in cands[0]["inputs"]}
        self.assertEqual(inputs["disc1"]["selected_path"], "romm://20/Two Disc Game (Disc 1).iso")
        self.assertEqual(inputs["disc2"]["selected_path"], "romm://21/Two Disc Game (Disc 2).iso")
        self.assertEqual(inputs["disc1"]["matches"][0]["source"], "romm")

        extra_app = {
            "id": "dlcgame",
            "name": "Brave Quest",
            "game": "Brave Quest",
            "origin": "switch",
            "repo": "acme/bravequest",
            "systems": ["linux"],
            "assets": {"linux": "BraveQuest-*.zip"},
            "tag": "v1",
            "launcher": {
                "format": 1,
                "inputs": [
                    {"id": "game", "label": "Game", "role": "game", "formats": [{"type": "file", "extensions": ["nsp"]}]},
                    {"id": "dlc", "label": "DLC", "role": "dlc", "formats": [{"type": "file", "extensions": ["nsp"]}]},
                    {"id": "update", "label": "Update", "role": "update", "formats": [{"type": "file", "extensions": ["nsp"]}]},
                ],
            },
            "launcher_from": "release",
        }
        extra_roms = [
            {**base, "path": "romm://30/Brave Quest (USA).nsp", "name": "Brave Quest (USA).nsp", "title": "Brave Quest (USA)", "system": "switch", "region": "US", "size": 10, "romm_id": 30},
            {**base, "path": "romm://31/Brave Quest [DLC].nsp", "name": "Brave Quest [DLC].nsp", "title": "Brave Quest [DLC]", "system": "switch", "region": "US", "size": 10, "romm_id": 31},
            {**base, "path": "romm://32/Brave Quest (Update).nsp", "name": "Brave Quest (Update).nsp", "title": "Brave Quest (Update)", "system": "switch", "region": "US", "size": 10, "romm_id": 32},
        ]
        cands2 = find_candidates({"apps": [extra_app]}, extra_roms, set())
        self.assertEqual(len(cands2), 1)
        self.assertTrue(cands2[0]["supported"], cands2[0].get("unsupported_reason"))
        inputs2 = {i["id"]: i for i in cands2[0]["inputs"]}
        self.assertEqual(
            set(inputs2), {"game", "dlc", "update"}
        )
        self.assertEqual(inputs2["game"]["selected_path"], "romm://30/Brave Quest (USA).nsp")
        self.assertEqual(inputs2["dlc"]["selected_path"], "romm://31/Brave Quest [DLC].nsp")
        self.assertEqual(inputs2["update"]["selected_path"], "romm://32/Brave Quest (Update).nsp")


if __name__ == "__main__":
    unittest.main()
