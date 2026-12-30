import hashlib
import io
import json
import os
import stat
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from recompdeck import romm, romm_downloads, romm_library
from recompdeck.errors import (
    Cancelled,
    RommAuthError,
    RommConfigError,
    RommDownloadError,
    RommError,
    RommNotFoundError,
    RommVersionError,
)
from recompdeck.romm import RommClient, normalize_romm_url, romm_origin
from recompdeck.service import RecompService
from tests.fake_romm import FakeRommServer, make_romm_library, rom_hashes
from tests.test_integration import FakeReleaseServer, make_manifest, make_release_zip


class UrlAndSafetyTests(unittest.TestCase):
    def test_normalize_url(self):
        self.assertEqual(normalize_romm_url("romm.local"), "https://romm.local")
        self.assertEqual(normalize_romm_url("  http://192.168.1.5:8080/ "), "http://192.168.1.5:8080")
        self.assertEqual(normalize_romm_url("https://example.test/romm/"), "https://example.test/romm")
        self.assertEqual(normalize_romm_url("HTTP://Example.Test:80/Path"), "http://example.test:80/Path")
        self.assertEqual(normalize_romm_url("http://[::1]:8080/"), "http://[::1]:8080")
        for bad in (
            "",
            "   ",
            "ftp://example.test",
            "http://user:pass@example.test",
            "http://example.test/?a=1",
            "http://example.test/#frag",
            "http://example.test/a b",
            "http://example.test/romm/../other",
            "http://example.test\\evil",
            "http://example.test:99999",
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(RommConfigError):
                    normalize_romm_url(bad)
        with self.assertRaises(RommConfigError):
            normalize_romm_url(None)

    def test_origin_binding(self):
        self.assertEqual(romm_origin("https://example.test"), "https://example.test:443")
        self.assertEqual(romm_origin("https://example.test:443/romm"), "https://example.test:443")
        self.assertEqual(romm_origin("http://example.test"), "http://example.test:80")
        self.assertEqual(romm_origin("http://example.test:8080/path"), "http://example.test:8080")
        self.assertNotEqual(romm_origin("http://example.test"), romm_origin("https://example.test"))
        self.assertEqual(romm_origin("http://[::1]:8080"), "http://[::1]:8080")

    def test_token_origin_mismatch_blocks_request(self):
        server = FakeRommServer()
        self.addCleanup(server.close)
        token = server.add_token("secret-token")
        client = RommClient(server.base_url, token=token, token_origin="https://elsewhere.test:443")
        with self.assertRaises(RommAuthError):
            client.list_platforms()
        self.assertEqual(server.requests, [])

    def test_token_invalid_characters_rejected(self):
        server = FakeRommServer()
        self.addCleanup(server.close)
        client = RommClient(
            server.base_url,
            token="bad token\nwith space",
            token_origin=romm_origin(server.base_url),
        )
        with self.assertRaises(RommAuthError):
            client.current_user()
        self.assertEqual(server.requests, [])

    def test_heartbeat_is_unauthenticated_and_bearer_used_elsewhere(self):
        server = FakeRommServer()
        self.addCleanup(server.close)
        make_romm_library(server)
        token = server.add_token("my-token")
        client = RommClient(server.base_url, token=token, token_origin=romm_origin(server.base_url))
        self.assertEqual(client.check_version(), "5.5.2")
        platforms = client.list_platforms()
        self.assertEqual(len(platforms), 1)
        heartbeat_req = next(r for r in server.requests if r["path"] == "/api/heartbeat")
        self.assertEqual(heartbeat_req["authorization"], "")
        platforms_req = next(r for r in server.requests if r["path"] == "/api/platforms")
        self.assertEqual(platforms_req["authorization"], "Bearer my-token")
        self.assertNotIn("my-token", platforms_req["path"])
        self.assertNotIn("my-token", platforms_req["query"].__str__())

    def test_redirects_same_origin_allowed_cross_origin_refused(self):
        server = FakeRommServer()
        self.addCleanup(server.close)
        make_romm_library(server)
        token = server.add_token("my-token")
        client = RommClient(server.base_url, token=token, token_origin=romm_origin(server.base_url))
        server.redirect_platforms_to = "/api/platforms2"
        self.assertEqual(len(client.list_platforms()), 1)
        server.redirect_platforms_to = "http://127.0.0.1:9/api/platforms2"
        with self.assertRaises(RommError) as ctx:
            client.list_platforms()
        self.assertIn("another host", str(ctx.exception))
        self.assertNotIn("my-token", str(ctx.exception))

    def test_version_gate(self):
        server = FakeRommServer(version="5.4.0")
        self.addCleanup(server.close)
        token = server.add_token("my-token")
        client = RommClient(server.base_url, token=token, token_origin=romm_origin(server.base_url))
        with self.assertRaises(RommVersionError):
            client.check_version()
        with self.assertRaises(RommVersionError):
            client.mint_token("alice", "secret")
        self.assertEqual(server.created_tokens, [])
        for good in ("5.4.1", "5.5.2", "v5.4.1", "5.4.1-beta.1", "5.4.1+local"):
            server.version = good
            self.assertEqual(client.check_version(), good)
        server.version = "5.4"
        with self.assertRaises(RommVersionError):
            client.check_version()
        server.version = ""
        self.assertIsNone(client.check_version())

    def test_error_mapping_and_no_token_leak(self):
        server = FakeRommServer()
        self.addCleanup(server.close)
        make_romm_library(server)
        secret = "super-secret-token-value"
        bad = RommClient(
            server.base_url, token="wrong-" + secret, token_origin=romm_origin(server.base_url)
        )
        with self.assertRaises(RommAuthError) as ctx:
            bad.list_platforms()
        self.assertNotIn(secret, str(ctx.exception))

        good = RommClient(server.base_url, token=server.add_token(secret), token_origin=romm_origin(server.base_url))
        server.platforms_status = 403
        with self.assertRaises(RommAuthError):
            good.list_platforms()
        server.platforms_status = 500
        with self.assertRaises(RommError) as ctx:
            good.list_platforms()
        self.assertIn("500", str(ctx.exception))
        server.platforms_status = 200
        with self.assertRaises(RommNotFoundError):
            good.get_rom(999)
        server.heartbeat_status = 503
        with self.assertRaises(RommError):
            good.heartbeat()
        self.assertNotIn(secret, str(ctx.exception))
        # Unreachable port also produces a sanitized error.
        closed = RommClient(
            "http://127.0.0.1:9",
            token=secret,
            token_origin="http://127.0.0.1:9",
            timeout=1.0,
        )
        with self.assertRaises(RommError) as ctx:
            closed.heartbeat()
        self.assertNotIn(secret, str(ctx.exception))

    def test_mint_token_payload_and_basic_auth(self):
        server = FakeRommServer()
        self.addCleanup(server.close)
        client = RommClient(server.base_url)
        token = client.mint_token("alice", "secret")
        self.assertTrue(token.startswith("tok-"))
        created = server.created_tokens[0]
        self.assertEqual(created["payload"]["name"], "RecompDeck")
        self.assertEqual(created["payload"]["expires_in"], "never")
        scopes = created["payload"]["scopes"]
        for scope in (
            "me.read",
            "platforms.read",
            "roms.read",
            "roms.user.read",
            "roms.user.write",
            "collections.read",
            "firmware.read",
            "assets.read",
            "assets.write",
            "devices.read",
            "devices.write",
        ):
            self.assertIn(scope, scopes)
        self.assertNotIn("me.write", scopes)
        raw = created["authorization"]
        self.assertTrue(raw.startswith("Basic "))
        self.assertNotIn(token, raw)
        with self.assertRaises(RommConfigError):
            client.mint_token("", "secret")
        with self.assertRaises(RommAuthError):
            client.mint_token("alice", "wrong")

    def test_pairing_exchange(self):
        server = FakeRommServer()
        self.addCleanup(server.close)
        server.pairing_codes["ABC123"] = {"username": "alice", "scopes": ["me.read", "roms.read"]}
        client = RommClient(server.base_url)
        token = client.exchange_pairing_code(" abc-123 ")
        self.assertTrue(token.startswith("tok-pair-"))
        exchange = next(r for r in server.requests if r["path"] == "/api/client-tokens/exchange")
        self.assertEqual(exchange["authorization"], "")
        self.assertEqual(json.loads(exchange["body"])["code"], "ABC123")
        with self.assertRaises(RommConfigError):
            client.exchange_pairing_code("  ")
        with self.assertRaises(RommAuthError):
            client.exchange_pairing_code("WRONG")


class LibraryTests(unittest.TestCase):
    def test_platform_mapping(self):
        cases = [
            ({"slug": "snes"}, "snes"),
            ({"name": "Super Nintendo Entertainment System"}, "snes"),
            ({"slug": "n64"}, "n64"),
            ({"slug": "psx"}, "ps1"),
            ({"slug": "megadrive"}, "genesis"),
            ({"slug": "game-boy-advance"}, "gba"),
            ({"slug": "nintendo-ds"}, "nds"),
            ({"slug": "ngc"}, "gc"),
            ({"slug": "switch"}, "switch"),
            ({"slug": "not-a-system"}, None),
        ]
        for platform, expected in cases:
            with self.subTest(platform=platform):
                self.assertEqual(romm_library.recomp_system_for_platform(platform), expected)

    def test_fetch_library_filters_and_converts(self):
        server = FakeRommServer()
        self.addCleanup(server.close)
        server.add_platform(1, "Super Nintendo", "snes", "snes")
        server.add_platform(2, "Unknown System", "weird", "weird")
        server.add_rom(
            10,
            name="New Game (USA)",
            fs_name="New Game (USA).sfc",
            platform_id=1,
            data=b"rom-data-new",
            tags=["rpg", 123],
        )
        server.add_rom(
            11,
            name="Missing",
            fs_name="Missing.sfc",
            platform_id=1,
            data=None,
        )
        server.add_rom(
            12,
            name="Unsafe",
            fs_name="../evil.sfc",
            platform_id=1,
            data=b"evil",
        )
        server.add_rom(
            13,
            name="Folder Game",
            fs_name="Folder Game",
            platform_id=1,
            data=b"folder",
            has_multiple_files=True,
            fs_extension="",
        )
        server.add_rom(14, name="Other", fs_name="Other.sfc", platform_id=2, data=b"other")
        server.add_rom(
            15, name="Disc", fs_name="Disc.cue", platform_id=1, data=b"cue", fs_extension="cue"
        )
        client = RommClient(server.base_url, token=server.add_token("tok"), token_origin=romm_origin(server.base_url))
        data = romm_library.fetch_library(client)
        self.assertEqual(len(data.platforms), 1)
        self.assertEqual(data.platforms[0]["system"], "snes")
        entries = {r["romm_id"]: r for r in data.roms}
        self.assertEqual(set(entries), {10, 13, 15})
        entry = entries[10]
        self.assertEqual(entry["path"], "romm://10/New Game (USA).sfc")
        self.assertEqual(entry["system"], "snes")
        self.assertEqual(entry["source"], "romm")
        self.assertEqual(entry["size"], len(b"rom-data-new"))
        self.assertEqual(entry["region"], "US")
        self.assertFalse(entry["romm_multi_file"])
        self.assertEqual(entry["romm_hashes"]["sha1"], hashlib.sha1(b"rom-data-new").hexdigest())
        self.assertEqual(entry["romm_file_name"], "New Game (USA).sfc")
        self.assertEqual(entry["title"], "New Game (USA)")
        self.assertTrue(entries[13]["romm_multi_file"])
        self.assertTrue(entries[15]["romm_multi_file"])
        self.assertFalse(any(r["platform_id"] == 2 for r in server.roms if r["id"] == 14 and r["id"] in entries))

    def test_virtual_path_parsing_and_safety(self):
        self.assertEqual(romm_library.parse_virtual_rom_path("romm://10/A.sfc"), (10, "A.sfc"))
        for bad in ("romm://x/A.sfc", "romm://0/A.sfc", "romm://1/", "romm://1", "romm://1/../x", "romm://1/a/b"):
            with self.subTest(bad=bad):
                with self.assertRaises(RommConfigError):
                    romm_library.parse_virtual_rom_path(bad)
        self.assertIsNone(romm_library.parse_virtual_rom_path("/local/a.sfc"))

    def test_pagination(self):
        server = FakeRommServer()
        self.addCleanup(server.close)
        server.add_platform(1, "SNES", "snes", "snes")
        for i in range(5):
            server.add_rom(100 + i, name=f"Game {i}", fs_name=f"Game {i}.sfc", platform_id=1, data=b"x")
        client = RommClient(server.base_url, token=server.add_token("tok"), token_origin=romm_origin(server.base_url))
        with mock.patch.object(romm_library, "PAGE_SIZE", 2):
            data = romm_library.fetch_library(client)
        self.assertEqual(len(data.roms), 5)
        rom_requests = [r for r in server.requests if r["path"] == "/api/roms"]
        self.assertEqual([r["query"]["offset"][0] for r in rom_requests], ["0", "2", "4"])
        self.assertEqual(rom_requests[0]["query"]["limit"], ["2"])
        self.assertEqual(rom_requests[0]["query"]["with_files"], ["false"])
        self.assertEqual(rom_requests[0]["query"]["order_by"], ["id"])

    def test_cache_used_then_forced_then_offline_fallback(self):
        server = FakeRommServer()
        self.addCleanup(server.close)
        make_romm_library(server)
        with tempfile.TemporaryDirectory() as td:
            cache_dir = Path(td)
            client = RommClient(server.base_url, token=server.add_token("tok-cache"), token_origin=romm_origin(server.base_url))
            first = romm_library.load_library(client, cache_dir)
            self.assertFalse(first.from_cache)
            self.assertEqual(len(first.roms), 2)
            cache_files = list(cache_dir.glob("romm-*.json"))
            self.assertEqual(len(cache_files), 1)
            self.assertNotIn("tok-cache", cache_files[0].read_text())
            count_before = len([r for r in server.requests if r["path"] == "/api/platforms"])
            second = romm_library.load_library(client, cache_dir)
            self.assertTrue(second.from_cache)
            self.assertFalse(second.offline)
            self.assertEqual(len([r for r in server.requests if r["path"] == "/api/platforms"]), count_before)
            forced = romm_library.load_library(client, cache_dir, force=True)
            self.assertFalse(forced.from_cache)
            self.assertEqual(len([r for r in server.requests if r["path"] == "/api/platforms"]), count_before + 1)
            # Force with server failure falls back to stale cache.
            server.platforms_status = 503
            server.requests.clear()
            offline = romm_library.load_library(client, cache_dir, force=True)
            self.assertTrue(offline.offline)
            self.assertTrue(offline.from_cache)
            self.assertIn("503", offline.error or "")
            self.assertEqual(len(offline.roms), 2)
            # Auth errors are not hidden behind stale cache.
            revoked = RommClient(server.base_url, token="revoked", token_origin=romm_origin(server.base_url))
            with self.assertRaises(RommAuthError):
                romm_library.load_library(revoked, cache_dir, force=True)
            # Without cache a failure is raised.
            empty_dir = cache_dir / "empty"
            with self.assertRaises(RommError):
                romm_library.load_library(client, empty_dir, force=True)


class DownloadTests(unittest.TestCase):
    def setUp(self):
        self.server = FakeRommServer()
        self.addCleanup(self.server.close)
        self.server.add_platform(1, "SNES", "snes", "snes")
        self.token = self.server.add_token("tok")
        self.client = RommClient(
            self.server.base_url, token=self.token, token_origin=romm_origin(self.server.base_url)
        )
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.dest = Path(self.td.name) / "roms"

    def content_requests(self):
        return [r for r in self.server.requests if "/content/" in r["path"]]

    def test_download_success_hashes_progress_and_cleanup(self):
        data = b"rom-data-new" * 5000
        self.server.add_rom(10, name="New Game", fs_name="New Game (USA).sfc", platform_id=1, data=data)
        progress = []
        path = romm_downloads.download_rom_path(
            self.client,
            "romm://10/New Game (USA).sfc",
            self.dest,
            progress=lambda done, total: progress.append((done, total)),
            log=lambda line: None,
        )
        self.assertEqual(path, self.dest / "New Game (USA).sfc")
        self.assertEqual(path.read_bytes(), data)
        self.assertTrue(progress)
        self.assertEqual(progress[-1], (len(data), len(data)))
        self.assertEqual(list(self.dest.glob(".*recompdeck-part")), [])
        self.assertEqual(list(self.dest.glob("*.part")), [])

    def test_existing_matching_file_reused_without_download(self):
        data = b"rom-data-new"
        self.server.add_rom(10, name="New Game", fs_name="New Game (USA).sfc", platform_id=1, data=data)
        self.dest.mkdir(parents=True)
        existing = self.dest / "New Game (USA).sfc"
        existing.write_bytes(data)
        logs = []
        path = romm_downloads.download_rom_path(
            self.client, "romm://10/New Game (USA).sfc", self.dest, log=logs.append
        )
        self.assertEqual(path, existing)
        self.assertEqual(self.content_requests(), [])
        self.assertTrue(any("Using existing" in line for line in logs))

    def test_existing_different_file_conflicts_and_is_preserved(self):
        self.server.add_rom(10, name="New Game", fs_name="New Game (USA).sfc", platform_id=1, data=b"rom-data-new")
        self.dest.mkdir(parents=True)
        existing = self.dest / "New Game (USA).sfc"
        existing.write_bytes(b"something-else")
        with self.assertRaises(RommDownloadError) as ctx:
            romm_downloads.download_rom_path(self.client, "romm://10/New Game (USA).sfc", self.dest)
        self.assertIn("different file", str(ctx.exception))
        self.assertEqual(existing.read_bytes(), b"something-else")
        self.assertEqual(self.content_requests(), [])

    def test_existing_symlink_conflicts(self):
        self.server.add_rom(10, name="New Game", fs_name="New Game (USA).sfc", platform_id=1, data=b"rom-data-new")
        self.dest.mkdir(parents=True)
        target = self.dest / "other.bin"
        target.write_bytes(b"rom-data-new")
        existing = self.dest / "New Game (USA).sfc"
        try:
            existing.symlink_to(target)
        except OSError:
            self.skipTest("symlinks unavailable")
        with self.assertRaises(RommDownloadError):
            romm_downloads.download_rom_path(self.client, "romm://10/New Game (USA).sfc", self.dest)
        self.assertEqual(target.read_bytes(), b"rom-data-new")

    def test_existing_file_without_verifiable_info_conflicts(self):
        rom = self.server.add_rom(
            10, name="New Game", fs_name="New Game (USA).sfc", platform_id=1, data=b"rom-data-new"
        )
        for key in ("crc_hash", "md5_hash", "sha1_hash"):
            rom.pop(key, None)
        rom["fs_size_bytes"] = 0
        self.dest.mkdir(parents=True)
        existing = self.dest / "New Game (USA).sfc"
        existing.write_bytes(b"unknown")
        with self.assertRaises(RommDownloadError) as ctx:
            romm_downloads.download_rom_path(self.client, "romm://10/New Game (USA).sfc", self.dest)
        self.assertIn("different file", str(ctx.exception))
        self.assertEqual(existing.read_bytes(), b"unknown")

    def test_zip_download_verifies_inner_rom_hash_and_reuses_existing_zip(self):
        inner = b"gba-rom-content" * 1000
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("CIMA - The Enemy (USA).gba", inner)
        archive_bytes = buf.getvalue()
        rom = self.server.add_rom(
            10,
            name="CIMA: The Enemy",
            fs_name="CIMA - The Enemy (USA).zip",
            platform_id=1,
            data=archive_bytes,
        )
        inner_hashes = rom_hashes(inner)
        for key in ("crc_hash", "md5_hash", "sha1_hash"):
            rom[key] = inner_hashes[key]
        path = romm_downloads.download_rom_path(
            self.client, "romm://10/CIMA - The Enemy (USA).zip", self.dest
        )
        self.assertEqual(path, self.dest / "CIMA - The Enemy (USA).zip")
        self.assertEqual(path.read_bytes(), archive_bytes)
        downloads_before = len(self.content_requests())
        logs = []
        reused = romm_downloads.download_rom_path(
            self.client, "romm://10/CIMA - The Enemy (USA).zip", self.dest, log=logs.append
        )
        self.assertEqual(reused, path)
        self.assertEqual(len(self.content_requests()), downloads_before)
        self.assertTrue(any("Using existing" in line for line in logs))

    def test_zip_download_verifies_romm_archive_members_and_reuses_existing_zip(self):
        inner = b"multi-member-gba-rom" * 500
        readme = b"readme text" * 20
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("Game (USA).gba", inner)
            archive.writestr("readme.txt", readme)
        archive_bytes = buf.getvalue()
        rom = self.server.add_rom(
            10,
            name="Game",
            fs_name="Game (USA).zip",
            platform_id=1,
            data=archive_bytes,
        )
        # RomM stores a composite archive hash plus per-member hashes. The composite
        # does not match any single member or the raw archive.
        composite = hashlib.sha1(inner + readme).hexdigest()
        members = [
            {
                "name": "Game (USA).gba",
                "size": len(inner),
                **{
                    "crc_hash": rom_hashes(inner)["crc_hash"],
                    "md5_hash": rom_hashes(inner)["md5_hash"],
                    "sha1_hash": rom_hashes(inner)["sha1_hash"],
                },
            },
            {
                "name": "readme.txt",
                "size": len(readme),
                **{
                    "crc_hash": rom_hashes(readme)["crc_hash"],
                    "md5_hash": rom_hashes(readme)["md5_hash"],
                    "sha1_hash": rom_hashes(readme)["sha1_hash"],
                },
            },
        ]
        rom["sha1_hash"] = composite
        rom["md5_hash"] = "0" * 32
        rom["crc_hash"] = "0" * 8
        rom["files"] = [
            {
                "file_name": "Game (USA).zip",
                "file_size_bytes": len(archive_bytes),
                "crc_hash": "0" * 8,
                "md5_hash": "0" * 32,
                "sha1_hash": composite,
                "archive_members": members,
            }
        ]
        path = romm_downloads.download_rom_path(
            self.client, "romm://10/Game (USA).zip", self.dest
        )
        self.assertEqual(path, self.dest / "Game (USA).zip")
        self.assertEqual(path.read_bytes(), archive_bytes)
        downloads_before = len(self.content_requests())
        logs = []
        reused = romm_downloads.download_rom_path(
            self.client, "romm://10/Game (USA).zip", self.dest, log=logs.append
        )
        self.assertEqual(reused, path)
        self.assertEqual(len(self.content_requests()), downloads_before)
        self.assertTrue(any("Using existing" in line for line in logs))

    def test_zip_archive_member_hash_mismatch_is_rejected(self):
        inner = b"member-data" * 100
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("Game (USA).gba", inner)
        archive_bytes = buf.getvalue()
        rom = self.server.add_rom(
            10, name="Game", fs_name="Game (USA).zip", platform_id=1, data=archive_bytes
        )
        rom["sha1_hash"] = "0" * 40
        rom["md5_hash"] = "0" * 32
        rom["crc_hash"] = "0" * 8
        rom["files"] = [
            {
                "file_name": "Game (USA).zip",
                "file_size_bytes": len(archive_bytes),
                "sha1_hash": "0" * 40,
                "archive_members": [
                    {
                        "name": "Game (USA).gba",
                        "size": len(inner),
                        "sha1_hash": "f" * 40,
                    }
                ],
            }
        ]
        with self.assertRaises(RommDownloadError) as ctx:
            romm_downloads.download_rom_path(self.client, "romm://10/Game (USA).zip", self.dest)
        self.assertIn("SHA1", str(ctx.exception))
        self.assertFalse((self.dest / "Game (USA).zip").exists())
        self.assertEqual(list(self.dest.glob(".*recompdeck-part")), [])

    def test_hash_mismatch_removes_partial_and_no_target(self):
        rom = self.server.add_rom(
            10, name="New Game", fs_name="New Game (USA).sfc", platform_id=1, data=b"rom-data-new"
        )
        rom["sha1_hash"] = "0" * 40
        with self.assertRaises(RommDownloadError) as ctx:
            romm_downloads.download_rom_path(self.client, "romm://10/New Game (USA).sfc", self.dest)
        self.assertIn("SHA1", str(ctx.exception))
        self.assertFalse((self.dest / "New Game (USA).sfc").exists())
        self.assertEqual(list(self.dest.glob(".*recompdeck-part")), [])

    def test_size_mismatch_removes_partial(self):
        rom = self.server.add_rom(
            10, name="New Game", fs_name="New Game (USA).sfc", platform_id=1, data=b"rom-data-new"
        )
        rom["fs_size_bytes"] = 999
        with self.assertRaises(RommDownloadError) as ctx:
            romm_downloads.download_rom_path(self.client, "romm://10/New Game (USA).sfc", self.dest)
        self.assertIn("incomplete", str(ctx.exception))
        self.assertFalse((self.dest / "New Game (USA).sfc").exists())
        self.assertEqual(list(self.dest.glob(".*recompdeck-part")), [])

    def test_multifile_missing_and_mismatch_errors(self):
        self.server.add_rom(
            10,
            name="Folder",
            fs_name="Folder",
            platform_id=1,
            data=b"zip",
            has_multiple_files=True,
            fs_extension="",
        )
        with self.assertRaises(RommDownloadError) as ctx:
            romm_downloads.download_rom_path(self.client, "romm://10/Folder", self.dest)
        self.assertIn("multiple files", str(ctx.exception))
        self.server.add_rom(11, name="Gone", fs_name="Gone.sfc", platform_id=1, data=None)
        with self.assertRaises(RommDownloadError):
            romm_downloads.download_rom_path(self.client, "romm://11/Gone.sfc", self.dest)
        self.server.add_rom(12, name="Other", fs_name="Other.sfc", platform_id=1, data=b"x")
        with self.assertRaises(RommDownloadError) as ctx:
            romm_downloads.download_rom_path(self.client, "romm://12/Wrong.sfc", self.dest)
        self.assertIn("file name", str(ctx.exception))
        with self.assertRaises(RommDownloadError):
            romm_downloads.download_rom_path(self.client, "romm://999/A.sfc", self.dest)
        with self.assertRaises(RommConfigError):
            romm_downloads.download_rom_path(self.client, "romm://12/../evil", self.dest)
        self.server.add_rom(13, name="Disc", fs_name="Disc.cue", platform_id=1, data=b"cue")
        with self.assertRaises(RommDownloadError) as ctx:
            romm_downloads.download_rom_path(self.client, "romm://13/Disc.cue", self.dest)
        self.assertIn("disc descriptor", str(ctx.exception))
        self.assertEqual(self.content_requests(), [])

    def test_http_errors_and_dest_conflicts(self):
        self.server.add_rom(10, name="New Game", fs_name="New Game (USA).sfc", platform_id=1, data=b"rom-data-new")
        self.server.content_status[10] = 500
        with self.assertRaises(RommDownloadError) as ctx:
            romm_downloads.download_rom_path(self.client, "romm://10/New Game (USA).sfc", self.dest)
        self.assertIn("500", str(ctx.exception))
        self.server.content_status[10] = 404
        with self.assertRaises(RommDownloadError):
            romm_downloads.download_rom_path(self.client, "romm://10/New Game (USA).sfc", self.dest)
        self.server.content_status.pop(10)
        self.server.tokens.pop(self.token)
        with self.assertRaises(RommAuthError):
            romm_downloads.download_rom_path(self.client, "romm://10/New Game (USA).sfc", self.dest)
        self.token = self.server.add_token("tok2")
        self.client = RommClient(
            self.server.base_url, token=self.token, token_origin=romm_origin(self.server.base_url)
        )
        dest_file = Path(self.td.name) / "not-a-dir"
        dest_file.write_bytes(b"x")
        with self.assertRaises(RommDownloadError) as ctx:
            romm_downloads.download_rom_path(self.client, "romm://10/New Game (USA).sfc", dest_file)
        self.assertIn("not a folder", str(ctx.exception))

    def test_cancel_mid_download_cleans_up(self):
        data = b"x" * (512 * 1024)
        self.server.add_rom(10, name="Big", fs_name="Big.sfc", platform_id=1, data=data)
        self.server.slow_download_delay = 0.02
        self.server.slow_download_chunk = 64 * 1024
        cancel = threading.Event()

        def on_progress(done, total):
            cancel.set()

        with self.assertRaises(Cancelled):
            romm_downloads.download_rom_path(
                self.client, "romm://10/Big.sfc", self.dest, progress=on_progress, cancel=cancel
            )
        self.assertFalse((self.dest / "Big.sfc").exists())
        self.assertEqual(list(self.dest.glob(".*recompdeck-part")), [])


class ServiceRommTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.root = Path(self.td.name)
        self.romm_server = FakeRommServer()
        self.addCleanup(self.romm_server.close)
        self.release_server = FakeReleaseServer()
        self.addCleanup(self.release_server.close)

        self.settings_dir = self.root / "plugin-settings"
        self.runtime_dir = self.root / "plugin-runtime"
        self.data_dir = self.root / "data"
        self.data_dir.mkdir()
        self.lib_dir = self.root / "libraries"
        self.lib_dir.mkdir()
        self.rom_dirs = self.root / "roms"
        self.rom_dirs.mkdir()

        zip_bytes = make_release_zip("v1.0.0")
        asset = self.release_server.asset("NewGame-v1.0.0-linux-x64.zip", zip_bytes)
        self.release_server.catalog = {
            "apps": [
                {
                    "id": "newgame",
                    "name": "New Game",
                    "game": "New Game",
                    "origin": "snes",
                    "repo": "acme/newgame",
                    "author": "Acme",
                    "systems": ["linux"],
                    "assets": {"linux": "NewGame-*-linux-x64.zip"},
                    "tag": "v1.0.0",
                    "version": "1.0.0",
                    "launcher": make_manifest(),
                    "launcher_from": "release",
                }
            ]
        }
        self.release_server.releases = {
            "acme/newgame": [
                {
                    "tag_name": "v1.0.0",
                    "name": "New Game 1.0.0",
                    "published_at": "2026-12-20T10:00:00Z",
                    "prerelease": False,
                    "draft": False,
                    "body": "",
                    "assets": [asset],
                }
            ]
        }
        self.write_library([])
        make_romm_library(self.romm_server)

    def write_library(self, roms):
        library = {
            "format": 4,
            "installed": {},
            "settings": {
                "library_dir": str(self.lib_dir),
                "rom_dirs": [str(self.rom_dirs)],
                "setup_done": True,
            },
            "roms": roms,
        }
        (self.data_dir / "library.json").write_text(json.dumps(library))

    def make_service(self, **kwargs):
        env = dict(os.environ)
        env.update({"HOME": str(self.root / "home"), "RECOMPDECK_DATA_DIR": str(self.data_dir)})
        defaults = dict(
            settings_dir=self.settings_dir,
            runtime_dir=self.runtime_dir,
            api_base=self.release_server.base_url,
            github_api=self.release_server.base_url,
            launcher_running_check=lambda: False,
            env=env,
        )
        defaults.update(kwargs)
        service = RecompService(**defaults)
        self.addCleanup(service.close)
        return service

    def wait_job(self, service, job_id, timeout=20):
        deadline = time.time() + timeout
        while time.time() < deadline:
            job = service.jobs.get(job_id, include_log=True)
            if job and job["state"] in ("done", "error", "cancelled"):
                return job
            time.sleep(0.05)
        self.fail(f"job {job_id} did not finish: {service.jobs.get(job_id)}")

    def sign_in(self, service):
        return service.romm_sign_in_password("alice", "secret", self.romm_server.base_url)

    def test_sign_in_password_snapshot_privacy_and_candidate(self):
        service = self.make_service()
        snap = self.sign_in(service)
        info = snap["romm"]
        self.assertTrue(info["signed_in"])
        self.assertTrue(info["configured"])
        self.assertEqual(info["user"], "alice")
        self.assertEqual(info["server_version"], "5.5.2")
        self.assertEqual(info["roms"], 2)
        self.assertEqual(info["platforms"], 1)
        self.assertEqual(info["download_dir"], str(self.rom_dirs))
        self.assertIsNone(info["error"])
        self.assertEqual(
            set(snap["settings"]),
            {
                "data_dir",
                "romm_url",
                "romm_allow_insecure_ssl",
                "romm_download_dir",
                "romm_saves_auto_download",
                "recomp_saves_auto_sync",
                "notify_updates",
                "notify_jobs",
                "notify_save_errors",
                "local_rom_dirs",
                "cleanup_whitelist",
                "setup_wizard_completed",
            },
        )
        settings_path = self.settings_dir / "settings.json"
        self.assertEqual(stat.S_IMODE(settings_path.stat().st_mode), 0o600)
        stored = json.loads(settings_path.read_text())
        self.assertTrue(stored["romm_api_token"].startswith("tok-"))
        self.assertEqual(stored["romm_api_token_origin"], romm_origin(self.romm_server.base_url))
        self.assertNotIn("secret", settings_path.read_text())
        dumped = json.dumps(snap)
        self.assertNotIn(stored["romm_api_token"], dumped)
        self.assertNotIn("secret", dumped)
        candidate = next(c for c in snap["candidates"] if c["id"] == "newgame")
        self.assertIn("romm", candidate["matches"][0]["source"] + "romm")
        self.assertEqual(candidate["selected_path"], "romm://10/New Game (USA).sfc")
        self.assertEqual(candidate["matches"][0]["source"], "romm")
        self.assertTrue(candidate["matches"][0]["downloadable"])
        self.assertIn("romm", snap["launcher"]["roms_source"])
        self.assertEqual(len(candidate["matches"]), 2)

    def test_install_from_romm_downloads_and_installs(self):
        service = self.make_service()
        snap = self.sign_in(service)
        candidate = next(c for c in snap["candidates"] if c["id"] == "newgame")
        job = service.start_install("newgame", candidate["selected_path"], add_to_steam=False)
        done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "done", done)
        downloaded = self.rom_dirs / "snes" / "New Game (USA).sfc"
        self.assertEqual(downloaded.read_bytes(), b"rom-data-new")
        lib = json.loads((self.data_dir / "library.json").read_text())
        entry = lib["installed"]["newgame"]
        self.assertEqual(entry["setup_inputs"], {"game": str(downloaded)})
        self.assertEqual((Path(entry["path"]) / "built.txt").read_bytes(), b"rom-data-new")
        self.assertTrue(downloaded.exists())
        self.assertTrue(any("Downloading New Game (USA).sfc" in line for line in done["log"]))
        # Library remains valid and the installed candidate is gone after refresh.
        after = service.refresh()
        self.assertNotIn("newgame", {c["id"] for c in after["candidates"]})

    def test_install_from_romm_downloads_into_local_esde_library(self):
        service = self.make_service()
        self.sign_in(service)
        local_root = self.root / "local-library"
        snap = service.save_settings({"local_rom_dirs": [str(local_root)]})
        self.assertEqual(snap["settings"]["local_rom_dirs"], [str(local_root)])
        candidate = next(c for c in snap["candidates"] if c["id"] == "newgame")
        job = service.start_install("newgame", candidate["selected_path"], add_to_steam=False)
        done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "done", done)
        downloaded = local_root / "snes" / "New Game (USA).sfc"
        self.assertEqual(downloaded.read_bytes(), b"rom-data-new")
        after = service.get_snapshot()
        self.assertEqual(after["local_roms"]["count"], 1)
        self.assertEqual(after["local_roms"]["scan"][0]["games"], 1)
        self.assertEqual(after["local_roms"]["scan"][0]["systems"].get("snes"), 1)
        listing = service.list_install_games()
        # The installed candidate is filtered from Install, but the downloaded
        # file is now part of the local library.
        self.assertEqual(after["local_roms"]["dirs"], [str(local_root)])
        self.assertEqual(listing["local_rom_dirs"], [str(local_root)])

    def test_install_uses_selected_romm_match_and_custom_download_dir(self):
        service = self.make_service()
        snap = self.sign_in(service)
        candidate = next(c for c in snap["candidates"] if c["id"] == "newgame")
        eu = next(m for m in candidate["matches"] if m["path"].endswith("New Game (Europe).sfc"))
        custom = self.root / "custom-roms"
        snap2 = service.save_settings({"romm_download_dir": str(custom)})
        self.assertEqual(snap2["romm"]["download_dir"], str(custom))
        self.assertIn("newgame", {c["id"] for c in snap2["candidates"]})
        snap3 = service.refresh()
        candidate = next(c for c in snap3["candidates"] if c["id"] == "newgame")
        job = service.start_install("newgame", eu["path"], add_to_steam=False)
        done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "done", done)
        self.assertEqual((custom / "New Game (Europe).sfc").read_bytes(), b"rom-data-new-eu")
        self.assertFalse((self.rom_dirs / "snes" / "New Game (Europe).sfc").exists())
        lib = json.loads((self.data_dir / "library.json").read_text())
        self.assertEqual(
            lib["installed"]["newgame"]["setup_inputs"]["game"],
            str(custom / "New Game (Europe).sfc"),
        )

    def test_install_downloads_main_romm_dlc_and_update_inputs(self):
        manifest = make_manifest()
        manifest["inputs"].extend(
            [
                {"id": "dlc", "label": "DLC", "role": "dlc", "formats": [{"type": "file", "extensions": ["sfc"]}]},
                {"id": "update", "label": "Update", "role": "update", "formats": [{"type": "file", "extensions": ["sfc"]}]},
            ]
        )
        zip_bytes = make_release_zip("v1.0.0", manifest=manifest)
        asset = self.release_server.asset("Extra-v1.0.0-linux-x64.zip", zip_bytes)
        self.release_server.catalog["apps"].append(
            {
                "id": "extra",
                "name": "Extra",
                "game": "New Game",
                "origin": "snes",
                "repo": "acme/extra",
                "author": "Acme",
                "systems": ["linux"],
                "assets": {"linux": "Extra-*-linux-x64.zip"},
                "tag": "v1.0.0",
                "version": "1.0.0",
                "launcher": manifest,
                "launcher_from": "release",
            }
        )
        self.release_server.releases["acme/extra"] = [
            {
                "tag_name": "v1.0.0",
                "name": "Extra 1.0.0",
                "published_at": "2026-12-20T10:00:00Z",
                "prerelease": False,
                "draft": False,
                "body": "",
                "assets": [asset],
            }
        ]
        self.romm_server.add_rom(
            40,
            name="New Game [DLC]",
            fs_name="New Game [DLC].sfc",
            platform_id=1,
            data=b"dlc-data",
        )
        self.romm_server.add_rom(
            41,
            name="New Game (Update)",
            fs_name="New Game (Update).sfc",
            platform_id=1,
            data=b"update-data",
        )
        service = self.make_service()
        snap = self.sign_in(service)
        candidate = next(c for c in snap["candidates"] if c["id"] == "extra")
        self.assertTrue(candidate["supported"], candidate.get("unsupported_reason"))
        inputs = {item["id"]: item for item in candidate["inputs"]}
        self.assertEqual(set(inputs), {"game", "dlc", "update"})
        self.assertEqual(inputs["game"]["selected_path"], "romm://10/New Game (USA).sfc")
        self.assertEqual(inputs["dlc"]["selected_path"], "romm://40/New Game [DLC].sfc")
        self.assertEqual(inputs["update"]["selected_path"], "romm://41/New Game (Update).sfc")
        paths = {key: value["selected_path"] for key, value in inputs.items()}
        job = service.start_install(
            "extra", paths["game"], input_paths=paths, add_to_steam=False
        )
        done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "done", done)
        self.assertEqual((self.rom_dirs / "snes" / "New Game (USA).sfc").read_bytes(), b"rom-data-new")
        self.assertEqual((self.rom_dirs / "snes" / "New Game [DLC].sfc").read_bytes(), b"dlc-data")
        self.assertEqual((self.rom_dirs / "snes" / "New Game (Update).sfc").read_bytes(), b"update-data")
        lib = json.loads((self.data_dir / "library.json").read_text())
        entry = lib["installed"]["extra"]
        self.assertEqual(
            entry["setup_inputs"],
            {
                "game": str(self.rom_dirs / "snes" / "New Game (USA).sfc"),
                "dlc": str(self.rom_dirs / "snes" / "New Game [DLC].sfc"),
                "update": str(self.rom_dirs / "snes" / "New Game (Update).sfc"),
            },
        )
        self.assertEqual((Path(entry["path"]) / "built.txt").read_bytes(), b"rom-data-new")

    def test_local_rom_preferred_over_duplicate_romm_entry(self):
        local_file = self.rom_dirs / "New Game (USA).sfc"
        local_file.write_bytes(b"local-rom-data")
        self.write_library(
            [
                {
                    "path": str(local_file),
                    "system": "snes",
                    "title": "New Game (USA)",
                    "region": "US",
                    "size": local_file.stat().st_size,
                }
            ]
        )
        service = self.make_service()
        snap = self.sign_in(service)
        candidate = next(c for c in snap["candidates"] if c["id"] == "newgame")
        self.assertEqual(candidate["selected_path"], str(local_file))
        self.assertEqual(candidate["matches"][0]["source"], "local")
        self.assertTrue(all(m["source"] == "local" for m in candidate["matches"] if m["path"].endswith("New Game (USA).sfc")))
        job = service.start_install("newgame", candidate["selected_path"], add_to_steam=False)
        done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "done", done)
        self.assertFalse(any("/content/" in r["path"] for r in self.romm_server.requests))
        lib = json.loads((self.data_dir / "library.json").read_text())
        self.assertEqual((Path(lib["installed"]["newgame"]["path"]) / "built.txt").read_bytes(), b"local-rom-data")

    def test_multifile_rom_download_error_is_reported_and_not_installed(self):
        self.romm_server.add_rom(
            99,
            name="Multi Game",
            fs_name="Multi Game (USA).zip",
            platform_id=1,
            data=b"zipdata",
            has_multiple_files=True,
        )
        service = self.make_service()
        snap = self.sign_in(service)
        candidate = next(c for c in snap["candidates"] if c["id"] == "newgame")
        job = service.start_install("newgame", "romm://99/Multi Game (USA).zip", add_to_steam=False)
        done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "error", done)
        self.assertIn("multiple files", done["error"])
        lib = json.loads((self.data_dir / "library.json").read_text())
        self.assertEqual(lib["installed"], {})
        self.assertEqual(list(self.rom_dirs.glob("Multi Game*")), [])
        self.assertNotIn("tok-", done["error"] or "")
        self.assertTrue(candidate)

    def test_token_and_pairing_sign_in_and_sign_out(self):
        service = self.make_service()
        self.romm_server.add_token("pasted-token-123")
        snap = service.romm_sign_in_token("pasted-token-123", self.romm_server.base_url)
        self.assertTrue(snap["romm"]["signed_in"])
        self.assertEqual(snap["romm"]["user"], "alice")
        stored = json.loads((self.settings_dir / "settings.json").read_text())
        self.assertEqual(stored["romm_api_token"], "pasted-token-123")
        self.assertTrue(list((self.settings_dir / "cache").glob("romm-*.json")))
        snap = service.romm_sign_out()
        self.assertFalse(snap["romm"]["signed_in"])
        self.assertFalse(any(c["id"] == "newgame" for c in snap["candidates"]))
        self.assertEqual(list((self.settings_dir / "cache").glob("romm-*.json")), [])
        stored = json.loads((self.settings_dir / "settings.json").read_text())
        self.assertEqual(stored["romm_api_token"], "")
        self.assertEqual(stored["romm_api_token_origin"], "")

        self.romm_server.pairing_codes["XYZ789"] = {"username": "alice", "scopes": []}
        snap = service.romm_sign_in_pairing("xyz-789", self.romm_server.base_url)
        self.assertTrue(snap["romm"]["signed_in"])
        stored = json.loads((self.settings_dir / "settings.json").read_text())
        self.assertTrue(stored["romm_api_token"].startswith("tok-pair-"))
        with self.assertRaises(RommAuthError):
            service.romm_sign_in_pairing("NOPE", self.romm_server.base_url)

    def test_failed_sign_in_does_not_store_token(self):
        service = self.make_service()
        with self.assertRaises(RommAuthError):
            service.romm_sign_in_password("alice", "wrong", self.romm_server.base_url)
        snap = service.get_snapshot()
        self.assertFalse(snap["romm"]["signed_in"])
        self.assertFalse((self.settings_dir / "settings.json").exists())
        self.romm_server.version = "5.4.0"
        with self.assertRaises(RommVersionError):
            service.romm_sign_in_password("alice", "secret", self.romm_server.base_url)
        self.assertFalse((self.settings_dir / "settings.json").exists())
        self.assertEqual(self.romm_server.created_tokens, [])
        with self.assertRaises(RommConfigError):
            service.romm_sign_in_token("  ", self.romm_server.base_url)

    def test_url_change_clears_token_and_invalid_url_keeps_settings(self):
        service = self.make_service()
        self.sign_in(service)
        stored_token = json.loads((self.settings_dir / "settings.json").read_text())["romm_api_token"]
        same = service.save_settings({"romm_url": self.romm_server.base_url + "/"})
        self.assertTrue(same["romm"]["signed_in"])
        self.assertEqual(
            json.loads((self.settings_dir / "settings.json").read_text())["romm_api_token"], stored_token
        )
        with self.assertRaises(RommConfigError):
            service.save_settings({"romm_url": "ftp://bad"})
        stored = json.loads((self.settings_dir / "settings.json").read_text())
        self.assertEqual(stored["romm_api_token"], stored_token)
        changed = service.save_settings({"romm_url": "http://127.0.0.1:9"})
        self.assertFalse(changed["romm"]["signed_in"])
        self.assertTrue(changed["romm"]["configured"])
        stored = json.loads((self.settings_dir / "settings.json").read_text())
        self.assertEqual(stored["romm_api_token"], "")
        self.assertEqual(stored["romm_user"], "")
        self.assertFalse(any(c["id"] == "newgame" for c in changed["candidates"]))
        self.assertEqual(list((self.settings_dir / "cache").glob("romm-*.json")), [])

    def test_tampered_token_origin_is_detected_and_not_sent(self):
        service = self.make_service()
        self.sign_in(service)
        settings_path = self.settings_dir / "settings.json"
        data = json.loads(settings_path.read_text())
        data["romm_api_token_origin"] = "https://other.example:443"
        settings_path.write_text(json.dumps(data))
        service2 = self.make_service()
        self.romm_server.requests.clear()
        snap = service2.get_snapshot()
        self.assertFalse(snap["romm"]["signed_in"])
        snap = service2.refresh()
        self.assertIn("different server", snap["romm"]["error"] or "")
        self.assertFalse(any(c["id"] == "newgame" for c in snap["candidates"]))
        # The mismatch is detected client-side: no token was sent anywhere.
        self.assertTrue(all(r["authorization"] == "" for r in self.romm_server.requests))
        self.assertFalse(any(r["path"] == "/api/platforms" for r in self.romm_server.requests))

    def test_offline_refresh_uses_cache_and_keeps_local_function(self):
        service = self.make_service()
        self.sign_in(service)
        cache_files = list((self.settings_dir / "cache").glob("romm-*.json"))
        self.assertEqual(len(cache_files), 1)
        self.romm_server.heartbeat_status = 503
        self.romm_server.platforms_status = 503
        snap = service.refresh(force=True)
        self.assertTrue(snap["romm"]["signed_in"])
        self.assertTrue(snap["romm"]["offline"])
        self.assertTrue(snap["romm"]["from_cache"])
        self.assertIn("503", snap["romm"]["error"] or "")
        self.assertEqual(snap["romm"]["roms"], 2)
        candidate = next(c for c in snap["candidates"] if c["id"] == "newgame")
        self.assertEqual(candidate["matches"][0]["source"], "romm")

    def test_install_requires_stored_token_for_remote_path(self):
        service = self.make_service()
        service.refresh()
        with self.assertRaises(RommAuthError):
            service.start_install("newgame", "romm://10/New Game (USA).sfc", add_to_steam=False)
        self.assertEqual(self.romm_server.created_tokens, [])

    def test_install_job_cancelled_during_romm_download_cleans_part(self):
        big = b"z" * (512 * 1024)
        rom = self.romm_server.add_rom(
            50, name="New Game (USA)", fs_name="New Game (USA).sfc", platform_id=1, data=big
        )
        rom["sha1_hash"] = hashlib.sha1(big).hexdigest()
        # Replace the server content for rom 10 so the candidate downloads big data.
        self.romm_server.contents[(10, "New Game (USA).sfc")] = big
        self.romm_server.rom_detail_override[10] = dict(rom)
        self.romm_server.rom_detail_override[10]["id"] = 10
        self.romm_server.rom_detail_override[10]["fs_name"] = "New Game (USA).sfc"
        self.romm_server.slow_download_delay = 0.03
        self.romm_server.slow_download_chunk = 64 * 1024
        service = self.make_service()
        snap = self.sign_in(service)
        candidate = next(c for c in snap["candidates"] if c["id"] == "newgame")
        job = service.start_install("newgame", candidate["selected_path"], add_to_steam=False)
        self.assertTrue(self.romm_server.download_started.wait(10))
        service.cancel_job(job["id"])
        done = self.wait_job(service, job["id"])
        self.assertIn(done["state"], ("cancelled", "error"), done)
        self.assertFalse((self.rom_dirs / "New Game (USA).sfc").exists())
        self.assertEqual(list(self.rom_dirs.glob(".*recompdeck-part")), [])
        lib = json.loads((self.data_dir / "library.json").read_text())
        self.assertEqual(lib["installed"], {})


if __name__ == "__main__":
    unittest.main()
