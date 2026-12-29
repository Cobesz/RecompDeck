import unittest

from recompdeck.errors import NetworkError
from recompdeck.http import validate_download_url
from recompdeck.releases import ReleaseService, repo_ok


class UrlValidationTests(unittest.TestCase):
    def test_github_release_url_accepted(self):
        validate_download_url(
            "https://github.com/acme/game/releases/download/v1/Game-linux.AppImage",
            "acme/game",
            "https://recomplauncher.com",
        )
        validate_download_url(
            "https://release-assets.githubusercontent.com/abc/file",
            "acme/game",
            "https://recomplauncher.com",
        )

    def test_foreign_github_project_rejected(self):
        with self.assertRaises(NetworkError):
            validate_download_url(
                "https://github.com/evil/game/releases/download/v1/Game-linux.AppImage",
                "acme/game",
                "https://recomplauncher.com",
            )

    def test_plain_http_and_credentials_rejected(self):
        with self.assertRaises(NetworkError):
            validate_download_url("http://github.com/acme/game/x", "acme/game", "https://recomplauncher.com")
        with self.assertRaises(NetworkError):
            validate_download_url("https://user:pw@github.com/acme/game/x", "acme/game", "https://recomplauncher.com")

    def test_dotdot_rejected(self):
        with self.assertRaises(NetworkError):
            validate_download_url("https://github.com/acme/game/../x", "acme/game", "https://recomplauncher.com")

    def test_forgejo_host_and_project(self):
        repo = "forgejo:git.example.org/Acme/Game"
        validate_download_url("https://git.example.org/Acme/Game/releases/download/v1/x.zip", repo, "https://recomplauncher.com")
        with self.assertRaises(NetworkError):
            validate_download_url("https://evil.example/x.zip", repo, "https://recomplauncher.com")

    def test_loopback_allowed_for_tests(self):
        validate_download_url("http://127.0.0.1:8080/files/a.zip", "acme/game", "http://127.0.0.1:8080")

    def test_repo_ok(self):
        self.assertTrue(repo_ok("acme/game"))
        self.assertFalse(repo_ok("justone"))
        self.assertFalse(repo_ok("../x"))
        self.assertFalse(repo_ok("forgejo:bad"))

    def test_release_urls_and_patterns(self):
        svc = ReleaseService(http=type("H", (), {"timeout": 1})(), cache=None, api_base="https://recomplauncher.com")
        self.assertEqual(svc.releases_url("acme/game"), "https://recomplauncher.com/api/gh.php?repo=acme/game")
        self.assertEqual(
            svc.releases_url("forgejo:git.example.org/Acme/Game"),
            "https://git.example.org/api/v1/repos/Acme/Game/releases?limit=30",
        )
        self.assertEqual(
            svc.releases_url("gitlab:group/proj"),
            "https://recomplauncher.com/api/gl.php?repo=group%2Fproj",
        )
        entry = {"tag": "v1", "linux_tag": "v2", "assets": {"linux": "Game-*-linux.AppImage"}}
        self.assertEqual(ReleaseService.catalog_tag_for(entry, "linux"), "v2")
        self.assertEqual(ReleaseService.asset_pattern(entry, "linux"), "Game-*-linux.AppImage")


if __name__ == "__main__":
    unittest.main()
