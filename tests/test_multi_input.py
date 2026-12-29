import json
import tempfile
import unittest
from pathlib import Path

from recompdeck.candidates import find_candidates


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


if __name__ == "__main__":
    unittest.main()
