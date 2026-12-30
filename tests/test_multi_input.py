import json
import tempfile
import unittest
from pathlib import Path

from recompdeck.candidates import find_candidates
from recompdeck.catalog import normalize_catalog


def manifest(inputs, prepare=None):
    raw = {"format": 1, "inputs": inputs}
    if prepare:
        raw["prepare"] = prepare
    return raw


class MultiInputCandidateTests(unittest.TestCase):
    def test_two_discs_are_matched_separately(self):
        app = {
            "id": "twodisc",
            "name": "Two Disc Game",
            "game": "Two Disc Game",
            "origin": "ps2",
            "repo": "acme/twodisc",
            "systems": ["linux"],
            "assets": {"linux": "TwoDisc-*-linux.AppImage"},
            "tag": "v1",
            "launcher": manifest(
                [
                    {"id": "disc1", "label": "Disc 1", "role": "disc", "formats": [{"type": "file", "extensions": ["iso"]}]},
                    {"id": "disc2", "label": "Disc 2", "role": "disc", "formats": [{"type": "file", "extensions": ["iso"]}]},
                ]
            ),
            "launcher_from": "release",
        }
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            d1 = root / "Two Disc Game (Disc 1).iso"
            d2 = root / "Two Disc Game (Disc 2).iso"
            d1.write_bytes(b"1")
            d2.write_bytes(b"2")
            roms = [
                {"path": str(d2), "system": "ps2", "title": "Two Disc Game (Disc 2)", "region": "", "size": 1},
                {"path": str(d1), "system": "ps2", "title": "Two Disc Game (Disc 1)", "region": "", "size": 1},
            ]
            cands = find_candidates({"apps": [app]}, roms, set())
            self.assertEqual(len(cands), 1)
            cand = cands[0]
            self.assertTrue(cand["supported"], cand.get("unsupported_reason"))
            inputs = {i["id"]: i for i in cand["inputs"]}
            self.assertEqual(set(inputs), {"disc1", "disc2"})
            self.assertEqual(inputs["disc1"]["selected_path"], str(d1))
            self.assertEqual(inputs["disc2"]["selected_path"], str(d2))

    def test_required_key_is_activated_by_requires_and_found_in_aux_files(self):
        app = {
            "id": "keyed",
            "name": "Keyed Game",
            "game": "Keyed Game",
            "origin": "switch",
            "repo": "acme/keyed",
            "systems": ["linux"],
            "assets": {"linux": "Keyed-*-linux.AppImage"},
            "tag": "v1",
            "launcher": manifest(
                [
                    {
                        "id": "game",
                        "label": "Game",
                        "role": "game",
                        "formats": [
                            {"type": "file", "extensions": ["nup"]},
                            {"type": "file", "extensions": ["nsp"], "requires": ["prod"]},
                        ],
                    },
                    {"id": "prod", "label": "Your prod.keys", "role": "key", "formats": [{"type": "file", "extensions": ["keys"]}]},
                ]
            ),
            "launcher_from": "release",
        }
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            nsp = root / "Keyed Game (USA).nsp"
            nsp.write_bytes(b"nsp")
            keys = root / "prod.keys"
            keys.write_bytes(b"keys")
            roms = [{"path": str(nsp), "system": "switch", "title": "Keyed Game (USA)", "region": "US", "size": 3}]
            without_keys = find_candidates({"apps": [app]}, roms, set(), aux_files=[])
            self.assertEqual(len(without_keys), 1)
            self.assertFalse(without_keys[0]["supported"])
            self.assertIn("prod.keys", without_keys[0]["unsupported_reason"])
            with_keys = find_candidates(
                {"apps": [app]}, roms, set(), aux_files=[{"path": str(keys), "name": "prod.keys", "size": 4}]
            )
            self.assertTrue(with_keys[0]["supported"], with_keys[0].get("unsupported_reason"))
            inputs = {i["id"]: i for i in with_keys[0]["inputs"]}
            self.assertEqual(set(inputs), {"game", "prod"})
            self.assertEqual(inputs["prod"]["selected_path"], str(keys))

    def test_dlc_input_matches_extra_package_file(self):
        app = {
            "id": "withdlc",
            "name": "Brave Quest",
            "game": "Brave Quest",
            "origin": "switch",
            "repo": "acme/withdlc",
            "systems": ["linux"],
            "assets": {"linux": "BraveQuest-*-linux.AppImage"},
            "tag": "v1",
            "launcher": manifest(
                [
                    {"id": "game", "label": "Game", "role": "game", "formats": [{"type": "file", "extensions": ["nsp"]}]},
                    {"id": "dlc", "label": "Uitbreiding", "role": "dlc", "formats": [{"type": "file", "extensions": ["nsp"]}]},
                ]
            ),
            "launcher_from": "release",
        }
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            game = root / "Brave Quest (USA).nsp"
            dlc = root / "Brave Quest [DLC].nsp"
            game.write_bytes(b"game")
            dlc.write_bytes(b"dlc")
            roms = [
                {"path": str(game), "system": "switch", "title": "Brave Quest (USA)", "region": "US", "size": 4},
                {"path": str(dlc), "system": "switch", "title": "Brave Quest [DLC]", "region": "US", "size": 3},
            ]
            cands = find_candidates({"apps": [app]}, roms, set())
            self.assertEqual(len(cands), 1)
            self.assertTrue(cands[0]["supported"], cands[0].get("unsupported_reason"))
            inputs = {i["id"]: i for i in cands[0]["inputs"]}
            self.assertEqual(inputs["game"]["selected_path"], str(game))
            self.assertEqual(inputs["dlc"]["selected_path"], str(dlc))


