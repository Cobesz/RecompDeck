"""Synthetic RomM HTTP server used by the RomM tests.

It implements just enough of RomM's API to exercise RecompDeck's client,
library cache, downloads and service integration without needing a real
server or any personal data.
"""

from __future__ import annotations

import base64
import hashlib
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse


def rom_hashes(data: bytes) -> dict[str, str]:
    import zlib

    return {
        "crc_hash": f"{zlib.crc32(data) & 0xFFFFFFFF:08x}",
        "md5_hash": hashlib.md5(data).hexdigest(),
        "sha1_hash": hashlib.sha1(data).hexdigest(),
    }


class FakeRommServer:
    def __init__(self, *, version: str = "5.5.2", username: str = "alice", password: str = "secret"):
        self.version = version
        self.username = username
        self.password = password
        self.platforms: list[dict] = []
        self.roms: list[dict] = []
        self.contents: dict[tuple[int, str], bytes] = {}
        self.tokens: dict[str, dict] = {}
        self.pairing_codes: dict[str, dict] = {}
        self.requests: list[dict] = []
        self.created_tokens: list[dict] = []
        self.heartbeat_status = 200
        self.platforms_status = 200
        self.redirect_platforms_to: str | None = None
        self.slow_download_delay = 0.0
        self.slow_download_chunk = 64 * 1024
        self.download_started = threading.Event()
        self.download_finished = threading.Event()
        self.rom_detail_override: dict[int, dict] = {}
        self.content_status: dict[int, int] = {}
        self._token_counter = 0
        self.base_url = ""
        outer = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                return None

            def _body(self) -> bytes:
                length = int(self.headers.get("Content-Length") or 0)
                return self.rfile.read(length) if length else b""

            def _send_json(self, status: int, obj) -> None:
                data = json.dumps(obj).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _record(self, body: bytes = b"", query=None) -> None:
                outer.requests.append(
                    {
                        "method": self.command,
                        "path": urlparse(self.path).path,
                        "query": parse_qs(urlparse(self.path).query),
                        "authorization": self.headers.get("Authorization", ""),
                        "body": body,
                    }
                )

            def _bearer(self):
                auth = self.headers.get("Authorization", "")
                if not auth.startswith("Bearer "):
                    return None
                token = auth[len("Bearer ") :]
                return outer.tokens.get(token)

            def _require_bearer(self):
                info = self._bearer()
                if info is None:
                    self._send_json(401, {"detail": "Not authenticated"})
                    return None
                return info

            def _basic(self):
                auth = self.headers.get("Authorization", "")
                if not auth.startswith("Basic "):
                    return None
                try:
                    raw = base64.b64decode(auth[len("Basic ") :]).decode("utf-8")
                except Exception:
                    return None
                username, sep, password = raw.partition(":")
                if not sep:
                    return None
                return username, password

            def _public_rom(self, rom: dict) -> dict:
                return {k: v for k, v in rom.items() if not k.startswith("_")}

            def do_GET(self):
                parsed = urlparse(self.path)
                path = parsed.path
                self._record(query=parse_qs(parsed.query))

                if path == "/api/heartbeat":
                    if outer.heartbeat_status != 200:
                        return self._send_json(outer.heartbeat_status, {"detail": "unavailable"})
                    return self._send_json(
                        200, {"status": "ok", "SYSTEM": {"VERSION": outer.version}}
                    )

                if path == "/api/platforms":
                    if not self._require_bearer():
                        return
                    if outer.platforms_status != 200:
                        return self._send_json(outer.platforms_status, {"detail": "nope"})
                    if outer.redirect_platforms_to:
                        self.send_response(302)
                        self.send_header("Location", outer.redirect_platforms_to)
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                        return
                    return self._send_json(200, outer.platforms)

                if path == "/api/platforms2":
                    if not self._require_bearer():
                        return
                    return self._send_json(200, outer.platforms)

                if path == "/api/users/me":
                    info = self._require_bearer()
                    if not info:
                        return
                    return self._send_json(
                        200, {"id": 1, "username": info.get("username") or outer.username}
                    )

                if path == "/api/roms":
                    if not self._require_bearer():
                        return
                    query = parse_qs(parsed.query)
                    platform_ids = {int(x) for x in query.get("platform_ids", [])}
                    limit = int(query.get("limit", ["100"])[0])
                    offset = int(query.get("offset", ["0"])[0])
                    items = [
                        r for r in outer.roms if int(r.get("platform_id") or 0) in platform_ids
                    ]
                    items.sort(key=lambda r: int(r.get("id") or 0))
                    page = items[offset : offset + limit]
                    return self._send_json(
                        200,
                        {
                            "items": [self._public_rom(r) for r in page],
                            "total": len(items),
                            "limit": limit,
                            "offset": offset,
                        },
                    )

                if path.startswith("/api/roms/") and "/content/" in path:
                    info = self._require_bearer()
                    if not info:
                        return
                    rest = path[len("/api/roms/") :]
                    id_text, _, encoded_name = rest.partition("/content/")
                    try:
                        rom_id = int(id_text)
                    except ValueError:
                        return self._send_json(404, {"detail": "Rom not found"})
                    filename = unquote(encoded_name)
                    status = outer.content_status.get(rom_id)
                    if status:
                        return self._send_json(status, {"detail": "download failed"})
                    rom = next((r for r in outer.roms if int(r.get("id") or 0) == rom_id), None)
                    if rom is None:
                        return self._send_json(404, {"detail": "Rom not found"})
                    data = outer.contents.get((rom_id, filename))
                    if data is None:
                        return self._send_json(404, {"detail": "File not found"})
                    outer.download_started.set()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/octet-stream")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    try:
                        if outer.slow_download_delay > 0:
                            chunk = outer.slow_download_chunk
                            for start in range(0, len(data), chunk):
                                if outer.download_finished.is_set():
                                    break
                                self.wfile.write(data[start : start + chunk])
                                self.wfile.flush()
                                time.sleep(outer.slow_download_delay)
                        else:
                            self.wfile.write(data)
                        self.wfile.flush()
                    except (BrokenPipeError, ConnectionResetError):
                        pass
                    finally:
                        outer.download_finished.set()
                    return

                if path.startswith("/api/roms/"):
                    if not self._require_bearer():
                        return
                    tail = path[len("/api/roms/") :]
                    if not tail.isdigit():
                        return self._send_json(404, {"detail": "Rom not found"})
                    rom_id = int(tail)
                    rom = outer.rom_detail_override.get(rom_id)
                    if rom is None:
                        rom = next((r for r in outer.roms if int(r.get("id") or 0) == rom_id), None)
                    if rom is None:
                        return self._send_json(404, {"detail": "Rom not found"})
                    return self._send_json(200, self._public_rom(rom))

                self._send_json(404, {"detail": "Not found"})

            def do_POST(self):
                parsed = urlparse(self.path)
                path = parsed.path
                body = self._body()
                self._record(body=body, query=parse_qs(parsed.query))

                if path == "/api/client-tokens":
                    basic = self._basic()
                    if basic != (outer.username, outer.password):
                        return self._send_json(401, {"detail": "Invalid username or password"})
                    try:
                        payload = json.loads(body.decode("utf-8")) if body else {}
                    except Exception:
                        return self._send_json(400, {"detail": "Invalid JSON"})
                    outer._token_counter += 1
                    token = f"tok-{outer._token_counter}-synthetic"
                    outer.tokens[token] = {
                        "username": outer.username,
                        "scopes": list(payload.get("scopes") or []),
                    }
                    outer.created_tokens.append(
                        {
                            "token": token,
                            "payload": payload,
                            "authorization": self.headers.get("Authorization", ""),
                        }
                    )
                    return self._send_json(
                        201,
                        {
                            "id": outer._token_counter,
                            "name": payload.get("name"),
                            "raw_token": token,
                            "scopes": payload.get("scopes") or [],
                        },
                    )

                if path == "/api/client-tokens/exchange":
                    try:
                        payload = json.loads(body.decode("utf-8")) if body else {}
                    except Exception:
                        return self._send_json(400, {"detail": "Invalid JSON"})
                    code = payload.get("code")
                    owner = outer.pairing_codes.get(code)
                    if owner is None:
                        return self._send_json(404, {"detail": "Invalid or expired pairing code"})
                    outer._token_counter += 1
                    token = f"tok-pair-{outer._token_counter}"
                    outer.tokens[token] = {
                        "username": owner.get("username", outer.username),
                        "scopes": owner.get("scopes", []),
                    }
                    return self._send_json(
                        200,
                        {"id": outer._token_counter, "raw_token": token, "scopes": owner.get("scopes", [])},
                    )

                return self._send_json(404, {"detail": "Not found"})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        port = self.server.server_address[1]
        self.base_url = f"http://127.0.0.1:{port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def add_token(self, token: str, *, username: str | None = None, scopes=None) -> str:
        self.tokens[token] = {
            "username": username or self.username,
            "scopes": list(scopes or []),
        }
        return token

    def add_platform(self, platform_id: int, name: str, slug: str, fs_slug: str = "") -> None:
        self.platforms.append(
            {
                "id": platform_id,
                "name": name,
                "slug": slug,
                "fs_slug": fs_slug or slug,
                "rom_count": 0,
            }
        )

    def add_rom(
        self,
        rom_id: int,
        *,
        name: str,
        fs_name: str,
        platform_id: int,
        data: bytes | None = None,
        **extra,
    ) -> dict:
        rom = {
            "id": rom_id,
            "name": name,
            "fs_name": fs_name,
            "fs_name_no_ext": fs_name.rsplit(".", 1)[0],
            "fs_extension": fs_name.rsplit(".", 1)[1] if "." in fs_name else "",
            "platform_id": platform_id,
            "platform_slug": "",
            "platform_fs_slug": "",
            "has_file_on_disk": data is not None,
            "has_multiple_files": False,
            "has_simple_single_file": True,
            "fs_size_bytes": len(data) if data is not None else 0,
            "regions": ["USA"],
            "tags": [],
        }
        if data is not None:
            rom.update(rom_hashes(data))
            self.contents[(rom_id, fs_name)] = data
        rom.update(extra)
        self.roms.append(rom)
        return rom

    def public_detail(self, rom_id: int) -> dict:
        rom = next(r for r in self.roms if int(r["id"]) == rom_id)
        return {k: v for k, v in rom.items() if not k.startswith("_")}

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


def make_romm_library(server: FakeRommServer) -> None:
    server.add_platform(1, "Super Nintendo", "snes", "snes")
    server.add_rom(
        10,
        name="New Game (USA)",
        fs_name="New Game (USA).sfc",
        platform_id=1,
        data=b"rom-data-new",
    )
    server.add_rom(
        11,
        name="New Game (Europe)",
        fs_name="New Game (Europe).sfc",
        platform_id=1,
        data=b"rom-data-new-eu",
    )


def make_service_romm_fixture(server: FakeRommServer, use_romm_only: bool = True) -> None:
    """Populate the fake server with a ROM matching the catalog's New Game."""
    server.add_platform(1, "Super Nintendo", "snes", "snes")
    server.add_rom(
        10,
        name="New Game (USA)",
        fs_name="New Game (USA).sfc",
        platform_id=1,
        data=b"rom-data-new",
    )
    if not use_romm_only:
        server.add_rom(
            11,
            name="Unrelated Game (USA)",
            fs_name="Unrelated Game (USA).sfc",
            platform_id=1,
            data=b"unrelated",
        )
