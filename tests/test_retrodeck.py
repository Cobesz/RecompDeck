import json
import os
import shlex
import shutil
import stat
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from recompdeck import emulation, retrodeck, steam
from recompdeck.errors import RecompDeckError, RommAuthError, SteamError
from recompdeck.service import RecompService
from recompdeck.steam import (
    EMULATION_MARKER_PREFIX,
    STEAM_TAG,
    add_emulation_to_steam,
    emulation_marker,
    emulation_marker_ids,
    parse_vdf,
    remove_emulation_from_steam,
    tender_shortcut_names,
)
from tests.fake_romm import FakeRommServer, make_romm_library
from tests.test_integration import FakeReleaseServer, make_release_zip


ES_SYSTEMS_XML = """<?xml version="1.0"?>
<systemList>
  <system>
    <name>snes</name>
    <fullname>Super Nintendo</fullname>
    <path>%ROMPATH%/snes</path>
    <extension>.sfc .SFC .smc</extension>
    <command label="Snes9x">%EMULATOR_RETROARCH% -L %CORE_RETROARCH%/snes9x_libretro.so %ROM%</command>
  </system>
  <system>
    <name>gba</name>
    <fullname>Game Boy Advance</fullname>
    <path>%ROMPATH%/gba</path>
    <extension>.gba .GBA</extension>
    <command label="mGBA">%EMULATOR_RETROARCH% -L %CORE_RETROARCH%/mgba_libretro.so %ROM%</command>
  </system>
  <system>
    <name>psx</name>
    <fullname>PlayStation</fullname>
    <path>%ROMPATH%/psx</path>
    <extension>.chd .cue .m3u</extension>
  </system>
  <system>
    <name>n3ds</name>
    <fullname>Nintendo 3DS</fullname>
    <path>%ROMPATH%/n3ds</path>
    <extension>.3ds .cia</extension>
  </system>
</systemList>
"""


def make_fake_flatpak(bin_dir: Path) -> Path:
    bin_dir.mkdir(parents=True, exist_ok=True)
    path = bin_dir / "flatpak"
    path.write_text(
        "#!/usr/bin/env python3\n"
        "import json, os, sys\n"
        "log = os.environ.get('RECOMPDECK_TEST_FLATPAK_LOG')\n"
        "if log:\n"
        "    with open(log, 'a', encoding='utf-8') as fh:\n"
        "        fh.write(json.dumps(sys.argv[1:]) + '\\n')\n",
        encoding="utf-8",
    )
    os.chmod(path, 0o755)
    return path


def make_steam_root(base: Path) -> Path:
    root = base / "steam"
    (root / "userdata" / "123" / "config").mkdir(parents=True, exist_ok=True)
    return root


def make_retrodeck_tree(
    home: Path,
    *,
    systems_xml: str = ES_SYSTEMS_XML,
    roms_dir: Path | None = None,
    create_roms: bool = True,
    bundled: bool = True,
    custom_xml: str | None = None,
    settings_xml: bool = True,
    retrodeck_json: str | None = None,
) -> dict:
    config = home / ".var" / "app" / "net.retrodeck.retrodeck" / "config"
    rd_home = home / "retrodeck"
    root = roms_dir or (rd_home / "roms")
    if create_roms:
        for sub in ("snes", "gba", "psx", "n3ds"):
            (root / sub).mkdir(parents=True, exist_ok=True)
        (rd_home / "saves").mkdir(parents=True, exist_ok=True)
        (rd_home / "bios").mkdir(parents=True, exist_ok=True)
    (config / "retrodeck").mkdir(parents=True, exist_ok=True)
    if retrodeck_json is None:
        retrodeck_json = json.dumps(
            {
                "paths": {
                    "rd_home_path": str(rd_home),
                    "roms_path": str(root),
                    "saves_path": str(rd_home / "saves"),
                    "bios_path": str(rd_home / "bios"),
                }
            }
        )
    (config / "retrodeck" / "retrodeck.json").write_text(retrodeck_json, encoding="utf-8")
    if settings_xml:
        settings = config / "ES-DE" / "settings"
        settings.mkdir(parents=True, exist_ok=True)
        (settings / "es_settings.xml").write_text(
            f'<?xml version="1.0"?>\n<string name="ROMDirectory" value="{root}" />\n',
            encoding="utf-8",
        )
    if bundled:
        systems = (
            home
            / ".local"
            / "share"
            / "flatpak"
            / "app"
            / "net.retrodeck.retrodeck"
            / "current"
            / "active"
            / "files"
            / "retrodeck"
            / "components"
            / "es-de"
            / "share"
            / "es-de"
            / "resources"
            / "systems"
            / "linux"
        )
        systems.mkdir(parents=True, exist_ok=True)
        (systems / "es_systems.xml").write_text(systems_xml, encoding="utf-8")
        (systems / "es_find_rules.xml").write_text(
            """<?xml version="1.0"?>
<ruleList>
  <emulator name="RETROARCH">
    <rule type="staticpath"><entry>/app/retrodeck/components/retroarch/component_launcher.sh</entry></rule>
  </emulator>
  <core name="RETROARCH">
    <rule type="corepath"><entry>/var/config/retroarch/cores</entry></rule>
  </core>
  <emulator name="EDEN">
    <rule type="staticpath"><entry>/app/retrodeck/components/eden/component_launcher.sh</entry></rule>
  </emulator>
</ruleList>
""",
            encoding="utf-8",
        )
        retroarch_component = (
            home
            / ".local"
            / "share"
            / "flatpak"
            / "app"
            / "net.retrodeck.retrodeck"
            / "current"
            / "active"
            / "files"
            / "retrodeck"
            / "components"
            / "retroarch"
            / "component_launcher.sh"
        )
        retroarch_component.parent.mkdir(parents=True, exist_ok=True)
        retroarch_component.write_text("#!/bin/sh\n", encoding="utf-8")
        os.chmod(retroarch_component, 0o755)
        cores = home / ".var" / "app" / "net.retrodeck.retrodeck" / "config" / "retroarch" / "cores"
        cores.mkdir(parents=True, exist_ok=True)
        (cores / "snes9x_libretro.so").write_bytes(b"core")
        (cores / "mgba_libretro.so").write_bytes(b"core")
    if custom_xml is not None:
        custom = config / "ES-DE" / "custom_systems"
        custom.mkdir(parents=True, exist_ok=True)
        (custom / "es_systems.xml").write_text(custom_xml, encoding="utf-8")
    return {"config": config, "home": rd_home, "roms": root}


def shortcut_entries(steam_root: Path):
    out = []
    for account in sorted((steam_root / "userdata").iterdir()):
        if not account.name.isdigit():
            continue
        path = account / "config" / "shortcuts.vdf"
        if not path.exists():
            continue
        for key, value in parse_vdf(path.read_bytes()):
            if key.lower() != "shortcuts" or not isinstance(value, list):
                continue
            for slot, entry in value:
                out.append((account.name, slot, entry))
    return out


def entry_value(entry, key):
    for k, v in entry:
        if k.lower() == key.lower():
            return v
    return None


def write_tender_shortcut(steam_root: Path, name: str = "New Game (USA)", *, account: str = "123") -> None:
    path = steam_root / "userdata" / account / "config" / "shortcuts.vdf"
    entry = [
        ("appid", -12345),
        ("AppName", name),
        ("Exe", "/home/deck/.local/bin/tender-rom-launcher"),
        ("StartDir", "/home/deck/.local/bin"),
        ("LaunchOptions", "123456789"),
        ("tags", [("0", "Tender")]),
    ]
    top = [("shortcuts", [("0", entry)])]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(steam.write_vdf(top))


class RetroDeckParseTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.root = Path(self.td.name)

    def test_detect_missing(self):
        info = retrodeck.detect({"HOME": str(self.root)})
        self.assertFalse(info.found)
        self.assertFalse(info.ready)
        self.assertIsNone(info.error)

    def test_detect_parses_paths_settings_and_systems(self):
        home = self.root / "home"
        home.mkdir()
        tree = make_retrodeck_tree(home)
        info = retrodeck.detect({"HOME": str(home)})
        self.assertTrue(info.found)
        self.assertEqual(info.roms_dir, tree["roms"])
        self.assertEqual(info.saves_dir, tree["home"] / "saves")
        self.assertEqual(info.bios_dir, tree["home"] / "bios")
        self.assertEqual(info.home_path, tree["home"])
        self.assertEqual(set(info.systems), {"snes", "gba", "psx", "n3ds"})
        self.assertEqual(info.systems["psx"].recomp_system, "ps1")
        self.assertEqual(info.systems["n3ds"].recomp_system, "3ds")
        self.assertEqual(info.systems["snes"].folder, tree["roms"] / "snes")
        self.assertIn("sfc", info.systems["snes"].extensions)
        self.assertEqual(info.systems["snes"].extensions, ("sfc", "smc"))
        self.assertTrue(info.installed)
        self.assertTrue(info.systems["snes"].emulator_available)
        self.assertTrue(info.systems["gba"].emulator_available)
        self.assertFalse(info.systems["psx"].emulator_available)
        self.assertEqual(retrodeck.es_system_for_recomp(info, "ps1"), "psx")
        self.assertEqual(retrodeck.es_system_for_recomp(info, "3ds"), "n3ds")
        # ready depends on flatpak being available, independent from parsing.
        self.assertEqual(info.ready, info.flatpak_available)

    def test_custom_systems_overlay_adds_and_overrides(self):
        home = self.root / "home"
        home.mkdir()
        custom = """<systemList>
          <system><name>snes</name><path>%ROMPATH%/snes-custom</path><extension>.sfc .smc</extension></system>
          <system><name>gb</name><path>%ROMPATH%/gb</path><extension>.gb</extension></system>
        </systemList>"""
        tree = make_retrodeck_tree(home, custom_xml=custom)
        info = retrodeck.detect({"HOME": str(home)})
        self.assertEqual(info.systems["snes"].folder, tree["roms"] / "snes-custom")
        self.assertEqual(info.systems["snes"].extensions, ("sfc", "smc"))
        self.assertEqual(info.systems["gb"].recomp_system, "gb")
        self.assertEqual(info.systems["gb"].folder, tree["roms"] / "gb")

    def test_settings_fallback_to_retrodeck_paths(self):
        home = self.root / "home"
        home.mkdir()
        tree = make_retrodeck_tree(home, settings_xml=False)
        info = retrodeck.detect({"HOME": str(home)})
        self.assertEqual(info.roms_dir, tree["roms"])
        self.assertTrue(info.ready or not info.flatpak_available)

    def test_es_settings_parser_handles_multiple_tags_and_entities(self):
        text = (
            '<?xml version="1.0"?>\n'
            '<string name="Theme" value="x" />\n'
            '<string name="ROMDirectory" value="/home/deck/roms &amp; more" />\n'
        )
        self.assertEqual(
            retrodeck.parse_es_settings_rom_directory(text, Path("/home/deck")),
            Path("/home/deck/roms & more"),
        )
        self.assertEqual(
            retrodeck.parse_es_settings_rom_directory(
                '<string name="ROMDirectory" value="~/roms" />', Path("/home/deck")
            ),
            Path("/home/deck/roms"),
        )

    def test_invalid_retrodeck_json(self):
        home = self.root / "home"
        home.mkdir()
        make_retrodeck_tree(home, retrodeck_json="{not json")
        info = retrodeck.detect({"HOME": str(home)})
        self.assertTrue(info.found)
        self.assertFalse(info.ready)
        self.assertIn("not valid JSON", info.error or "")

    def test_invalid_systems_xml_and_outside_paths(self):
        home = self.root / "home"
        home.mkdir()
        tree = make_retrodeck_tree(home, systems_xml="<systemList><broken>")
        info = retrodeck.detect({"HOME": str(home)})
        self.assertTrue(info.found)
        self.assertFalse(info.ready)
        self.assertFalse(info.systems)
        self.assertIn("no systems", info.error or "")
        self.assertTrue(any("could not be parsed" in w for w in info.warnings))

        xml = """<systemList>
          <system><name>snes</name><path>%ROMPATH%/../outside</path><extension>.sfc</extension></system>
          <system><name>gba</name><path>%ROMPATH%/gba</path><extension>.gba</extension></system>
          <system><name>../evil</name><path>%ROMPATH%/evil</path><extension>.bin</extension></system>
        </systemList>"""
        systems, warnings = retrodeck.parse_es_systems(xml, rom_root=tree["roms"])
        self.assertIsNone(systems["snes"].folder)
        self.assertEqual(systems["gba"].folder, tree["roms"] / "gba")
        self.assertNotIn("../evil", systems)
        self.assertTrue(any("outside" in w for w in warnings))
        self.assertTrue(any("invalid name" in w for w in warnings))

    def test_missing_rom_root_and_missing_flatpak(self):
        home = self.root / "home"
        home.mkdir()
        tree = make_retrodeck_tree(home, create_roms=False)
        with mock.patch("recompdeck.retrodeck.flatpak_command", return_value=""):
            info = retrodeck.detect({"HOME": str(home), "PATH": ""})
        self.assertTrue(info.found)
        self.assertFalse(info.ready)
        self.assertIn("does not exist", info.error or "")
        self.assertIn("flatpak", info.error or "")
        self.assertFalse(info.flatpak_available)

    def test_scan_roms_filters_extensions_and_hidden(self):
        home = self.root / "home"
        home.mkdir()
        tree = make_retrodeck_tree(home)
        (tree["roms"] / "snes" / "Game A (USA).sfc").write_bytes(b"a")
        (tree["roms"] / "snes" / "Game B (Europe).SFC").write_bytes(b"bb")
        (tree["roms"] / "snes" / "Wrong.txt").write_bytes(b"no")
        (tree["roms"] / "snes" / ".hidden.sfc").write_bytes(b"no")
        (tree["roms"] / "snes" / "sub").mkdir()
        (tree["roms"] / "snes" / "sub" / "Nested.smc").write_bytes(b"nested")
        info = retrodeck.detect({"HOME": str(home)})
        scanned = retrodeck.scan_roms(info)
        by_name = {item["name"]: item for item in scanned}
        self.assertEqual(set(by_name), {"Game A (USA).sfc", "Game B (Europe).SFC", "Nested.smc"})
        self.assertEqual(by_name["Game A (USA).sfc"]["system"], "snes")
        self.assertEqual(by_name["Game A (USA).sfc"]["region"], "US")
        self.assertEqual(by_name["Game B (Europe).SFC"]["region"], "Europe")
        self.assertEqual(by_name["Nested.smc"]["title"], "Nested")

    def test_network_mount_scan_is_skipped(self):
        mounts = (
            "server:/library /var/mnt/romm cifs rw 0 0\n"
            "/dev/nvme0n1p1 /var/home ext4 rw 0 0\n"
        )
        self.assertEqual(retrodeck.mount_fstype(Path("/var/mnt/romm/library/roms"), mounts), "cifs")
        self.assertTrue(retrodeck.is_network_mount(Path("/var/mnt/romm/library/roms"), mounts))
        self.assertFalse(retrodeck.is_network_mount(Path("/var/home/cas/roms"), mounts))
        home = self.root / "home"
        home.mkdir()
        tree = make_retrodeck_tree(home)
        (tree["roms"] / "snes" / "Local.sfc").write_bytes(b"x")
        info = retrodeck.detect({"HOME": str(home)})
        with mock.patch("recompdeck.retrodeck.is_network_mount", return_value=True):
            self.assertEqual(retrodeck.scan_roms(info), [])
        # Normal local mounts still scan.
        self.assertEqual(len(retrodeck.scan_roms(info)), 1)

    def test_emulator_detection_requires_installed_emulator_and_core(self):
        xml = """<systemList>
          <system><name>snes</name><path>%ROMPATH%/snes</path><extension>.sfc</extension>
            <command>%EMULATOR_RETROARCH% -L %CORE_RETROARCH%/missing_core.so %ROM%</command></system>
          <system><name>switch</name><path>%ROMPATH%/switch</path><extension>.nsp</extension>
            <command>%EMULATOR_RYUBING% %ROM%</command>
            <command>%EMULATOR_EDEN% %ROM%</command></system>
          <system><name>switch2</name><path>%ROMPATH%/switch2</path><extension>.nup</extension>
            <command>%EMULATOR_EDEN% %ROM%</command></system>
        </systemList>"""
        rules = """<ruleList>
          <emulator name="RETROARCH"><rule type="staticpath"><entry>/app/retrodeck/components/retroarch/component_launcher.sh</entry></rule></emulator>
          <core name="RETROARCH"><rule type="corepath"><entry>/var/config/retroarch/cores</entry></rule></core>
          <emulator name="RYUBING"><rule type="staticpath"><entry>/app/retrodeck/components/ryubing/component_launcher.sh</entry></rule></emulator>
          <emulator name="EDEN"><rule type="staticpath"><entry>/app/retrodeck/components/eden/component_launcher.sh</entry></rule></emulator>
        </ruleList>"""
        home = self.root / "rules-home"
        home.mkdir()
        tree = make_retrodeck_tree(home, systems_xml=xml)
        bundled = home / ".local/share/flatpak/app/net.retrodeck.retrodeck/current/active/files/retrodeck/components/es-de/share/es-de/resources/systems/linux"
        (bundled / "es_find_rules.xml").write_text(rules, encoding="utf-8")
        # Missing core: RetroArch is installed but this system's core is not.
        info = retrodeck.detect({"HOME": str(home)})
        self.assertFalse(info.systems["snes"].emulator_available)
        # Ryubing and Eden components do not exist; switch has no emulator.
        self.assertFalse(info.systems["switch"].emulator_available)
        self.assertFalse(info.systems["switch2"].emulator_available)
        # Installing one Eden component makes both systems with an Eden command usable.
        eden = home / ".local/share/flatpak/app/net.retrodeck.retrodeck/current/active/files/retrodeck/components/eden/component_launcher.sh"
        eden.parent.mkdir(parents=True, exist_ok=True)
        eden.write_text("#!/bin/sh\n", encoding="utf-8")
        info2 = retrodeck.detect({"HOME": str(home)})
        self.assertTrue(info2.systems["switch"].emulator_available)
        self.assertTrue(info2.systems["switch2"].emulator_available)
        with mock.patch("recompdeck.retrodeck.flatpak_command", return_value=""):
            info3 = retrodeck.detect({"HOME": str(home)})
        self.assertFalse(info3.ready)
        self.assertTrue(info3.installed)
        self.assertIn("flatpak", info3.error or "")

    def test_detect_installed_but_not_configured(self):
        home = self.root / "fresh-home"
        home.mkdir()
        component = home / ".local/share/flatpak/app/net.retrodeck.retrodeck/current/active/files/retrodeck/components/es-de/share/es-de/resources/systems/linux/es_systems.xml"
        component.parent.mkdir(parents=True)
        component.write_text(ES_SYSTEMS_XML, encoding="utf-8")
        info = retrodeck.detect({"HOME": str(home)})
        self.assertTrue(info.installed)
        self.assertFalse(info.found)
        self.assertFalse(info.ready)
        self.assertIsNone(info.error)

    def test_shortcut_id_and_wrapper_safety(self):
        one = retrodeck.shortcut_id("snes", "My Game")
        self.assertEqual(one, retrodeck.shortcut_id("snes", " my   game "))
        self.assertNotEqual(one, retrodeck.shortcut_id("gba", "My Game"))
        self.assertRegex(one, r"^[a-z0-9_-]+$")
        path = self.root / "launcher.sh"
        rom = self.root / "A Game's $HOME `echo x` ; (USA).sfc"
        rom.write_bytes(b"x")
        retrodeck.write_wrapper(path, "/usr/bin/flatpak", "snes", rom)
        self.assertTrue(path.is_file())
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o700)
        text = path.read_text()
        self.assertIn("exec /usr/bin/flatpak run net.retrodeck.retrodeck -s snes ", text)
        exec_line = next(line for line in text.splitlines() if line.startswith("exec "))
        self.assertEqual(
            shlex.split(exec_line[len("exec ") :]),
            ["/usr/bin/flatpak", "run", "net.retrodeck.retrodeck", "-s", "snes", str(rom)],
        )
        self.assertIn("'\"'\"'", text)  # single quote is safely closed and reopened


class EmulationBuildTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.root = Path(self.td.name)
        home = self.root / "home"
        home.mkdir()
        self.tree = make_retrodeck_tree(home)
        self.info = retrodeck.detect({"HOME": str(home)})

    def test_grouping_matches_local_preference_and_recomp_choice(self):
        roms_list = [
            {
                "path": "/roms/New Game (Europe).sfc",
                "name": "New Game (Europe).sfc",
                "title": "New Game (Europe)",
                "system": "snes",
                "region": "Europe",
                "size": 10,
                "source": "local",
            },
            {
                "path": "romm://10/New Game (USA).sfc",
                "name": "New Game (USA).sfc",
                "title": "New Game (USA)",
                "system": "snes",
                "region": "US",
                "size": 10,
                "source": "romm",
                "romm_id": 10,
                "romm_multi_file": False,
            },
            {
                "path": "/roms/Other.sfc",
                "name": "Other.sfc",
                "title": "Other",
                "system": "snes",
                "region": "US",
                "size": 10,
                "source": "local",
            },
            {
                "path": "/roms/Unsupported.xyz",
                "name": "Unsupported.xyz",
                "title": "Unsupported",
                "system": "snes",
                "region": "US",
                "size": 10,
                "source": "local",
            },
            {
                "path": "/roms/Unknown.bin",
                "name": "Unknown.bin",
                "title": "Unknown",
                "system": "unknownsys",
                "region": "",
                "size": 10,
                "source": "local",
            },
        ]
        candidates = [
            {
                "id": "newgame",
                "name": "New Game",
                "supported": True,
                "inputs": [
                    {
                        "id": "game",
                        "selected_path": "/roms/New Game (Europe).sfc",
                        "matches": [
                            {"path": "/roms/New Game (Europe).sfc"},
                            {"path": "romm://10/New Game (USA).sfc"},
                        ],
                    }
                ],
            }
        ]
        installed = {
            "other": {
                "name": "Other",
                "setup_inputs": {"game": "/roms/Other.sfc"},
            }
        }
        games = emulation.build_games(roms_list, self.info, candidates, installed)
        by_id = {g["name"]: g for g in games}
        self.assertEqual(set(by_id), {"New Game (USA)", "Other"})
        new = by_id["New Game (USA)"]
        self.assertEqual(new["system"], "snes")
        self.assertEqual(new["retrodeck_system"], "snes")
        self.assertEqual(new["selected_path"], "romm://10/New Game (USA).sfc")
        self.assertEqual(
            [m["path"] for m in new["matches"]],
            ["romm://10/New Game (USA).sfc", "/roms/New Game (Europe).sfc"],
        )
        self.assertTrue(new["has_recomp"])
        self.assertEqual([c["id"] for c in new["recomp_candidates"]], ["newgame"])
        self.assertEqual(new["id"], retrodeck.shortcut_id("snes", "New Game (USA)"))
        other = by_id["Other"]
        self.assertTrue(other["has_recomp"])
        self.assertEqual([c["id"] for c in other["installed_recomps"]], ["other"])
        self.assertTrue(any(m.get("source") == "romm" for m in new["matches"]))

    def test_build_install_games_recomps_availability_and_installed(self):
        home = self.root / "install-home"
        home.mkdir()
        custom_switch = """<systemList>
          <system><name>switch</name><path>%ROMPATH%/switch</path><extension>.nsp</extension>
            <command>%EMULATOR_EDEN% %ROM%</command></system>
        </systemList>"""
        tree = make_retrodeck_tree(home, custom_xml=custom_switch)
        (tree["roms"] / "switch").mkdir(exist_ok=True)
        info = retrodeck.detect({"HOME": str(home)})
        self.assertTrue(info.systems["snes"].emulator_available)
        self.assertFalse(info.systems["switch"].emulator_available)
        romm_roms = [
            {
                "path": "romm://10/New Game (USA).sfc",
                "name": "New Game (USA).sfc",
                "title": "New Game (USA)",
                "system": "snes",
                "region": "US",
                "size": 12,
                "source": "romm",
                "romm_id": 10,
                "romm_file_name": "New Game (USA).sfc",
                "romm_multi_file": False,
                "platform_name": "Super Nintendo",
                "platform_slug": "snes",
                "platform_fs_slug": "snes",
            },
            {
                "path": "romm://11/New Game (Europe).sfc",
                "name": "New Game (Europe).sfc",
                "title": "New Game (Europe)",
                "system": "snes",
                "region": "Europe",
                "size": 12,
                "source": "romm",
                "romm_id": 11,
                "romm_file_name": "New Game (Europe).sfc",
                "romm_multi_file": False,
                "platform_name": "Super Nintendo",
                "platform_slug": "snes",
                "platform_fs_slug": "snes",
            },
            {
                "path": "romm://20/Switch Game (USA).nsp",
                "name": "Switch Game (USA).nsp",
                "title": "Switch Game (USA)",
                "system": "switch",
                "region": "US",
                "size": 20,
                "source": "romm",
                "romm_id": 20,
                "romm_file_name": "Switch Game (USA).nsp",
                "romm_multi_file": False,
                "platform_name": "Nintendo Switch",
                "platform_slug": "switch",
                "platform_fs_slug": "switch",
            },
        ]
        local_path = str(tree["roms"] / "snes" / "New Game (USA).sfc")
        combined = [
            *romm_roms,
            {
                "path": local_path,
                "name": "New Game (USA).sfc",
                "title": "New Game (USA)",
                "system": "snes",
                "region": "US",
                "size": 12,
                "source": "local",
                "romm_id": 10,
            },
        ]
        candidates = [
            {
                "id": "manual",
                "name": "Manual Recomp",
                "supported": True,
                "easy_install": False,
                "matches": [{"path": "romm://10/New Game (USA).sfc"}],
            },
            {
                "id": "easy",
                "name": "Easy Recomp",
                "supported": True,
                "easy_install": True,
                "inputs": [{"matches": [{"path": local_path, "romm_id": 10}]}],
            },
            {
                "id": "unsupported",
                "name": "Broken Recomp",
                "supported": False,
                "easy_install": False,
                "matches": [{"path": "romm://11/New Game (Europe).sfc"}],
            },
        ]
        groups = emulation.build_install_games(romm_roms, combined, info, candidates, {})
        by_name = {group["name"]: group for group in groups}
        self.assertEqual(set(by_name), {"New Game (USA)", "Switch Game (USA)"})
        new = by_name["New Game (USA)"]
        self.assertEqual(new["platform_name"], "Super Nintendo")
        self.assertEqual(new["system"], "snes")
        self.assertEqual(new["retrodeck_system"], "snes")
        self.assertTrue(new["emulator_available"])
        self.assertEqual(new["emulator_label"], "RetroDECK ready")
        self.assertEqual(new["matches"][0]["path"], local_path)
        self.assertEqual(new["matches"][0]["source"], "local")
        self.assertEqual([r["id"] for r in new["recomps_all"]], ["easy", "manual", "unsupported"])
        self.assertTrue(new["has_easy_recomp"])
        self.assertEqual(new["hidden_non_easy_recomps"], 2)
        switch_game = by_name["Switch Game (USA)"]
        self.assertFalse(switch_game["emulator_available"])
        self.assertEqual(switch_game["emulator_reason"], "not_installed")
        self.assertEqual(switch_game["emulator_label"], "Emulator not installed")
        # Installed recomps are flagged and therefore excluded by the service list.
        installed = {"newgame": {"game": "New Game", "origin": "snes", "setup_inputs": {}}}
        groups2 = emulation.build_install_games(romm_roms, combined, info, candidates, installed)
        new2 = next(g for g in groups2 if g["name"] == "New Game (USA)")
        self.assertTrue(new2["installed_recomp"])
        switch2 = next(g for g in groups2 if g["name"] == "Switch Game (USA)")
        self.assertFalse(switch2["installed_recomp"])

    def test_build_install_games_uses_recommended_recomp_order(self):
        path = "/roms/Sort Game.sfc"
        combined = [
            {
                "path": path,
                "name": "Sort Game.sfc",
                "title": "Sort Game",
                "system": "snes",
                "region": "US",
                "size": 10,
                "source": "local",
            }
        ]

        def candidate(
            cid,
            *,
            easy=True,
            supported=True,
            score=90,
            downloads=100,
            released_at="2026-12-29T12:00:00Z",
        ):
            return {
                "id": cid,
                "name": cid,
                "supported": supported,
                "easy_install": easy,
                "play_score": score,
                "play_score_count": 10,
                "downloads": downloads,
                "released_at": released_at,
                "matches": [{"path": path}],
            }

        candidates = [
            candidate("unsupported", easy=False, supported=False, score=100, downloads=999999),
            candidate("manual", easy=False, score=100, downloads=999999),
            candidate("easy_no_score", score=None, downloads=9999, released_at="2026-12-30T00:00:00Z"),
            candidate("easy_low_score", score=70, downloads=9999),
            candidate("easy_old", score=90, downloads=100, released_at="2024-01-01T00:00:00Z"),
            candidate("easy_recent_low", score=90, downloads=100, released_at="2026-12-29T12:00:00Z"),
            candidate("easy_recent_popular", score=90, downloads=500, released_at="2026-12-30T12:00:00Z"),
            candidate("easy_bad_date", score=90, downloads=100, released_at="not-a-date"),
        ]
        groups = emulation.build_install_games([], combined, self.info, candidates, {})
        self.assertEqual(len(groups), 1)
        self.assertEqual(
            [item["id"] for item in groups[0]["recomps_all"]],
            [
                "easy_recent_popular",
                "easy_recent_low",
                "easy_old",
                "easy_bad_date",
                "easy_low_score",
                "easy_no_score",
                "manual",
                "unsupported",
            ],
        )

    def test_shortcut_store_persistence_and_validation(self):
        store = emulation.EmulationShortcutStore(self.root / "settings")
        entry = {
            "id": "rd-snes-x-12345678",
            "name": "X",
            "system": "snes",
            "recomp_system": "snes",
            "rom_path": "/roms/x.sfc",
            "wrapper": "/settings/retrodeck-launcher/rd-snes-x-12345678.sh",
        }
        store.upsert(entry)
        self.assertEqual(stat.S_IMODE(store.path.stat().st_mode), 0o600)
        again = emulation.EmulationShortcutStore(self.root / "settings")
        self.assertEqual(again.get(entry["id"])["name"], "X")
        self.assertIsNone(again.get("missing"))
        self.assertIsNotNone(again.remove(entry["id"]))
        self.assertIsNone(again.get(entry["id"]))
        (self.root / "settings" / "emulation.json").write_text("{bad")
        broken = emulation.EmulationShortcutStore(self.root / "settings")
        self.assertEqual(broken.all(), [])

    def test_extension_check(self):
        system = self.info.systems["snes"]
        emulation.ensure_extension_ok(system, "Game.SFC")
        with self.assertRaises(RecompDeckError) as ctx:
            emulation.ensure_extension_ok(system, "Game.iso")
        self.assertIn("snes", str(ctx.exception))


class SteamEmulationTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.root = Path(self.td.name)
        self.steam = make_steam_root(self.root)
        self.env = {"HOME": str(self.root), "RECOMPDECK_STEAM_DIR": str(self.steam)}
        self.wrapper = self.root / "wrapper.sh"
        self.wrapper.write_text("#!/bin/sh\nexit 0\n")
        os.chmod(self.wrapper, 0o700)

    def test_add_update_remove_and_preserve_foreign_shortcuts(self):
        foreign_bytes, _ = steam.add_shortcut_bytes(
            None,
            recomp_id="other",
            name="Other Game",
            exe="/usr/bin/other",
            start_dir="/usr/bin",
            launch="--play other",
        )
        (self.steam / "userdata" / "123" / "config" / "shortcuts.vdf").write_bytes(foreign_bytes)
        with mock.patch("recompdeck.steam.restart_steam", return_value={"was_running": True}) as restart:
            result = add_emulation_to_steam(
                "rd-snes-mygame-12345678",
                "My Game",
                str(self.wrapper),
                env=self.env,
                restart=True,
            )
        self.assertTrue(result["restarted"])
        self.assertEqual(restart.call_count, 1)
        entries = shortcut_entries(self.steam)
        self.assertEqual(len(entries), 2)
        ours = [e for _, _, e in entries if entry_value(e, "AppName") == "My Game"]
        self.assertEqual(len(ours), 1)
        entry = ours[0]
        self.assertEqual(entry_value(entry, "LaunchOptions"), emulation_marker("rd-snes-mygame-12345678"))
        self.assertEqual(entry_value(entry, "Exe"), f'"{self.wrapper}"')
        self.assertEqual(entry_value(entry, "tags"), [("0", STEAM_TAG)])
        self.assertIn("rd-snes-mygame-12345678", emulation_marker_ids(self.steam))
        # Re-adding updates in place, even if the name or wrapper path changes.
        new_wrapper = self.root / "wrapper2.sh"
        new_wrapper.write_text("#!/bin/sh\nexit 0\n")
        with mock.patch("recompdeck.steam.restart_steam", return_value={"was_running": True}):
            add_emulation_to_steam(
                "rd-snes-mygame-12345678",
                "My Game Renamed",
                str(new_wrapper),
                env=self.env,
                restart=False,
            )
        entries = shortcut_entries(self.steam)
        self.assertEqual(len(entries), 2)
        ours = [e for _, _, e in entries if entry_value(e, "LaunchOptions") == emulation_marker("rd-snes-mygame-12345678")]
        self.assertEqual(len(ours), 1)
        self.assertEqual(entry_value(ours[0], "AppName"), "My Game Renamed")
        self.assertEqual(entry_value(ours[0], "Exe"), f'"{new_wrapper}"')
        with mock.patch("recompdeck.steam.steam_running", return_value=True), mock.patch(
            "recompdeck.steam.restart_steam", return_value={"was_running": True}
        ):
            removed = remove_emulation_from_steam(
                "rd-snes-mygame-12345678", str(new_wrapper), env=self.env, restart=True
            )
        self.assertEqual(removed["removed"], 1)
        self.assertTrue(removed["restarted"])
        entries = shortcut_entries(self.steam)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entry_value(entries[0][2], "AppName"), "Other Game")

    def test_tender_shortcut_is_detected_and_never_treated_as_ours(self):
        write_tender_shortcut(self.steam, "New Game (USA)")
        self.assertEqual(tender_shortcut_names(self.steam), {"new game (usa)"})
        self.assertEqual(emulation_marker_ids(self.steam), set())
        with self.assertRaises(SteamError) as ctx:
            preflight = __import__("recompdeck.steam", fromlist=["preflight_emulation_shortcut"]).preflight_emulation_shortcut(
                "new   game (usa)", env=self.env
            )
        self.assertIn("Tender already has", str(ctx.exception))
        with self.assertRaises(SteamError):
            add_emulation_to_steam(
                "rd-snes-new-game-12345678",
                "New Game (USA)",
                str(self.wrapper),
                env=self.env,
                restart=False,
            )
        self.assertEqual(len(shortcut_entries(self.steam)), 1)
        # Even if a stale marker-bearing entry existed without our tag, removal
        # must not touch Tender's shortcut.
        removed = remove_emulation_from_steam(
            "rd-snes-new-game-12345678", str(self.wrapper), env=self.env, restart=False
        )
        self.assertEqual(removed["removed"], 0)
        self.assertEqual(len(shortcut_entries(self.steam)), 1)
        self.assertEqual(entry_value(shortcut_entries(self.steam)[0][2], "AppName"), "New Game (USA)")

    def test_no_steam_accounts_error(self):
        empty = self.root / "empty-steam"
        (empty / "userdata").mkdir(parents=True)
        env = {"HOME": str(self.root), "RECOMPDECK_STEAM_DIR": str(empty)}
        with self.assertRaises(SteamError) as ctx:
            add_emulation_to_steam("rd-x", "Game", str(self.wrapper), env=env, restart=False)
        self.assertIn("Sign in to Steam", str(ctx.exception))


class ServiceRetroDeckInstallTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.root = Path(self.td.name)
        self.home = self.root / "home"
        self.home.mkdir()
        self.bin_dir = self.root / "bin"
        self.bin_dir.mkdir()
        self.log_file = self.root / "flatpak.log"
        self.flatpak = self.bin_dir / "flatpak"
        self.flatpak.write_text(
            "#!/usr/bin/env python3\n"
            "import json, os, sys\n"
            "from pathlib import Path\n"
            "log = os.environ.get('RECOMPDECK_TEST_FLATPAK_LOG')\n"
            "if log:\n"
            "    with open(log, 'a', encoding='utf-8') as fh:\n"
            "        fh.write(json.dumps(sys.argv[1:]) + '\\n')\n"
            "args = sys.argv[1:]\n"
            "if args[:1] == ['remote-add']:\n"
            "    print('Configured Flathub', flush=True)\n"
            "elif args[:1] == ['install']:\n"
            "    print('Installing 25%', flush=True)\n"
            "    print('Installing 100%', flush=True)\n"
            "    files = Path(os.environ['HOME']) / '.local/share/flatpak/app/net.retrodeck.retrodeck/current/active/files'\n"
            "    files.mkdir(parents=True, exist_ok=True)\n",
            encoding="utf-8",
        )
        os.chmod(self.flatpak, 0o755)
        self.settings_dir = self.root / "settings"
        self.runtime_dir = self.root / "runtime"
        self.data_dir = self.root / "data"
        self.data_dir.mkdir()

        def user_bases(env, home=None):
            env = dict(env)
            home_path = Path(home) if home is not None else Path(env.get("HOME") or os.path.expanduser("~"))
            bases = []
            xdg = env.get("XDG_DATA_HOME", "").strip()
            if xdg:
                bases.append(Path(xdg) / "flatpak" / "app")
            bases.append(home_path / ".local" / "share" / "flatpak" / "app")
            return bases

        patcher = mock.patch("recompdeck.retrodeck.flatpak_app_bases", side_effect=user_bases)
        patcher.start()
        self.addCleanup(patcher.stop)

    def make_service(self, **env_extra):
        env = dict(os.environ)
        env.update(
            {
                "HOME": str(self.home),
                "PATH": f"{self.bin_dir}{os.pathsep}{env.get('PATH', '')}",
                "RECOMPDECK_DATA_DIR": str(self.data_dir),
                "RECOMPDECK_TEST_FLATPAK_LOG": str(self.log_file),
            }
        )
        env.update(env_extra)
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

    def wait_job(self, service, job_id, timeout=20):
        deadline = time.time() + timeout
        while time.time() < deadline:
            job = service.jobs.get(job_id, include_log=True)
            if job and job["state"] in ("done", "error", "cancelled"):
                return job
            time.sleep(0.05)
        self.fail(f"job {job_id} did not finish: {service.jobs.get(job_id)}")

    def test_install_retrodeck_from_flathub_and_open(self):
        service = self.make_service()
        snap = service.refresh()
        self.assertFalse(snap["retrodeck"]["installed"])
        self.assertFalse(snap["retrodeck"]["ready"])
        job = service.start_retrodeck_install()
        done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "done", done)
        self.assertEqual(done["kind"], "retrodeck-install")
        calls = [json.loads(line) for line in self.log_file.read_text().splitlines()]
        self.assertEqual(calls[0][:4], ["remote-add", "--user", "--if-not-exists", "flathub"])
        self.assertEqual(
            calls[1],
            ["install", "--user", "-y", "--noninteractive", "flathub", "net.retrodeck.retrodeck"],
        )
        self.assertTrue(any("Installing RetroDECK from Flathub" in line for line in done["log"]))
        self.assertTrue(done["result"]["installed"])
        self.assertFalse(done["result"]["ready"])
        snap2 = service.get_snapshot()
        self.assertTrue(snap2["retrodeck"]["installed"])
        self.assertFalse(snap2["retrodeck"]["ready"])
        with self.assertRaises(RecompDeckError):
            service.start_retrodeck_install()
        with mock.patch("recompdeck.retrodeck.subprocess.Popen") as popen:
            result = service.open_retrodeck()
        self.assertTrue(result["launched"])
        self.assertEqual(
            popen.call_args.args[0],
            [str(self.flatpak), "run", "net.retrodeck.retrodeck"],
        )
        self.assertTrue(popen.call_args.kwargs["start_new_session"])

    def test_install_retrodeck_failure_and_missing_flatpak(self):
        failing = self.bin_dir / "flatpak"
        failing.write_text(
            "#!/usr/bin/env python3\n"
            "import sys\n"
            "if sys.argv[1:2] == ['install']:\n"
            "    print('error: network failed', flush=True)\n"
            "    sys.exit(3)\n",
            encoding="utf-8",
        )
        os.chmod(failing, 0o755)
        service = self.make_service()
        service.refresh()
        job = service.start_retrodeck_install()
        done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "error", done)
        self.assertIn("exit code 3", done["error"] or "")
        self.assertIn("network failed", done["error"] or "")
        self.assertFalse(service.get_snapshot()["retrodeck"]["installed"])
        with mock.patch("recompdeck.retrodeck.flatpak_command", return_value=""):
            service2 = self.make_service()
            service2._refresh_retrodeck()
            missing_job = service2.start_retrodeck_install()
            missing_done = self.wait_job(service2, missing_job["id"])
            self.assertEqual(missing_done["state"], "error", missing_done)
            self.assertIn("flatpak", (missing_done["error"] or "").lower())
            with self.assertRaises(RecompDeckError):
                service2.open_retrodeck()

    def test_retroarch_cores_symlinked_to_flatpak_app_resolve(self):
        home = self.root / "symlink-home"
        home.mkdir()
        tree = make_retrodeck_tree(home)
        config = home / ".var/app/net.retrodeck.retrodeck/config"
        cores = config / "retroarch" / "cores"
        shutil.rmtree(cores)
        bundled_cores = (
            home
            / ".local/share/flatpak/app/net.retrodeck.retrodeck/current/active/files"
            / "retrodeck/components/retroarch/rd_extras/cores"
        )
        bundled_cores.mkdir(parents=True)
        (bundled_cores / "snes9x_libretro.so").write_bytes(b"core")
        (bundled_cores / "mgba_libretro.so").write_bytes(b"core")
        os.symlink("/app/retrodeck/components/retroarch/rd_extras/cores", cores)
        # Host-side path.exists() sees the broken /app symlink; detection maps it.
        self.assertFalse((cores / "snes9x_libretro.so").exists())
        info = retrodeck.detect({"HOME": str(home)})
        self.assertTrue(info.systems["snes"].emulator_available)
        self.assertTrue(info.systems["gba"].emulator_available)

    def test_list_install_games_service_filters_and_counts(self):
        home = self.root / "list-home"
        home.mkdir()
        tree = make_retrodeck_tree(home)
        service = RecompService(
            settings_dir=self.root / "list-settings",
            runtime_dir=self.root / "list-runtime",
            api_base="http://127.0.0.1:9",
            github_api="http://127.0.0.1:9",
            launcher_running_check=lambda: False,
            env={"HOME": str(home)},
        )
        self.addCleanup(service.close)
        service._install_groups = [
            {
                "id": "game-one",
                "name": "Alpha Quest",
                "system": "snes",
                "retrodeck_system": "snes",
                "platform_name": "Super Nintendo",
                "platform_slug": "snes",
                "platform_fs_slug": "snes",
                "matches": [{"name": "Alpha.sfc", "title": "Alpha Quest", "path": "/roms/snes/Alpha.sfc"}],
                "recomps_all": [
                    {"id": "easy", "name": "Easy", "supported": True, "easy_install": True},
                    {"id": "manual", "name": "Manual", "supported": True, "easy_install": False},
                    {"id": "broken", "name": "Broken", "supported": False, "easy_install": False},
                ],
                "has_easy_recomp": True,
                "installed_recomp": False,
                "emulator_available": True,
                "emulator_label": "RetroDECK ready",
            },
            {
                "id": "game-two",
                "name": "Already Installed",
                "system": "snes",
                "platform_name": "Super Nintendo",
                "matches": [],
                "recomps_all": [],
                "installed_recomp": True,
                "emulator_available": True,
            },
            {
                "id": "game-three",
                "name": "Beta",
                "system": "snes",
                "retrodeck_system": "snes",
                "platform_name": "Super Nintendo",
                "matches": [],
                "recomps_all": [],
                "installed_recomp": False,
                "emulator_available": False,
                "emulator_label": "Emulator not installed",
            },
        ]
        default = service.list_install_games()
        self.assertEqual(default["total"], 2)
        self.assertEqual([item["name"] for item in default["items"]], ["Alpha Quest", "Beta"])
        self.assertEqual(default["non_easy_total"], 2)
        alpha = default["items"][0]
        self.assertEqual([r["id"] for r in alpha["recomps"]], ["easy"])
        self.assertEqual(alpha["hidden_non_easy_recomps"], 2)
        beta = default["items"][1]
        self.assertEqual(beta["emulator_label"], "Emulator not installed")
        all_recomps = service.list_install_games(include_non_easy=True)
        self.assertEqual(
            [r["id"] for r in all_recomps["items"][0]["recomps"]],
            ["easy", "manual", "broken"],
        )
        self.assertEqual(all_recomps["items"][0]["hidden_non_easy_recomps"], 0)
        self.assertEqual(service.list_install_games("beta")["total"], 1)
        self.assertEqual(service.list_install_games("super nintendo")["total"], 2)
        easy = service.list_install_games(mode="easy")
        self.assertEqual(easy["mode"], "easy")
        self.assertEqual([item["name"] for item in easy["items"]], ["Alpha Quest"])
        self.assertEqual([r["id"] for r in easy["items"][0]["recomps"]], ["easy"])
        self.assertEqual(easy["items"][0]["hidden_non_easy_recomps"], 2)
        self.assertEqual(easy["filter_counts"]["easy"], {"shown": 1, "hidden": 1})
        self.assertEqual(easy["filter_counts"]["recomps"], {"shown": 1, "hidden": 1})
        self.assertEqual(easy["filter_counts"]["emulation"], {"shown": 1, "hidden": 1})
        recomps = service.list_install_games(mode="recomps")
        self.assertEqual([item["name"] for item in recomps["items"]], ["Alpha Quest"])
        self.assertEqual(
            [r["id"] for r in recomps["items"][0]["recomps"]],
            ["easy", "manual", "broken"],
        )
        emulated = service.list_install_games(mode="emulation")
        self.assertEqual(emulated["mode"], "emulation")
        self.assertEqual([item["name"] for item in emulated["items"]], ["Alpha Quest"])
        self.assertEqual(emulated["items"][0]["recomps"], [])
        checkbox = service.list_install_games(
            show_easy=True, show_non_easy=False, show_emulation=False
        )
        self.assertEqual(checkbox["category_counts"], {"easy": 1, "non_easy": 1, "emulation": 1})
        self.assertEqual(checkbox["available_total"], 2)
        self.assertEqual(checkbox["hidden_count"], 1)
        self.assertEqual([item["name"] for item in checkbox["items"]], ["Alpha Quest"])
        self.assertEqual([r["id"] for r in checkbox["items"][0]["recomps"]], ["easy"])
        non_easy_only = service.list_install_games(
            show_easy=False, show_non_easy=True, show_emulation=False
        )
        self.assertEqual([r["id"] for r in non_easy_only["items"][0]["recomps"]], ["manual", "broken"])
        self.assertEqual(non_easy_only["items"][0]["hidden_easy_recomps"], 1)
        show_all = service.list_install_games(
            show_easy=True, show_non_easy=True, show_emulation=True
        )
        self.assertEqual(show_all["total"], 2)
        self.assertEqual(show_all["hidden_count"], 0)


class ServiceEmulationTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.root = Path(self.td.name)
        self.home = self.root / "home"
        self.home.mkdir()
        self.bin_dir = self.root / "bin"
        self.flatpak = make_fake_flatpak(self.bin_dir)
        self.flatpak_log = self.root / "flatpak.log"
        self.steam_root = make_steam_root(self.root)
        self.settings_dir = self.root / "plugin-settings"
        self.runtime_dir = self.root / "plugin-runtime"
        self.data_dir = self.root / "data"
        self.data_dir.mkdir()
        self.tree = make_retrodeck_tree(self.home)

    def make_service(self, **kwargs):
        env = dict(os.environ)
        env.update(
            {
                "HOME": str(self.home),
                "PATH": f"{self.bin_dir}{os.pathsep}{os.environ.get('PATH', '')}",
                "RECOMPDECK_STEAM_DIR": str(self.steam_root),
                "RECOMPDECK_DATA_DIR": str(self.data_dir),
                "RECOMPDECK_TEST_FLATPAK_LOG": str(self.flatpak_log),
            }
        )
        defaults = dict(
            settings_dir=self.settings_dir,
            runtime_dir=self.runtime_dir,
            api_base="http://127.0.0.1:9",
            github_api="http://127.0.0.1:9",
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

    def write_local_rom(self, name: str, system: str = "snes", content: bytes = b"romdata"):
        folder = self.tree["roms"] / system
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / name
        path.write_bytes(content)
        return path

    def test_emulation_only_works_without_recomplaucher_and_wrapper_runs_safely(self):
        weird = "My Game's $HOME `echo pwned` ; (USA).sfc"
        local = self.write_local_rom(weird, "snes", b"safe-rom")
        other = self.write_local_rom("Other (Europe).gba", "gba", b"gba-rom")
        service = self.make_service()
        snap = service.refresh()
        self.assertFalse(snap["launcher"]["ready"])
        self.assertTrue(snap["retrodeck"]["found"])
        self.assertTrue(snap["retrodeck"]["ready"])
        self.assertEqual(snap["retrodeck"]["roms_dir"], str(self.tree["roms"]))
        self.assertIn("snes", {s["name"] for s in snap["retrodeck"]["systems"]})
        self.assertEqual(snap["emulation"]["total"], 2)
        self.assertEqual(snap["candidates"], [])
        listing = service.list_emulation()
        self.assertTrue(listing["available"])
        self.assertEqual(listing["total"], 2)
        game = next(g for g in listing["items"] if "My Game" in g["name"])
        self.assertEqual(game["system"], "snes")
        self.assertEqual(game["retrodeck_system"], "snes")
        self.assertFalse(game["has_recomp"])
        self.assertEqual(game["in_steam_via"], None)
        self.assertEqual(game["selected_path"], str(local))
        # Search and pagination work.
        found = service.list_emulation("gba", 0, 10)
        self.assertEqual(found["total"], 1)
        self.assertEqual(found["items"][0]["selected_path"], str(other))
        self.assertEqual(service.list_emulation("", 1, 1)["total"], 2)
        with mock.patch("recompdeck.steam.restart_steam", return_value={"was_running": True}) as restart:
            job = service.start_emulation(game["selected_path"], game["name"], game["system"])
            done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "done", done)
        self.assertFalse(restart.called)
        self.assertTrue(done["result"]["steam_restart_required"])
        wrapper = self.settings_dir / "retrodeck-launcher" / f"{game['id']}.sh"
        self.assertTrue(wrapper.is_file())
        self.assertEqual(stat.S_IMODE(wrapper.stat().st_mode), 0o700)
        text = wrapper.read_text()
        self.assertIn(f"exec {self.flatpak} run net.retrodeck.retrodeck -s snes ", text)
        self.assertNotIn("echo pwned\n", text)
        # Execute the wrapper: the fake flatpak receives exactly the fixed argv
        # even though the filename contains shell metacharacters.
        result = subprocess.run(
            [str(wrapper)],
            env={**os.environ, "RECOMPDECK_TEST_FLATPAK_LOG": str(self.flatpak_log)},
            check=False,
            timeout=10,
        )
        self.assertEqual(result.returncode, 0)
        logged = [json.loads(line) for line in self.flatpak_log.read_text().splitlines()]
        self.assertEqual(logged[-1], ["run", "net.retrodeck.retrodeck", "-s", "snes", str(local)])
        entries = shortcut_entries(self.steam_root)
        self.assertEqual(len(entries), 1)
        entry = entries[0][2]
        self.assertEqual(entry_value(entry, "AppName"), game["name"])
        self.assertEqual(entry_value(entry, "Exe"), f'"{wrapper}"')
        self.assertEqual(entry_value(entry, "LaunchOptions"), emulation_marker(game["id"]))
        self.assertEqual(entry_value(entry, "tags"), [("0", STEAM_TAG)])
        snap2 = service.get_snapshot()
        self.assertEqual(len(snap2["emulation"]["shortcuts"]), 1)
        self.assertTrue(snap2["emulation"]["shortcuts"][0]["in_steam"])
        listing2 = service.list_emulation()
        game2 = next(g for g in listing2["items"] if g["id"] == game["id"])
        self.assertTrue(game2["in_steam"])
        self.assertEqual(game2["in_steam_via"], "recompdeck")
        # A fresh service loads the registry and sees the shortcut.
        fresh = self.make_service()
        fresh_snap = fresh.get_snapshot()
        self.assertEqual(len(fresh_snap["emulation"]["shortcuts"]), 1)
        self.assertTrue(fresh_snap["emulation"]["shortcuts"][0]["in_steam"])
        # Remove the shortcut: Steam entry, registry and wrapper disappear, ROM stays.
        with mock.patch("recompdeck.steam.steam_running", return_value=False):
            remove_job = fresh.remove_emulation(game["id"])
            removed = self.wait_job(fresh, remove_job["id"])
        self.assertEqual(removed["state"], "done", removed)
        self.assertEqual(shortcut_entries(self.steam_root), [])
        self.assertFalse(wrapper.exists())
        self.assertTrue(local.is_file())
        snap3 = fresh.get_snapshot()
        self.assertEqual(snap3["emulation"]["shortcuts"], [])
        with self.assertRaises(RecompDeckError):
            fresh.remove_emulation(game["id"])

    def test_emulation_refused_when_emulator_not_installed(self):
        custom = """<systemList>
          <system><name>switch</name><path>%ROMPATH%/switch</path><extension>.nsp</extension>
            <command>%EMULATOR_EDEN% %ROM%</command></system>
        </systemList>"""
        make_retrodeck_tree(self.home, custom_xml=custom)
        local = self.write_local_rom("Game.nsp", "switch", b"switch-rom")
        service = self.make_service()
        service.refresh()
        game = next(g for g in service.list_emulation()["items"] if g["system"] == "switch")
        with self.assertRaises(RecompDeckError) as ctx:
            service.start_emulation(str(local), game["name"], "switch")
        self.assertIn("not installed in RetroDECK", str(ctx.exception))
        # A system ES-DE does not declare at all is also refused clearly.
        self.assertEqual(retrodeck.es_system_for_recomp(service._retrodeck, "switch2"), None)

    def test_tender_duplicate_is_refused_and_listed(self):
        self.write_local_rom("New Game (USA).sfc")
        write_tender_shortcut(self.steam_root, "New Game (USA)")
        service = self.make_service()
        service.refresh()
        listing = service.list_emulation()
        game = listing["items"][0]
        self.assertFalse(game["in_steam"])
        self.assertEqual(game["in_steam_via"], "tender")
        job = service.start_emulation(game["selected_path"], game["name"], game["system"])
        done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "error", done)
        self.assertIn("Tender already has", done["error"] or "")
        self.assertEqual(len(shortcut_entries(self.steam_root)), 1)
        self.assertEqual(
            entry_value(shortcut_entries(self.steam_root)[0][2], "LaunchOptions"), "123456789"
        )
        self.assertEqual(list((self.settings_dir / "retrodeck-launcher").glob("*.sh")) if (self.settings_dir / "retrodeck-launcher").exists() else [], [])
        self.assertEqual(service.get_snapshot()["emulation"]["shortcuts"], [])

    def test_romm_emulation_downloads_into_retrodeck_folder(self):
        romm_server = FakeRommServer()
        self.addCleanup(romm_server.close)
        make_romm_library(romm_server)
        custom = self.root / "custom-romm-dir"
        service = self.make_service()
        service.save_settings(
            {"romm_url": romm_server.base_url, "romm_download_dir": str(custom)}
        )
        service.romm_sign_in_password("alice", "secret", romm_server.base_url)
        snap = service.refresh()
        self.assertTrue(snap["retrodeck"]["ready"])
        listing = service.list_emulation()
        self.assertEqual(listing["total"], 1)
        game = listing["items"][0]
        self.assertEqual(game["name"], "New Game (USA)")
        self.assertEqual(len(game["matches"]), 2)
        eu = next(m for m in game["matches"] if m["path"].endswith("New Game (Europe).sfc"))
        with mock.patch("recompdeck.steam.restart_steam", return_value={"was_running": False}):
            job = service.start_emulation(eu["path"], game["name"], game["system"])
            done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "done", done)
        expected = self.tree["roms"] / "snes" / "New Game (Europe).sfc"
        self.assertEqual(expected.read_bytes(), b"rom-data-new-eu")
        self.assertFalse(custom.exists())
        wrapper = self.settings_dir / "retrodeck-launcher" / f"{game['id']}.sh"
        self.assertIn(str(expected), wrapper.read_text())
        entry = shortcut_entries(self.steam_root)[0][2]
        self.assertEqual(entry_value(entry, "LaunchOptions"), emulation_marker(game["id"]))
        self.assertEqual(service.get_snapshot()["emulation"]["shortcuts"][0]["source"], "romm")
        # After refresh the downloaded local file is preferred over the same RomM entry.
        service.refresh()
        game_after = next(
            g for g in service.list_emulation()["items"] if g["id"] == game["id"]
        )
        self.assertTrue(game_after["in_steam"])
        self.assertTrue(any(m["path"] == str(expected) and m["source"] != "romm" for m in game_after["matches"]))

    def test_romm_emulation_extension_multifile_and_token_errors(self):
        romm_server = FakeRommServer()
        self.addCleanup(romm_server.close)
        romm_server.add_platform(1, "SNES", "snes", "snes")
        romm_server.add_rom(10, name="Zip Game", fs_name="Zip Game.zip", platform_id=1, data=b"zip")
        romm_server.add_rom(
            11,
            name="Multi Game",
            fs_name="Multi Game.sfc",
            platform_id=1,
            data=b"data",
            has_multiple_files=True,
        )
        service = self.make_service()
        # Without a token a RomM path needs a sign-in.
        local = self.write_local_rom("Local.sfc")
        service.refresh()
        with self.assertRaises(RommAuthError):
            service.start_emulation("romm://10/Zip Game.zip", "Zip Game", "snes")
        service.romm_sign_in_password("alice", "secret", romm_server.base_url)
        service.refresh()
        with self.assertRaises(RecompDeckError) as ctx:
            service.start_emulation("romm://10/Zip Game.zip", "Zip Game", "snes")
        self.assertIn("not a file type", str(ctx.exception))
        listing = service.list_emulation()
        self.assertNotIn("Zip Game", {g["name"] for g in listing["items"]})
        # Multi-file entries are listed but the download job reports a clear error.
        multi = next(g for g in listing["items"] if g["name"] == "Multi Game")
        job = service.start_emulation(multi["selected_path"], multi["name"], multi["system"])
        done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "error", done)
        self.assertIn("multiple files", done["error"])
        self.assertEqual(shortcut_entries(self.steam_root), [])
        self.assertTrue(service._retrodeck.systems["snes"].extensions)
        self.assertTrue(local.is_file())

    def test_romm_emulation_cancel_during_download_cleans_up(self):
        romm_server = FakeRommServer()
        self.addCleanup(romm_server.close)
        romm_server.add_platform(1, "SNES", "snes", "snes")
        big = b"x" * (512 * 1024)
        romm_server.add_rom(
            20,
            name="Big Game (USA)",
            fs_name="Big Game (USA).sfc",
            platform_id=1,
            data=big,
        )
        romm_server.slow_download_delay = 0.03
        romm_server.slow_download_chunk = 64 * 1024
        service = self.make_service()
        service.save_settings({"romm_url": romm_server.base_url})
        service.romm_sign_in_password("alice", "secret", romm_server.base_url)
        service.refresh()
        game = service.list_emulation()["items"][0]
        with mock.patch("recompdeck.steam.restart_steam", return_value={"was_running": False}):
            job = service.start_emulation(game["selected_path"], game["name"], game["system"])
            self.assertTrue(romm_server.download_started.wait(10))
            service.cancel_job(job["id"])
            done = self.wait_job(service, job["id"])
        self.assertIn(done["state"], ("cancelled", "error"), done)
        folder = self.tree["roms"] / "snes"
        self.assertFalse((folder / "Big Game (USA).sfc").exists())
        self.assertEqual(list(folder.glob(".*recompdeck-part")), [])
        self.assertEqual(shortcut_entries(self.steam_root), [])
        self.assertEqual(service.get_snapshot()["emulation"]["shortcuts"], [])
        self.assertEqual(list((self.settings_dir / "retrodeck-launcher").glob("*.sh")) if (self.settings_dir / "retrodeck-launcher").exists() else [], [])

    def test_romm_emulation_missing_rom_root_is_refused(self):
        romm_server = FakeRommServer()
        self.addCleanup(romm_server.close)
        make_romm_library(romm_server)
        service = self.make_service()
        service.save_settings({"romm_url": romm_server.base_url})
        service.romm_sign_in_password("alice", "secret", romm_server.base_url)
        service.refresh()
        game = service.list_emulation()["items"][0]
        # Simulate the SD card / ROM root being removed before the next action.
        shutil.rmtree(self.tree["roms"])
        service.refresh()
        snap = service.get_snapshot()
        self.assertFalse(snap["retrodeck"]["ready"])
        self.assertIn("does not exist", snap["retrodeck"]["error"] or "")
        self.assertFalse(service.list_emulation()["available"])
        with self.assertRaises(RecompDeckError):
            service.start_emulation(game["selected_path"], game["name"], game["system"])

    def test_choose_recomp_or_retrodeck_when_both_exist(self):
        release_server = FakeReleaseServer()
        self.addCleanup(release_server.close)
        zip_bytes = make_release_zip("v1.0.0")
        asset = release_server.asset("NewGame-v1.0.0-linux-x64.zip", zip_bytes)
        manifest = {
            "format": 1,
            "inputs": [
                {
                    "id": "game",
                    "label": "ROM",
                    "role": "game",
                    "formats": [{"type": "file", "extensions": ["sfc"]}],
                }
            ],
            "start": {"program": ["game"], "args": []},
        }
        release_server.catalog = {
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
                    "launcher": manifest,
                    "launcher_from": "release",
                }
            ]
        }
        release_server.releases = {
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
        lib_dir = self.root / "libraries"
        lib_dir.mkdir()
        rom = self.write_local_rom("New Game (USA).sfc", "snes", b"rom-data")
        library = {
            "format": 4,
            "installed": {},
            "settings": {
                "library_dir": str(lib_dir),
                "rom_dirs": [str(self.tree["roms"] / "snes")],
                "setup_done": True,
            },
            "roms": [
                {
                    "path": str(rom),
                    "system": "snes",
                    "title": "New Game (USA)",
                    "region": "US",
                    "size": rom.stat().st_size,
                }
            ],
        }
        (self.data_dir / "library.json").write_text(json.dumps(library))
        applications = self.home / "Applications"
        applications.mkdir(parents=True, exist_ok=True)
        appimage = applications / "RecompLauncher.AppImage"
        appimage.write_bytes(b"fake-appimage")
        os.chmod(appimage, 0o755)
        service = self.make_service(
            api_base=release_server.base_url,
            github_api=release_server.base_url,
        )
        snap = service.refresh()
        self.assertTrue(snap["launcher"]["ready"])
        self.assertTrue(snap["retrodeck"]["ready"])
        candidate = next(c for c in snap["candidates"] if c["id"] == "newgame")
        self.assertEqual(candidate["selected_path"], str(rom))
        listing = service.list_emulation()
        self.assertEqual(listing["total"], 1)
        game = listing["items"][0]
        self.assertTrue(game["has_recomp"])
        self.assertEqual([c["id"] for c in game["recomp_candidates"]], ["newgame"])
        self.assertEqual(game["selected_path"], str(rom))
        # Both routes are available: install the recomp candidate or add a
        # RetroDECK shortcut for the same ROM.
        self.assertEqual(candidate["supported"], True)
        with mock.patch("recompdeck.steam.restart_steam", return_value={"was_running": False}):
            job = service.start_emulation(game["selected_path"], game["name"], game["system"])
            done = self.wait_job(service, job["id"])
        self.assertEqual(done["state"], "done", done)
        self.assertEqual(len(shortcut_entries(self.steam_root)), 1)
        # Startup with a stale/missing Steam entry shows not-in-Steam again.
        (self.steam_root / "userdata" / "123" / "config" / "shortcuts.vdf").unlink()
        fresh = self.make_service()
        self.assertFalse(fresh.get_snapshot()["emulation"]["shortcuts"][0]["in_steam"])
        # Removing still cleans the registry and wrapper when Steam has no entry.
        with mock.patch("recompdeck.steam.steam_running", return_value=False):
            remove_job = fresh.remove_emulation(game["id"])
            removed = self.wait_job(fresh, remove_job["id"])
        self.assertEqual(removed["state"], "done", removed)
        self.assertEqual(fresh.get_snapshot()["emulation"]["shortcuts"], [])

    def test_remove_keeps_registry_and_wrapper_when_steam_errors(self):
        local = self.write_local_rom("Keep Me (USA).sfc")
        service = self.make_service()
        service.refresh()
        game = service.list_emulation()["items"][0]
        with mock.patch("recompdeck.steam.restart_steam", return_value={"was_running": False}):
            add_job = service.start_emulation(game["selected_path"], game["name"], game["system"])
            added = self.wait_job(service, add_job["id"])
        self.assertEqual(added["state"], "done", added)
        wrapper = self.settings_dir / "retrodeck-launcher" / f"{game['id']}.sh"
        self.assertTrue(wrapper.exists())
        with mock.patch(
            "recompdeck.service.remove_emulation_from_steam",
            return_value={"accounts": 0, "removed": 0, "errors": ["123: permission denied"]},
        ):
            remove_job = service.remove_emulation(game["id"])
            failed = self.wait_job(service, remove_job["id"])
        self.assertEqual(failed["state"], "error", failed)
        self.assertIn("permission denied", failed["error"] or "")
        self.assertTrue(wrapper.exists())
        self.assertEqual(len(service.get_snapshot()["emulation"]["shortcuts"]), 1)
        self.assertTrue(local.is_file())

    def test_clearing_romm_url_drops_emulation_games_until_refresh(self):
        romm_server = FakeRommServer()
        self.addCleanup(romm_server.close)
        make_romm_library(romm_server)
        service = self.make_service()
        service.save_settings({"romm_url": romm_server.base_url})
        service.romm_sign_in_password("alice", "secret", romm_server.base_url)
        service.refresh()
        self.assertEqual(service.get_snapshot()["emulation"]["total"], 1)
        snap = service.save_settings({"romm_url": ""})
        self.assertEqual(snap["emulation"]["total"], 0)
        self.assertEqual(snap["romm"]["roms"], 0)
        self.assertEqual(service.list_emulation()["total"], 0)

    def test_invalid_emulation_requests(self):
        service = self.make_service()
        service.refresh()
        with self.assertRaises(RecompDeckError):
            service.start_emulation(str(self.tree["roms"] / "snes" / "missing.sfc"), "Missing", "snes")
        path = self.write_local_rom("Game.sfc")
        with self.assertRaises(RecompDeckError):
            service.start_emulation(str(path), "Game", "not-a-system")
        service.refresh()
        with self.assertRaises(RecompDeckError):
            service.start_emulation(str(path), "Game", "gba")  # mismatched system
        with self.assertRaises(RecompDeckError):
            service.start_emulation(str(path), "Game", "n3ds")  # not a 3ds extension
        with self.assertRaises(RecompDeckError):
            service.start_emulation("", "Game", "snes")
        # Removing an unknown shortcut is refused.
        with self.assertRaises(RecompDeckError):
            service.remove_emulation("rd-unknown")


if __name__ == "__main__":
    unittest.main()
