import tempfile
import unittest
from pathlib import Path

from recompdeck import roms


class RomMatchTests(unittest.TestCase):
    def test_words_ignore_brackets_and_noise(self):
        self.assertEqual(roms.words("The Legend of Zelda - Majora's Mask (USA)"), ["legend", "zelda", "majoras", "mask"])

    def test_name_match_and_sequel_guard(self):
        rom = {"path": "/roms/Gears of War (USA).iso", "system": "x360", "title": "Gears of War (USA)"}
        self.assertTrue(roms.matches("Gears of War", rom))
        self.assertFalse(roms.matches("Gears of War 2", rom))
        rom2 = {"path": "/roms/Gears of War 2 (USA).iso", "system": "x360", "title": "Gears of War 2 (USA)"}
        self.assertTrue(roms.matches("Gears of War 2", rom2))

    def test_disc_part_does_not_count_as_sequel(self):
        rom = {"path": "/roms/Game (Disc 2).iso", "system": "ps2", "title": "Game (Disc 2)"}
        self.assertTrue(roms.matches("Game", rom))
        self.assertEqual(roms.part_of("Game (Disc 2)"), {"kind": "game", "disc": 2})

    def test_display_title_strips_rom_filename_tags(self):
        self.assertEqual(roms.display_title("ActRaiser (U) [!]"), "ActRaiser")
        self.assertEqual(
            roms.display_title("Final Fantasy - Mystic Quest (U) (V1.1)"),
            "Final Fantasy - Mystic Quest",
        )
        self.assertEqual(roms.display_title("Golden Sun (USA, Europe)"), "Golden Sun")
        self.assertEqual(roms.display_title("Game [DLC] (USA)"), "Game")
        self.assertEqual(roms.display_title("Game (Disc 1)"), "Game")
        self.assertEqual(roms.display_title("(USA)"), "(USA)")

    def test_extra_package_detection(self):
        self.assertEqual(roms.part_of("Game [UPD].nsp")["kind"], "update")
        self.assertEqual(roms.part_of("Game (DLC).nsp")["kind"], "dlc")
        self.assertEqual(roms.part_of("Game (USA).iso")["kind"], "game")

    def test_fits_console_rules(self):
        self.assertTrue(roms.fits({"path": "x.z64", "system": "n64"}, "n64"))
        self.assertFalse(roms.fits({"path": "x.z64", "system": "n64"}, "snes"))
        self.assertTrue(roms.fits({"path": "x.gb", "system": "gb"}, "gbc"))
        self.assertTrue(roms.fits({"path": "x.nup", "system": "switch2"}, "switch"))
        self.assertTrue(roms.fits({"path": "x.nup", "system": "switch2"}, "switch2"))
        self.assertFalse(roms.fits({"path": "x.iso", "system": ""}, "n64"))

    def test_conflicting_romm_title_and_filename_do_not_match_track_as_another_game(self):
        rom = {
            "path": "romm://44/Breath of Fire III (USA) (Track 2).bin",
            "name": "Breath of Fire III (USA) (Track 2).bin",
            "title": "Resident Evil 2",
            "system": "ps1",
        }
        self.assertTrue(roms.matches("Resident Evil 2", rom))
        self.assertFalse(roms.matches("Breath of Fire III", rom))
        self.assertEqual(roms.identity_word_sets(rom), [{"resident", "evil", "2"}])

    def test_best_match_prefers_game_over_update_and_us_region(self):
        app = {"id": "game", "game": "Game", "origin": "snes"}
        found = roms.files_of(
            app,
            [
                {"path": "/r/Game (Europe).sfc", "system": "snes", "title": "Game (Europe)", "region": "Europe", "size": 1},
                {"path": "/r/Game (USA).sfc", "system": "snes", "title": "Game (USA)", "region": "US", "size": 1},
            ],
        )
        self.assertEqual(len(found), 2)
        best, all_files = roms.match_best(app, found)
        self.assertEqual(best["path"], "/r/Game (USA).sfc")
        self.assertEqual(len(all_files), 2)

    def test_scan_basic_finds_roms_and_n64_header(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "snes").mkdir()
            (root / "snes" / "My Game (USA).sfc").write_bytes(b"x" * 128)
            head = bytearray(0x40)
            head[:4] = b"\x80\x37\x12\x40"
            head[0x20:0x34] = b"ZELDA TEST".ljust(0x14, b" ")
            head[0x3B:0x3F] = b"NZSE"
            head[0x3E] = ord("E")
            (root / "zelda.z64").write_bytes(bytes(head) + b"\0" * 64)
            found = roms.scan_basic([td])
            by_name = {Path(r["path"]).name: r for r in found}
            self.assertIn("My Game (USA).sfc", by_name)
            self.assertEqual(by_name["My Game (USA).sfc"]["title"], "My Game")
            self.assertEqual(by_name["My Game (USA).sfc"]["system"], "snes")
            self.assertEqual(by_name["zelda.z64"]["system"], "n64")
            self.assertEqual(by_name["zelda.z64"]["title"], "ZELDA TEST")
            self.assertEqual(by_name["zelda.z64"]["region"], "US")


if __name__ == "__main__":
    unittest.main()
