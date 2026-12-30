import json
import socket
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from recompdeck.catalog import CatalogService, normalize_catalog
from recompdeck.errors import NetworkError
from recompdeck.http import HttpClient, JsonCache


class CacheServer:
    def __init__(self):
        self.requests = 0
        self.etag = '"v1"'
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                return None

            def do_GET(self):
                outer.requests += 1
                if self.headers.get("If-None-Match") == outer.etag:
                    self.send_response(304)
                    self.end_headers()
                    return
                body = json.dumps({"ok": True, "n": outer.requests}).encode()
                self.send_response(200)
                self.send_header("ETag", outer.etag)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def closed_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class HttpCacheTests(unittest.TestCase):
    def test_etag_cache_ttl_304_and_offline_fallback(self):
        server = CacheServer()
        self.addCleanup(server.close)
        with tempfile.TemporaryDirectory() as td:
            cache = JsonCache(Path(td) / "cache", timeout=2)
            url = server.base + "/data.json"
            first = cache.get_json("k", url, ttl=3600)
            self.assertFalse(first.offline)
            self.assertEqual(server.requests, 1)
            second = cache.get_json("k", url, ttl=3600)
            self.assertTrue(second.from_cache)
            self.assertEqual(server.requests, 1)
            forced = cache.get_json("k", url, ttl=3600, force=True)
            self.assertEqual(server.requests, 2)
            self.assertEqual(forced.data, first.data)
            server.close()
            offline = cache.get_json("k", url, ttl=0, force=True)
            self.assertTrue(offline.offline)
            self.assertEqual(offline.data, first.data)

    def test_catalog_falls_back_to_recomp_launcher_cache(self):
        with tempfile.TemporaryDirectory() as td:
            data_dir = Path(td) / "data"
            (data_dir / "cache").mkdir(parents=True)
            (data_dir / "cache" / "pc-catalog.json").write_text(
                json.dumps({"apps": [{"id": "a", "name": "A"}]})
            )
            http = HttpClient(f"http://127.0.0.1:{closed_port()}", timeout=1)
            cache = JsonCache(Path(td) / "cache", timeout=1)
            cat = CatalogService(
                http,
                cache,
                launcher_data_dir=data_dir,
                api_base=http.api_base,
            ).get()
            self.assertTrue(cat.offline)
            self.assertTrue(cat.from_recomp_launcher)
            self.assertEqual(cat.data["apps"][0]["id"], "a")

    def test_download_public_asset_and_size_limit(self):
        payload = b"\x89PNG\r\n\x1a\n" + b"art"

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                return None

            def do_GET(self):
                body = payload if self.path == "/art.png" else b"x" * 100
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_address[1]}"
        with tempfile.TemporaryDirectory() as td:
            http = HttpClient(base, timeout=3)
            target = Path(td) / "art.png"
            self.assertEqual(http.download_public_asset(base + "/art.png", target), len(payload))
            self.assertEqual(target.read_bytes(), payload)
            big = Path(td) / "big.png"
            with self.assertRaises(NetworkError):
                http.download_public_asset(base + "/big.png", big, max_bytes=10)
            self.assertFalse(big.exists())
            self.assertFalse((Path(td) / "big.png.part").exists())

    def test_normalize_catalog_forgejo_host(self):
        cat = normalize_catalog(
            {
                "apps": [
                    {
                        "id": "x",
                        "repo": "Git.Example.org/Owner/Game",
                        "host": "forgejo",
                    }
                ]
            }
        )
        self.assertEqual(cat["apps"][0]["repo"], "forgejo:git.example.org/Owner/Game")

    def test_normalize_catalog_merges_versioned_apps_min(self):
        cat = normalize_catalog(
            {
                "apps": [{"id": "base", "repo": "Owner/Base", "host": "github"}],
                "apps_min": [
                    {
                        "min": "99.0.0",
                        "apps": [{"id": "android-only", "repo": "Owner/Android", "host": "github"}],
                    },
                    {
                        "min": "0.90.0-beta.44",
                        "apps": [
                            {
                                "id": "longshot",
                                "repo": "git.magicbean.dev/MagicBeanDev/Longshot",
                                "host": "forgejo",
                                "game": "The Legend of Zelda: Ocarina of Time",
                            },
                            {"id": "base", "repo": "Owner/Duplicate", "host": "github"},
                        ],
                    },
                    {
                        "min": "0.90.0-beta.27",
                        "gone": True,
                        "apps": [{"id": "removed", "repo": "Owner/Removed", "host": "github"}],
                    },
                ],
            }
        )
        ids = [app["id"] for app in cat["apps"]]
        self.assertEqual(ids, ["base", "longshot"])
        self.assertEqual(
            cat["apps"][1]["repo"],
            "forgejo:git.magicbean.dev/MagicBeanDev/Longshot",
        )


if __name__ == "__main__":
    unittest.main()
