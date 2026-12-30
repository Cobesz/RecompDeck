import tempfile
import unittest
import zlib
from pathlib import Path

from recompdeck import candidates, dumpcheck, manifest, roms


class DumpCheckTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.root = Path(self.td.name)
        self.data = (b"ALADDIN-SNES-TEST-" * 8192)  # 163840 bytes, multiple of 1024
        self.crc = f"{zlib.crc32(self.data) & 0xFFFFFFFF:08x}"
        self.dumps = [
            {
                "name": "Test Game (USA) (Headerless .sfc)",
                "crc32": self.crc,
                "size": len(self.data),
            }
        ]

    def test_matches_headerless_and_headered_snes_and_rejects_wrong_dump(self):
        plain = self.root / "game.sfc"
        plain.write_bytes(self.data)
        result = dumpcheck.check_local(plain, self.dumps)
        self.assertEqual(result.status, "match")
        self.assertEqual(result.matched.name, "Test Game (USA) (Headerless .sfc)")

        smc = self.root / "game.smc"
        smc.write_bytes(self.data)
        self.assertEqual(dumpcheck.check_local(smc, self.dumps).status, "match")

        headered = self.root / "headered.smc"
        headered.write_bytes(b"\0" * 512 + self.data)
        self.assertEqual((headered.stat().st_size % 1024), 512)
        self.assertEqual(dumpcheck.check_local(headered, self.dumps).status, "match")

        wrong = self.root / "wrong.sfc"
        wrong.write_bytes(b"X" * len(self.data))
        bad = dumpcheck.check_local(wrong, self.dumps)
        self.assertEqual(bad.status, "mismatch")
        message = dumpcheck.mismatch_message(wrong.name, bad)
        self.assertIn("not a supported ROM dump", message)
        self.assertIn(self.crc, message)
        self.assertIn("Test Game (USA) (Headerless .sfc)", message)

    def test_matches_headerless_nes_with_ines_header(self):
        payload = b"NES-PAYLOAD-" * 20
        crc = f"{zlib.crc32(payload) & 0xFFFFFFFF:08x}"
        dumps = [{"name": "Test NES (USA) headerless", "crc32": crc, "size": len(payload)}]
        rom = self.root / "game.nes"
        rom.write_bytes(b"NES\x1a" + b"\0" * 12 + payload)
        self.assertEqual(dumpcheck.check_local(rom, dumps).status, "match")
        self.assertEqual(dumpcheck.check_romm_entry(
            {"size": len(payload), "romm_hashes": {"crc32": crc.upper()}}, dumps
        ).status, "match")

    def test_romm_cached_hashes_match_mismatch_and_unknown(self):
        entry = {
            "name": "game.smc",
            "size": len(self.data),
            "romm_hashes": {"crc32": self.crc, "md5": "0" * 32},
        }
        self.assertEqual(dumpcheck.check_romm_entry(entry, self.dumps).status, "match")
        bad_entry = {**entry, "romm_hashes": {"crc32": "deadbeef"}}
        self.assertEqual(dumpcheck.check_romm_entry(bad_entry, self.dumps).status, "mismatch")
        unknown_entry = {"size": len(self.data), "romm_hashes": {}}
        self.assertEqual(dumpcheck.check_romm_entry(unknown_entry, self.dumps).status, "unknown")

    def test_leading_possessive_title_matches_short_rom_name(self):
        self.assertTrue(
            roms.matches(
                "Disney's Aladdin",
                {"title": "Aladdin (U) [!]", "path": "/roms/Aladdin (U) [!].smc", "system": "snes"},
            )
        )
        self.assertFalse(
            roms.matches(
                "Disney's Aladdin",
                {"title": "Aladdin 2", "path": "/roms/Aladdin 2.smc", "system": "snes"},
            )
        )

    def test_catalog_ours_profile_is_used_for_easy_setup(self):
        entry = {
            "id": "dusklight",
            "tag": "v2.0.3",
            "ours": {
                "tag": "v2.0.3",
                "profile": {
                    "format": 1,
                    "game": {"kind": "iso", "label": "Your disc image"},
                    "start": {"program": ["game"], "args": ["--dvd", "{game}"]},
                },
            },
        }
        raw = manifest.manifest_from_catalog(entry, "v2.0.3")
        self.assertIsInstance(raw, dict)
        profile = manifest.parse_profile(raw)
        self.assertTrue(profile.easy_setup())
        self.assertIsNone(profile.install_blocker())
        # Empty or unusable launcher fields must not shadow ours.profile.
        entry_with_empty_launcher = {
            **entry,
            "launcher": {},
            "launcher_for": {"linux": {}},
        }
        raw_again = manifest.manifest_from_catalog(entry_with_empty_launcher, "v2.0.3")
        self.assertIsInstance(raw_again, dict)
        self.assertTrue(manifest.parse_profile(raw_again).easy_setup())
        app = {
            "id": "dusklight",
            "name": "Dusklight",
            "game": "The Legend of Zelda: Twilight Princess",
            "origin": "gc",
            "repo": "TwilightRealm/dusklight",
            "systems": ["linux"],
            "assets": {"linux": "Dusklight-*-linux-x86_64.AppImage"},
            "tag": "v2.0.3",
            "ours": entry["ours"],
            "launcher": {},
            "launcher_for": {"linux": {}},
        }
        rom = {
            "path": "romm://1/The Legend of Zelda - Twilight Princess.iso",
            "name": "The Legend of Zelda - Twilight Princess.iso",
            "title": "The Legend of Zelda: Twilight Princess",
            "system": "gc",
            "size": 100,
            "source": "romm",
            "romm_id": 1,
        }
        found = candidates.find_candidates({"apps": [app]}, [rom], set())
        self.assertEqual(len(found), 1)
        self.assertTrue(found[0]["supported"])
        self.assertTrue(found[0]["easy_install"])
        self.assertFalse(found[0]["dump_mismatch"])

    def test_candidate_includes_downloads_and_playability_stats(self):
        app = {
            "id": "statsgame",
            "name": "Stats Game",
            "game": "Aladdin",
            "origin": "snes",
            "repo": "acme/statsgame",
            "systems": ["linux"],
            "assets": {"linux": "Stats-*-linux.zip"},
            "downloads": 1699088,
            "released_at": "2026-12-26T15:55:49Z",
            "launcher": {
                "format": 1,
                "game": {"kind": "iso", "label": "ROM"},
                "start": {"program": ["game"]},
            },
        }
        rom = {
            "path": "romm://1/Aladdin (U) [!].smc",
            "name": "Aladdin (U) [!].smc",
            "title": "Disney's Aladdin",
            "system": "snes",
            "size": 12,
            "source": "romm",
            "romm_id": 1,
        }
        found = candidates.find_candidates(
            {"apps": [app]},
            [rom],
            set(),
            play_scores={"statsgame": {"score": 99, "score_n": 1334, "all": 97}},
        )
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["downloads"], 1699088)
        self.assertEqual(found[0]["play_score"], 99)
        self.assertEqual(found[0]["play_score_count"], 1334)
        self.assertEqual(found[0]["released_at"], "2026-12-26T15:55:49Z")

    def test_candidate_update_date_falls_back_to_released_date(self):
        app = {
            "id": "datestats",
            "name": "Date Stats",
            "game": "Aladdin",
            "origin": "snes",
            "repo": "acme/datestats",
            "systems": ["linux"],
            "assets": {"linux": "DateStats-*-linux.zip"},
            "released": "2025-03-04",
            "launcher": {
                "format": 1,
                "game": {"kind": "iso", "label": "ROM"},
                "start": {"program": ["game"]},
            },
        }
        rom = {
            "path": "romm://1/Aladdin (U) [!].smc",
            "name": "Aladdin (U) [!].smc",
            "title": "Disney's Aladdin",
            "system": "snes",
            "size": 12,
            "source": "romm",
            "romm_id": 1,
        }
        found = candidates.find_candidates({"apps": [app]}, [rom], set())
        self.assertEqual(found[0]["released_at"], "2025-03-04")

    def test_candidates_select_matching_dump_and_explain_mismatch(self):
        expected = f"{zlib.crc32(self.data) & 0xFFFFFFFF:08x}"
        app = {
            "id": "dumpgame",
            "name": "Dump Game",
            "game": "Aladdin",
            "origin": "snes",
            "repo": "acme/dumpgame",
            "systems": ["linux"],
            "assets": {"linux": "DumpGame-*-linux-x64.zip"},
            "tag": "v1.0.0",
            "launcher": {
                "format": 1,
                "game": {
                    "kind": "iso",
                    "label": "Your legal USA ROM",
                    "dumps": [
                        {"name": "Aladdin (USA) (Headerless .sfc)", "crc32": expected, "size": len(self.data)}
                    ],
                },
                "start": {"program": ["game"], "args": ["--rom", "{game}"]},
            },
        }
        us = {
            "path": "romm://1/Aladdin (U) [!].smc",
            "name": "Aladdin (U) [!].smc",
            "title": "Disney's Aladdin",
            "system": "snes",
            "region": "US",
            "size": len(self.data),
            "source": "romm",
            "romm_id": 1,
            "romm_hashes": {"crc32": expected},
        }
        eu = {
            "path": "romm://2/Aladdin (E).smc",
            "name": "Aladdin (E).smc",
            "title": "Disney's Aladdin",
            "system": "snes",
            "region": "Europe",
            "size": len(self.data),
            "source": "romm",
            "romm_id": 2,
            "romm_hashes": {"crc32": "44ff6e78"},
        }
        both = candidates.find_candidates({"apps": [app]}, [us, eu], set())
        self.assertEqual(len(both), 1)
        self.assertTrue(both[0]["supported"])
        self.assertTrue(both[0]["easy_install"])
        self.assertEqual(both[0]["selected_path"], us["path"])
        self.assertEqual([m["path"] for m in both[0]["matches"]], [us["path"]])

        only_eu = candidates.find_candidates({"apps": [app]}, [eu], set())
        self.assertEqual(len(only_eu), 1)
        self.assertFalse(only_eu[0]["supported"])
        self.assertFalse(only_eu[0]["easy_install"])
        reason = only_eu[0]["unsupported_reason"] or ""
        self.assertIn("not a supported ROM dump", reason)
        self.assertIn(expected, reason)
        self.assertIn("Aladdin (E).smc", reason)


if __name__ == "__main__":
    unittest.main()
