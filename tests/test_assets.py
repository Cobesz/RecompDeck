import unittest

from recompdeck import assets


def rel(names):
    return [{"name": n, "size": 1, "digest": None, "browser_download_url": "", "url": None} for n in names]


class AssetPickTests(unittest.TestCase):
    def picked(self, names, pattern=None, os_name="linux", arch="x64"):
        got = assets.pick(rel(names), os_name, arch, pattern)
        return got["name"] if got else None

    def test_linux_appimage_beats_server_and_tool(self):
        names = [
            "Harbor-1.0-linux-x64.tar.gz",
            "Harbor-1.0-linux-x64.AppImage",
            "Harbor-1.0-server-linux-x64.tar.gz",
        ]
        self.assertEqual(self.picked(names), "Harbor-1.0-linux-x64.AppImage")

    def test_windows_never_picked_for_linux(self):
        self.assertIsNone(self.picked(["Game-1.0-windows-x64.zip"]))

    def test_arm_build_skipped_for_x64(self):
        self.assertEqual(
            self.picked(["Game-1.0-linux-arm64.AppImage", "Game-1.0-linux-x86_64.AppImage"]),
            "Game-1.0-linux-x86_64.AppImage",
        )

    def test_catalog_pattern_with_separator_changes(self):
        names = ["Game-Setup-1.13.0-x86_64.AppImage", "Game-Setup-1.13.0-windows.zip"]
        self.assertEqual(
            self.picked(names, "Game.Setup-*-x86_64.AppImage"),
            "Game-Setup-1.13.0-x86_64.AppImage",
        )

    def test_catalog_pattern_version_change(self):
        names = ["Game-1.14.2-linux-x86_64.AppImage"]
        self.assertEqual(
            self.picked(names, "Game-1.13.0-linux-x86_64.AppImage"),
            "Game-1.14.2-linux-x86_64.AppImage",
        )

    def test_source_and_debug_files_are_not_the_build(self):
        names = [
            "Game-1.0-linux-x64-source.tar.gz",
            "Game-1.0-linux-x64.AppImage.sha256",
            "Game-1.0-linux-x64.AppImage",
        ]
        self.assertEqual(self.picked(names), "Game-1.0-linux-x64.AppImage")

    def test_console_build_not_picked_for_pc(self):
        self.assertIsNone(self.picked(["Game-1.0-switch.zip"]))

    def test_tools_build_not_picked_when_game_is_present(self):
        names = ["Game-1.0-linux-x64.tar.gz", "Game-1.0-tools-linux-x64.tar.gz"]
        self.assertEqual(self.picked(names), "Game-1.0-linux-x64.tar.gz")

    def test_game_named_shader_quest_still_installs(self):
        names = ["Shader-Quest-1.0-linux-x64.tar.gz", "Shader-Quest-1.0-windows-x64.zip"]
        self.assertEqual(self.picked(names), "Shader-Quest-1.0-linux-x64.tar.gz")

    def test_pattern_matching_nothing_means_no_build(self):
        names = ["Other-1.0-linux.AppImage"]
        self.assertIsNone(self.picked(names, "Game-*-linux.AppImage"))

    def test_wildcard_matching(self):
        self.assertTrue(assets.wild("Game-*.zip", "Game-1.2.zip"))
        self.assertFalse(assets.wild("Game-*.zip", "Game-1.2.tar.gz"))


if __name__ == "__main__":
    unittest.main()
