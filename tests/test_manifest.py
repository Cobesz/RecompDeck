import tempfile
import unittest
from pathlib import Path

from recompdeck import install_engine, manifest
from recompdeck.errors import SetupError, UnsupportedProfile


class ManifestTests(unittest.TestCase):
    def test_parse_named_input_and_expand(self):
        raw = {
            "format": 1,
            "inputs": [
                {
                    "id": "game",
                    "label": "Your game",
                    "role": "game",
                    "formats": [{"type": "file", "extensions": ["sfc"]}],
                }
            ],
            "prepare": {
                "program": ["builder"],
                "args": ["--game={input:game}", "--profile", "{install}/profile", "--data={data}"],
                "env": {"GAME_PATH": "{input:game}", "DATA_DIR": "{data}"},
                "done": ["{install}/built.ok"],
            },
        }
        p = manifest.parse_profile(raw)
        self.assertIsNone(p.install_blocker())
        main = p.main_input()
        self.assertIsNotNone(main)
        install = Path("/tmp/install")
        game = Path("/roms/game.sfc")
        args = manifest.expand_args(
            p.prepare.args, install=install, game=game, inputs={"game": game}
        )
        self.assertEqual(
            args,
            ["--game=/roms/game.sfc", "--profile", "/tmp/install/profile", "--data=/tmp/install/recompdata"],
        )
        env = manifest.expand_env(p.prepare.env, install=install, game=game, inputs={"game": game})
        self.assertEqual(env["GAME_PATH"], "/roms/game.sfc")
        self.assertEqual(env["DATA_DIR"], "/tmp/install/recompdata")
        self.assertEqual(manifest.done_paths(p.prepare, install), [Path("/tmp/install/built.ok")])

    def test_missing_optional_input_drops_argument(self):
        args = manifest.expand_args(
            ["--game={input:game}", "--dlc={input:dlc}"],
            install=Path("/i"),
            game=Path("/r/game.nsp"),
            inputs={"game": Path("/r/game.nsp")},
        )
        self.assertEqual(args, ["--game=/r/game.nsp"])

    def test_easy_setup_requires_start_and_required_game_or_disc(self):
        with_start = manifest.parse_profile(
            {
                "format": 1,
                "inputs": [
                    {"id": "game", "label": "Game", "formats": [{"type": "file", "extensions": ["sfc"]}]}
                ],
                "start": {"program": ["game"]},
            }
        )
        self.assertTrue(with_start.easy_setup())
        legacy = manifest.parse_profile(
            {
                "format": 1,
                "game": {"kind": "folder", "label": "Game folder"},
                "start": {"program": ["game"]},
            }
        )
        self.assertTrue(legacy.easy_setup())
        no_start = manifest.parse_profile(
            {
                "format": 1,
                "inputs": [
                    {"id": "game", "label": "Game", "formats": [{"type": "file", "extensions": ["sfc"]}]}
                ],
            }
        )
        self.assertFalse(no_start.easy_setup())
        optional_only = manifest.parse_profile(
            {
                "format": 1,
                "inputs": [
                    {
                        "id": "game",
                        "label": "Game",
                        "optional": True,
                        "formats": [{"type": "file", "extensions": ["sfc"]}],
                    }
                ],
                "start": {"program": ["game"]},
            }
        )
        self.assertFalse(optional_only.easy_setup())

    def test_legacy_game_field_is_lifted(self):
        raw = {
            "format": 1,
            "game": {"kind": "folder", "label": "Your game folder"},
            "start": {"program": ["game"]},
        }
        p = manifest.parse_profile(raw)
        self.assertEqual(p.main_input().id, "game")
        self.assertEqual(p.main_input().formats[0].kind, "folder")
        self.assertIsNotNone(p.start)

    def test_key_input_is_supported_and_active_requires_works(self):
        raw = {
            "format": 1,
            "inputs": [
                {
                    "id": "game",
                    "label": "Game",
                    "role": "game",
                    "formats": [
                        {"type": "file", "extensions": ["nup"]},
                        {"type": "file", "extensions": ["nsp"], "requires": ["prod"]},
                    ],
                },
                {"id": "prod", "label": "prod.keys", "role": "key", "formats": [{"type": "file", "extensions": ["keys"]}]},
            ],
        }
        p = manifest.parse_profile(raw)
        self.assertIsNone(p.install_blocker())
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            nup = root / "game.nup"
            nsp = root / "game.nsp"
            keys = root / "prod.keys"
            for f in (nup, nsp, keys):
                f.write_bytes(b"x")
            self.assertEqual(p.active_input_ids({"game": nup}), {"game"})
            self.assertEqual(
                p.active_input_ids({"game": nsp, "prod": keys}),
                {"game", "prod"},
            )
            self.assertEqual(
                [i.id for i in p.active_required({"game": nsp})],
                ["game", "prod"],
            )

    def test_multiple_required_discs_are_supported(self):
        raw = {
            "format": 1,
            "inputs": [
                {"id": "disc1", "label": "Disc 1", "role": "disc", "formats": [{"type": "file", "extensions": ["iso"]}]},
                {"id": "disc2", "label": "Disc 2", "role": "disc", "formats": [{"type": "file", "extensions": ["iso"]}]},
            ],
        }
        p = manifest.parse_profile(raw)
        self.assertIsNone(p.install_blocker())

    def test_extract_supported_and_shared_key_still_reported(self):
        extract_raw = {
            "format": 1,
            "inputs": [
                {"id": "game", "label": "Game", "role": "game", "formats": [{"type": "file", "extensions": ["iso"]}], "extract": "xdvdfs", "into": "assets"}
            ],
        }
        p = manifest.parse_profile(extract_raw)
        self.assertIsNone(p.install_blocker())
        self.assertTrue(p.needs_setup())
        unknown_raw = {
            "format": 1,
            "inputs": [
                {"id": "game", "label": "Game", "role": "game", "formats": [{"type": "file", "extensions": ["iso"]}], "extract": "rar"}
            ],
        }
        self.assertIn("unknown extraction type", manifest.parse_profile(unknown_raw).install_blocker())
        shared_raw = {
            "format": 1,
            "inputs": [
                {"id": "game", "label": "Game", "role": "game", "formats": [{"type": "file", "extensions": ["iso"]}]},
                {"id": "key", "label": "Common key", "role": "key", "shared": "wiiu.common-key"},
            ],
        }
        shared_profile = manifest.parse_profile(shared_raw)
        self.assertIsNone(shared_profile.install_blocker())
        key_spec = shared_profile.input("key")
        self.assertTrue(key_spec.picked)
        self.assertEqual(key_spec.shared_key, "wiiu.common-key")
        self.assertEqual(key_spec.formats[0].extensions, ["key", "keys", "txt"])
        unknown_shared = manifest.parse_profile(
            {
                "format": 1,
                "inputs": [
                    {"id": "game", "label": "Game", "role": "game", "formats": [{"type": "file", "extensions": ["iso"]}]},
                    {"id": "key", "label": "Key", "role": "key", "shared": "unknown.keys"},
                ],
            }
        )
        self.assertIn("shared key", unknown_shared.install_blocker())

    def test_options_default_and_license(self):
        raw = {
            "format": 1,
            "inputs": [],
            "prepare": {
                "program": ["build.sh"],
                "args": [],
                "options": [
                    {"id": "a", "label": "A", "args": ["--a"], "default": True},
                    {"id": "dlss", "label": "DLSS", "gpu": "nvidia", "args": ["--dlss"], "license": {"name": "x"}},
                ],
            },
        }
        p = manifest.parse_profile(raw)
        self.assertIsNone(p.install_blocker())
        self.assertEqual(manifest.option_args(p.prepare, {}, os_name="linux", brands=set()), ["--a"])
        self.assertEqual(
            manifest.option_args(p.prepare, {"dlss": True}, os_name="linux", brands={"nvidia"}),
            ["--a", "--dlss"],
        )
        public = manifest.prepare_options_public(p, os_name="linux", brands=set())
        self.assertEqual([o["id"] for o in public], ["a"])
        public_nvidia = manifest.prepare_options_public(p, os_name="linux", brands={"nvidia"})
        self.assertEqual([o["id"] for o in public_nvidia], ["a", "dlss"])
        self.assertEqual(public_nvidia[1]["license"], {"name": "x"})
        self.assertFalse(public_nvidia[1]["default"])
        self.assertEqual(public_nvidia[1]["gpu"], "nvidia")
        self.assertEqual(public_nvidia[1]["os"], [])

    def test_catalog_manifest_selection(self):
        entry = {
            "tag": "v1",
            "launcher": {"format": 1, "n": 1},
            "launcher_for": {"linux": {"format": 1, "n": 2}},
        }
        self.assertEqual(manifest.manifest_from_catalog(entry, "v1")["n"], 1)
        entry2 = {"tag": "v2", "launcher": None, "launcher_for": {"linux": {"format": 1, "n": 2}}}
        self.assertEqual(manifest.manifest_from_catalog(entry2, "v1")["n"], 2)


    def test_game_pack_scopes_inputs_and_expands_game_args(self):
        raw = {
            "format": 1,
            "inputs": [
                {"id": "rom-red", "label": "Red ROM", "optional": True, "formats": [{"type": "file", "extensions": ["gb"]}]},
                {"id": "rom-blue", "label": "Blue ROM", "optional": True, "formats": [{"type": "file", "extensions": ["gb"]}]},
                {"id": "common", "label": "Common", "role": "other", "optional": True, "formats": [{"type": "file", "extensions": ["txt"]}]},
            ],
            "games": [
                {"id": "red", "name": "Pokemon Red", "inputs": ["rom-red"], "args": ["--game=red", "--rom={input:rom-red}"]},
                {"id": "blue", "name": "Pokemon Blue", "inputs": ["rom-blue"], "args": ["--game=blue", "--rom={input:rom-blue}"]},
            ],
            "start": {"program": ["game"], "args": ["--shared", "{input:common}"]},
        }
        p = manifest.parse_profile(raw)
        self.assertIsNone(p.install_blocker())
        self.assertTrue(p.is_pack())
        self.assertEqual([g.id for g in p.game_groups()[0]], ["red"])
        red = p.game("red")
        blue = p.scoped_for_game("blue")
        self.assertIsNotNone(red)
        self.assertIsNotNone(blue)
        self.assertEqual([i.id for i in blue.inputs], ["rom-blue", "common"])
        self.assertFalse(blue.input("rom-blue").optional)
        install = Path("/tmp/install")
        rom = Path("/roms/blue.gb")
        args = manifest.expand_args(
            p.game_start_args(red),
            install=install,
            game=None,
            inputs={"rom-red": Path("/roms/red.gb"), "common": Path("/c.txt")},
        )
        self.assertEqual(args, ["--shared", "/c.txt", "--game=red", "--rom=/roms/red.gb"])
        bad = {
            "format": 1,
            "inputs": [{"id": "a", "label": "A", "formats": [{"type": "file", "extensions": ["gb"]}]}],
            "games": [
                {"id": "one", "name": "One", "inputs": ["a"]},
                {"id": "two", "name": "Two", "inputs": ["missing"]},
            ],
            "start": {"program": ["game"]},
        }
        # Unknown game input references in catalog metadata do not block the profile.
        self.assertIsNone(manifest.parse_profile(bad).install_blocker())

    def test_destination_input_is_supported(self):
        p = manifest.parse_profile(
            {
                "format": 1,
                "inputs": [
                    {
                        "id": "rom",
                        "label": "ROM",
                        "formats": [{"type": "file", "extensions": ["gba"]}],
                        "destination": "ROMs/Game.gba",
                    }
                ],
                "start": {"program": ["game"]},
            }
        )
        self.assertIsNone(p.install_blocker())
        self.assertTrue(p.needs_setup())
        unsafe = manifest.parse_profile(
            {
                "format": 1,
                "inputs": [
                    {
                        "id": "rom",
                        "label": "ROM",
                        "formats": [{"type": "file", "extensions": ["gba"]}],
                        "destination": "../escape.gba",
                    }
                ],
                "start": {"program": ["game"]},
            }
        )
        self.assertIn("unsafe destination", unsafe.install_blocker())

    def test_required_prepare_options_are_supported_and_validated(self):
        raw = {
            "format": 1,
            "inputs": [
                {"id": "game", "label": "Game", "role": "game", "formats": [{"type": "file", "extensions": ["nup"]}]}
            ],
            "prepare": {
                "program": ["build.sh"],
                "options": [
                    {"id": "zig", "label": "Zig compiler", "args": ["--fetch-zig"], "required": True},
                    {
                        "id": "sdk",
                        "label": "Vendor SDK",
                        "args": ["--accept-license"],
                        "license": {"name": "Vendor license", "url": "https://example.invalid"},
                        "required": True,
                    },
                    {"id": "windows_only", "label": "Windows tools", "os": ["windows"], "required": True},
                ],
            },
            "start": {"program": ["game"]},
        }
        p = manifest.parse_profile(raw)
        self.assertIsNone(p.install_blocker())
        self.assertTrue(p.easy_setup())
        self.assertEqual([o.id for o in p.missing_required_options({})], ["sdk"])
        self.assertEqual(
            [o.id for o in p.missing_required_options({"zig": True, "sdk": True})], []
        )
        self.assertEqual([o.id for o in p.missing_required_options({"zig": False, "sdk": True})], ["zig"])
        public = {o["id"]: o for o in manifest.prepare_options_public(p, os_name="linux", brands=set())}
        self.assertEqual(set(public), {"zig", "sdk"})
        self.assertTrue(public["zig"]["default"])
        self.assertTrue(public["zig"]["required"])
        self.assertFalse(public["sdk"]["default"])
        self.assertTrue(public["sdk"]["required"])
        self.assertEqual(
            manifest.option_args(p.prepare, {}, os_name="linux", brands=set()), ["--fetch-zig"]
        )

    def test_into_input_is_supported_and_validated(self):
        p = manifest.parse_profile(
            {
                "format": 1,
                "inputs": [
                    {
                        "id": "game",
                        "label": "Game",
                        "role": "game",
                        "formats": [{"type": "file", "extensions": ["z64"]}],
                        "into": "assets",
                        "name": "game.z64",
                    }
                ],
                "start": {"program": ["game"]},
            }
        )
        self.assertIsNone(p.install_blocker())
        self.assertTrue(p.needs_setup())
        self.assertTrue(p.easy_setup())
        unsafe_into = manifest.parse_profile(
            {
                "format": 1,
                "inputs": [
                    {
                        "id": "game",
                        "label": "Game",
                        "role": "game",
                        "formats": [{"type": "file", "extensions": ["z64"]}],
                        "into": "../escape",
                    }
                ],
                "start": {"program": ["game"]},
            }
        )
        self.assertIn("unsafe into", unsafe_into.install_blocker())
        unsafe_name = manifest.parse_profile(
            {
                "format": 1,
                "inputs": [
                    {
                        "id": "game",
                        "label": "Game",
                        "role": "game",
                        "formats": [{"type": "file", "extensions": ["z64"]}],
                        "name": "a/b.z64",
                    }
                ],
                "start": {"program": ["game"]},
            }
        )
        self.assertIn("unsafe file name", unsafe_name.install_blocker())

    def test_legacy_shared_switch_keys_and_game_update_are_supported(self):
        p = manifest.parse_profile(
            {
                "format": 1,
                "inputs": [
                    {"id": "game", "label": "Game", "role": "game", "formats": [{"type": "file", "extensions": ["nsp"]}]},
                    {"id": "keys", "label": "Your prod.keys", "role": "key", "shared": "switch.prod-keys"},
                ],
                "start": {"program": ["game"]},
            }
        )
        self.assertIsNone(p.install_blocker())
        self.assertTrue(p.easy_setup())
        key = p.input("keys")
        self.assertTrue(key.picked)
        self.assertEqual(key.shared, "")
        self.assertEqual(key.formats[0].extensions, ["keys"])

        legacy = manifest.parse_profile(
            {
                "format": 1,
                "game": {
                    "kind": "iso",
                    "label": "Your disc",
                    "update": {
                        "into": "update",
                        "label": "Your update",
                        "accepts": "file",
                        "optional": True,
                        "name": "update.bin",
                        "sha256": "a" * 64,
                    },
                },
                "start": {"program": ["game"]},
            }
        )
        self.assertIsNone(legacy.install_blocker())
        self.assertTrue(legacy.easy_setup())
        update = legacy.input("update")
        self.assertIsNotNone(update)
        self.assertEqual(update.role, "update")
        self.assertTrue(update.optional)
        self.assertEqual(update.into, "update")
        self.assertEqual(update.name, "update.bin")
        self.assertEqual(update.sha256, "a" * 64)

    def test_wiiu_common_key_is_validated_and_stored_for_recomp_launcher(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            library = root / "data" / "library.json"
            library.parent.mkdir(parents=True)
            spec = manifest.parse_profile(
                {
                    "format": 1,
                    "inputs": [
                        {"id": "common", "label": "Wii U common key", "role": "key", "shared": "wiiu.common-key"}
                    ],
                }
            ).input("common")
            assert spec is not None
            good = root / "common.key"
            good.write_bytes(bytes(range(16)))
            install_engine._store_shared_key(library, spec, good, None)
            stored = library.parent / "shared-keys" / "wiiu.common-key" / "common.key"
            self.assertEqual(stored.read_bytes(), bytes(range(16)))
            hex_key = root / "common.txt"
            hex_key.write_text("00112233445566778899aabbccddeeff\n", encoding="utf-8")
            install_engine._store_shared_key(library, spec, hex_key, None)
            self.assertEqual(stored.read_bytes(), hex_key.read_bytes())
            bad = root / "bad.key"
            bad.write_text("not a key", encoding="utf-8")
            with self.assertRaises(SetupError) as ctx:
                install_engine._store_shared_key(library, spec, bad, None)
            self.assertIn("16 bytes or 32 hexadecimal", str(ctx.exception))

    def test_invalid_format_rejected(self):
        with self.assertRaises(UnsupportedProfile):
            manifest.parse_profile({"format": 99})


if __name__ == "__main__":
    unittest.main()