class PackAndCatalogCandidateTests(unittest.TestCase):
    def _shared_pack(self, app_id, origin, game_titles, extensions):
        return {
            "id": app_id,
            "name": app_id,
            "game": " / ".join(game_titles),
            "origin": origin,
            "repo": f"acme/{app_id}",
            "systems": ["linux"],
            "assets": {"linux": f"{app_id}-*.zip"},
            "tag": "v1",
            "launcher_from": "release",
            "launcher": {
                "format": 1,
                "inputs": [
                    {
                        "id": "game",
                        "label": "Game files",
                        "role": "game",
                        "formats": [{"type": "file", "extensions": extensions}],
                    }
                ],
                "games": [
                    {"id": f"g{index}", "name": title, "args": [f"--game={index}"]}
                    for index, title in enumerate(game_titles, 1)
                ],
                "start": {"program": ["runner"], "args": ["{input:game}"]},
            },
        }

    def test_shared_input_packs_only_match_their_own_games(self):
        polygonizer = self._shared_pack(
            "polygonizer-arcade-lan", "arcade", ["500 GP", "Ace Driver"], ["zip"]
        )
        gba_rom = {
            "path": "/roms/gba/Golden Sun (USA).gba",
            "system": "gba",
            "title": "Golden Sun (USA)",
        }
        self.assertEqual(find_candidates({"apps": [polygonizer]}, [gba_rom], set()), [])

        with tempfile.TemporaryDirectory() as td:
            arcade_rom_path = Path(td) / "500 GP.zip"
            arcade_rom_path.write_bytes(b"zip")
            arcade_rom = {
                "path": str(arcade_rom_path),
                "system": "arcade",
                "title": "500 GP",
            }
            candidates = find_candidates({"apps": [polygonizer]}, [arcade_rom], set())
        self.assertEqual([c.get("game_id") for c in candidates], ["g1"])

        country_box = self._shared_pack(
            "country-box", "switch", ["Donkey Kong Country Returns HD", "Donkey Kong Country: Tropical Freeze"], ["xci"]
        )
        baten_rom = {
            "path": "/roms/switch/Baten Kaitos I & II HD Remaster.xci",
            "system": "switch",
            "title": "Baten Kaitos I & II HD Remaster",
        }
        self.assertEqual(find_candidates({"apps": [country_box]}, [baten_rom], set()), [])

    def test_other_origin_single_app_matches_by_title_not_console(self):
        app = {
            "id": "sawgod",
            "name": "SawGod",
            "game": "The Final Fantasy Legend",
            "origin": "other",
            "repo": "acme/sawgod",
            "systems": ["linux"],
            "assets": {"linux": "SawGod-*.zip"},
            "tag": "v1",
            "launcher_from": "release",
            "launcher": manifest(
                [
                    {
                        "id": "game",
                        "label": "Game Boy ROM",
                        "role": "game",
                        "formats": [{"type": "file", "extensions": ["gb"]}],
                    }
                ]
            ),
        }
        with tempfile.TemporaryDirectory() as td:
            rom_path = Path(td) / "Final Fantasy Legend, The (USA).gb"
            rom_path.write_bytes(b"rom")
            rom = {
                "path": str(rom_path),
                "system": "gb",
                "title": "Final Fantasy Legend, The (USA)",
            }
            cands = find_candidates({"apps": [app]}, [rom], set())
        self.assertEqual([c["id"] for c in cands], ["sawgod"])
        unrelated = {
            "path": "/roms/gba/Golden Sun (USA).gba",
            "system": "gba",
            "title": "Golden Sun (USA)",
        }
        self.assertEqual(find_candidates({"apps": [app]}, [unrelated], set()), [])

    def test_shared_pack_does_not_assign_golden_sun_to_lost_age(self):
        pack = self._shared_pack("gba-pack", "gba", ["Golden Sun", "Mario Golf"], ["gba"])
        lost_age = {
            "path": "/roms/gba/Golden Sun - The Lost Age (USA).gba",
            "system": "gba",
            "title": "Golden Sun: The Lost Age",
        }
        self.assertEqual(find_candidates({"apps": [pack]}, [lost_age], set()), [])
        golden_sun = {
            "path": "/roms/gba/Golden Sun (USA).gba",
            "system": "gba",
            "title": "Golden Sun",
        }
        with tempfile.TemporaryDirectory() as td:
            p1 = Path(td) / "Golden Sun (USA).gba"
            p1.write_bytes(b"rom")
            golden_sun["path"] = str(p1)
            candidates = find_candidates({"apps": [pack]}, [golden_sun], set())
        self.assertEqual([c.get("game_id") for c in candidates], ["g1"])

    def test_conflicting_romm_title_is_not_attached_to_other_game(self):
        app = {
            "id": "bof3",
            "name": "Breath of Fire III",
            "game": "Breath of Fire III",
            "origin": "ps1",
            "repo": "acme/bof3",
            "systems": ["linux"],
            "assets": {"linux": "bof3-*.zip"},
            "tag": "v1",
            "launcher_from": "release",
            "launcher": manifest(
                [
                    {
                        "id": "game",
                        "label": "Disc",
                        "role": "game",
                        "formats": [{"type": "file", "extensions": ["cue"]}],
                    }
                ]
            ),
        }
        roms = [
            {
                "path": "romm://44/Breath of Fire III (USA) (Track 2).bin",
                "name": "Breath of Fire III (USA) (Track 2).bin",
                "title": "Resident Evil 2",
                "system": "ps1",
                "source": "romm",
                "romm_id": 44,
                "region": "US",
                "size": 1,
            },
            {
                "path": "romm://45/Breath of Fire III (USA).cue",
                "name": "Breath of Fire III (USA).cue",
                "title": "Breath of Fire III",
                "system": "ps1",
                "source": "romm",
                "romm_id": 45,
                "region": "US",
                "size": 1,
            },
        ]
        cands = find_candidates({"apps": [app]}, roms, set())
        self.assertEqual(len(cands), 1)
        paths = {m["path"] for m in cands[0]["matches"]}
        self.assertIn("romm://45/Breath of Fire III (USA).cue", paths)
        self.assertNotIn("romm://44/Breath of Fire III (USA) (Track 2).bin", paths)

    def test_apps_min_adds_longshot_for_switch2_roms(self):
        catalog = normalize_catalog(
            {
                "apps": [],
                "apps_min": [
                    {
                        "min": "0.90.0-beta.44",
                        "apps": [
                            {
                                "id": "longshot",
                                "name": "Longshot",
                                "game": "The Legend of Zelda: Ocarina of Time",
                                "origin": "switch2",
                                "repo": "git.magicbean.dev/MagicBeanDev/Longshot",
                                "host": "forgejo",
                                "systems": ["windows", "linux"],
                                "assets": {"linux": "longshot-builder-*-linux-x64-recomplauncher.zip"},
                                "tag": "v4.3.1",
                                "version": "4.3.1",
                                "launcher": manifest(
                                    [
                                        {
                                            "id": "game",
                                            "label": "Game dump",
                                            "role": "game",
                                            "formats": [{"type": "file", "extensions": ["nup"]}],
                                        }
                                    ]
                                ),
                            }
                        ],
                    }
                ],
            }
        )
        self.assertEqual([a["id"] for a in catalog["apps"]], ["longshot"])
        rom = {
            "path": "/roms/switch2/The Legend of Zelda - Ocarina of Time.nup",
            "system": "switch2",
            "title": "The Legend of Zelda: Ocarina of Time",
        }
        cands = find_candidates(catalog, [rom], set())
        self.assertEqual([c["id"] for c in cands], ["longshot"])
        self.assertEqual(cands[0]["repo"], "forgejo:git.magicbean.dev/MagicBeanDev/Longshot")


if __name__ == "__main__":
    unittest.main()
