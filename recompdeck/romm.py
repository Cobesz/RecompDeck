"""Safe, small RomM REST client used by RecompDeck.

Only the endpoints needed by RecompDeck live here. The client deliberately
keeps credentials out of URLs and logs, binds a stored token to the server
origin it was minted for, and refuses cross-origin redirects so a token or
proxy header cannot be forwarded to another host.
"""

from __future__ import annotations

import base64
import json
import re
import secrets
import ssl
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Optional

from . import __version__
from .errors import (
    Cancelled,
    RommAuthError,
    RommConfigError,
    RommDownloadError,
    RommError,
    RommNotFoundError,
    RommVersionError,
)
from .http import ssl_context

MIN_ROMM_VERSION = (5, 4, 1)
MIN_ROMM_VERSION_TEXT = "5.4.1"
USER_AGENT = f"RecompDeck/{__version__} (Decky Loader plugin)"
TOKEN_NAME = "RecompDeck"

# One token covers the phases RecompDeck is built for: reading the library,
# downloading ROMs/firmware and (later) saving selected saves. It excludes
# token management itself (me.write) so a stored token cannot mint or revoke
# other tokens.
ROMM_TOKEN_SCOPES = [
    "me.read",
    "platforms.read",
    "roms.read",
    "roms.user.read",
    "roms.user.write",
    "collections.read",
    "firmware.read",
    "assets.read",
    "assets.write",
    "devices.read",
    "devices.write",
]

MAX_DOWNLOAD_BYTES = 64 * 1024 * 1024 * 1024
MAX_SAVE_UPLOAD_BYTES = 256 * 1024 * 1024


def _host_netloc(parsed: urllib.parse.SplitResult) -> str:
    host = (parsed.hostname or "").lower()
    if ":" in host:
        host = f"[{host}]"
    try:
        port = parsed.port
    except ValueError as exc:
        raise RommConfigError("The RomM server URL has an invalid port.") from exc
    return f"{host}:{port}" if port is not None else host


def normalize_romm_url(raw: str) -> str:
    """Validate and normalize a RomM server address, adding https:// if absent."""
    if not isinstance(raw, str):
        raise RommConfigError("Enter the RomM server URL.")
    text = raw.strip()
    if not text:
        raise RommConfigError("Enter the RomM server URL.")
    if any(ord(ch) < 32 or ch.isspace() for ch in text):
        raise RommConfigError("The RomM server URL contains spaces or control characters.")
    if "\\" in text:
        raise RommConfigError("The RomM server URL contains an invalid backslash.")
    if "://" not in text:
        text = "https://" + text
    try:
        parsed = urllib.parse.urlsplit(text)
    except ValueError as exc:
        raise RommConfigError("The RomM server URL is not valid.") from exc
    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https"):
        raise RommConfigError("The RomM server URL must start with http:// or https://.")
    if parsed.username is not None or parsed.password is not None:
        raise RommConfigError(
            "Leave the user name and password out of the RomM URL; sign in below instead."
        )
    try:
        hostname = parsed.hostname
    except ValueError as exc:
        raise RommConfigError("The RomM server URL has an invalid host name.") from exc
    if not hostname:
        raise RommConfigError("The RomM server URL has no host name.")
    if parsed.query or parsed.fragment:
        raise RommConfigError("The RomM server URL must not contain a query string or #fragment.")
    path = parsed.path.rstrip("/")
    if path and not path.startswith("/"):
        path = "/" + path
    if "\\" in path or "\x00" in path or any(part in (".", "..") for part in path.split("/")):
        raise RommConfigError("The RomM server URL path is not valid.")
    return f"{scheme}://{_host_netloc(parsed)}{path}"


def romm_origin(url: str) -> str:
    """The normalized scheme + host + port origin used to bind a stored token."""
    parsed = urllib.parse.urlsplit(normalize_romm_url(url))
    port = parsed.port
    if port is None:
        port = 443 if parsed.scheme == "https" else 80
    host = (parsed.hostname or "").lower()
    if ":" in host:
        host = f"[{host}]"
    return f"{parsed.scheme.lower()}://{host}:{port}"


def _version_tuple(value: str) -> tuple[int, ...]:
    match = re.match(r"\s*v?(\d+(?:\.\d+)*)", value)
    if not match:
        return ()
    parts = [int(p) for p in match.group(1).split(".")]
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


def _error_detail(raw: bytes) -> str:
    if not raw:
        return ""
    try:
        data = json.loads(raw.decode("utf-8", "replace"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return ""
    if isinstance(data, dict):
        detail = data.get("detail")
        if isinstance(detail, str):
            return detail.strip()[:300]
        if isinstance(detail, list):
            parts = []
            for item in detail[:4]:
                if isinstance(item, dict) and isinstance(item.get("msg"), str):
                    parts.append(item["msg"])
            return "; ".join(parts)[:300]
    return ""


class _SameOriginRedirectHandler(urllib.request.HTTPRedirectHandler):
    def __init__(self, origin: str):
        super().__init__()
        self._origin = origin

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        absolute = urllib.parse.urljoin(req.full_url, newurl)
        try:
            same = romm_origin(absolute) == self._origin
        except RommConfigError:
            same = False
        if not same:
            raise RommError(
                "RomM redirected the request to another host. "
                "RecompDeck refused to send your sign-in there."
            )
        return super().redirect_request(req, fp, code, msg, headers, absolute)


class RommClient:
    """HTTP client for one RomM server and optional bearer token."""

    def __init__(
        self,
        base_url: str,
        *,
        token: str = "",
        token_origin: str = "",
        allow_insecure_ssl: bool = False,
        timeout: float = 30.0,
    ):
        self.base_url = normalize_romm_url(base_url)
        self.origin = romm_origin(self.base_url)
        self.token = token or ""
        self.token_origin = token_origin or ""
        self.allow_insecure_ssl = bool(allow_insecure_ssl)
        self.timeout = timeout
        self._opener_instance = urllib.request.build_opener(
            urllib.request.HTTPSHandler(context=self._ssl_context()),
            _SameOriginRedirectHandler(self.origin),
            *([urllib.request.ProxyHandler({})] if self._is_loopback() else []),
        )

    def _is_loopback(self) -> bool:
        host = (urllib.parse.urlsplit(self.base_url).hostname or "").lower()
        return host in ("localhost", "127.0.0.1", "::1")

    def _ssl_context(self) -> ssl.SSLContext:
        parsed = urllib.parse.urlsplit(self.base_url)
        if parsed.scheme != "https":
            return ssl_context()
        if not self.allow_insecure_ssl:
            return ssl_context()
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        return ctx

    def _auth_headers(self, *, auth: bool) -> dict[str, str]:
        if not auth or not self.token:
            return {}
        if not self.token_origin or self.token_origin != self.origin:
            raise RommAuthError(
                "The stored RomM sign-in belongs to a different server. Sign in again."
            )
        if any(ord(ch) < 33 or ord(ch) > 126 for ch in self.token):
            raise RommAuthError("The stored RomM API token contains invalid characters. Sign in again.")
        return {"Authorization": f"Bearer {self.token}"}

    def _headers(
        self,
        *,
        auth: bool = True,
        json_body: bool = False,
        accept: str = "application/json",
        extra: Optional[dict[str, str]] = None,
    ) -> dict[str, str]:
        headers = {"User-Agent": USER_AGENT, "Accept": accept}
        headers.update(self._auth_headers(auth=auth))
        if json_body:
            headers["Content-Type"] = "application/json"
        if extra:
            headers.update(extra)
        return headers

    def _request_raw(
        self,
        method: str,
        path: str,
        *,
        data: Optional[bytes] = None,
        content_type: Optional[str] = None,
        auth: bool = True,
        accept: str = "application/json",
        extra_headers: Optional[dict[str, str]] = None,
        timeout: Optional[float] = None,
    ) -> Any:
        headers = self._headers(
            auth=auth,
            json_body=False,
            accept=accept,
            extra=extra_headers,
        )
        if content_type:
            headers["Content-Type"] = content_type
        req = urllib.request.Request(self.base_url + path, data=data, headers=headers, method=method)
        try:
            with self._opener_instance.open(req, timeout=timeout or self.timeout) as resp:
                raw = resp.read()
                if resp.status == 204 or not raw:
                    return None
                try:
                    return json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    raise RommError("RomM returned an unreadable response.") from exc
        except RommError:
            raise
        except urllib.error.HTTPError as exc:
            try:
                raw = exc.read()
            except Exception:
                raw = b""
            finally:
                try:
                    exc.close()
                except Exception:
                    pass
            detail = _error_detail(raw)
            suffix = f" {detail}" if detail else ""
            if exc.code == 401:
                raise RommAuthError(f"RomM rejected the sign-in (401).{suffix}".strip()) from exc
            if exc.code == 403:
                raise RommAuthError(
                    f"RomM refused this action (403). Check the token's permissions.{suffix}".strip()
                ) from exc
            if exc.code == 404:
                raise RommNotFoundError(f"RomM could not find the requested item (404).{suffix}".strip()) from exc
            if exc.code == 409:
                raise RommError(
                    f"RomM reported a conflict (409).{suffix}".strip()
                ) from exc
            if exc.code == 413:
                raise RommError(f"RomM rejected the file because it is too large (413).{suffix}".strip()) from exc
            if exc.code == 422:
                raise RommError(f"RomM rejected the request (422).{suffix}".strip()) from exc
            if exc.code == 429:
                raise RommError("RomM is rate-limiting requests. Wait a moment and try again.") from exc
            raise RommError(f"RomM returned an error ({exc.code}).{suffix}".strip()) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            reason = getattr(exc, "reason", exc)
            raise RommError(f"Cannot reach RomM at {self.base_url}: {reason}") from exc

    def _request_json(
        self,
        method: str,
        path: str,
        *,
        body: Any = None,
        auth: bool = True,
        extra_headers: Optional[dict[str, str]] = None,
        timeout: Optional[float] = None,
    ) -> Any:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        return self._request_raw(
            method,
            path,
            data=data,
            content_type="application/json" if body is not None else None,
            auth=auth,
            extra_headers=extra_headers,
            timeout=timeout,
        )

    def _basic_request(
        self,
        method: str,
        path: str,
        username: str,
        password: str,
        *,
        body: Any = None,
    ) -> Any:
        raw_credentials = f"{username}:{password}".encode("utf-8")
        token = base64.b64encode(raw_credentials).decode("ascii")
        headers = self._headers(
            auth=False,
            json_body=body is not None,
            extra={"Authorization": f"Basic {token}"},
        )
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(self.base_url + path, data=data, headers=headers, method=method)
        try:
            with self._opener_instance.open(req, timeout=self.timeout) as resp:
                raw = resp.read()
                if resp.status == 204 or not raw:
                    return None
                try:
                    return json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    raise RommError("RomM returned an unreadable response.") from exc
        except RommError:
            raise
        except urllib.error.HTTPError as exc:
            try:
                raw = exc.read()
            except Exception:
                raw = b""
            finally:
                try:
                    exc.close()
                except Exception:
                    pass
            detail = _error_detail(raw)
            suffix = f" {detail}" if detail else ""
            if exc.code in (401, 403):
                raise RommAuthError(
                    "RomM rejected the username or password, or this account may not create API tokens."
                    f"{suffix}".strip()
                ) from exc
            if exc.code == 429:
                raise RommError("RomM is rate-limiting sign-in attempts. Wait a moment and try again.") from exc
            raise RommError(f"RomM sign-in failed ({exc.code}).{suffix}".strip()) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            reason = getattr(exc, "reason", exc)
            raise RommError(f"Cannot reach RomM at {self.base_url}: {reason}") from exc

    # ---- connection and authentication ----

    def heartbeat(self) -> dict[str, Any]:
        result = self._request_json("GET", "/api/heartbeat", auth=False)
        if not isinstance(result, dict):
            raise RommError("RomM's heartbeat response has an unexpected format.")
        return result

    def server_version(self, heartbeat: Optional[dict[str, Any]] = None) -> Optional[str]:
        data = heartbeat if heartbeat is not None else self.heartbeat()
        system = data.get("SYSTEM") if isinstance(data, dict) else None
        version = system.get("VERSION") if isinstance(system, dict) else None
        if not isinstance(version, str) or not version.strip():
            version = data.get("version") if isinstance(data, dict) else None
        return version.strip() if isinstance(version, str) and version.strip() else None

    def check_version(self, heartbeat: Optional[dict[str, Any]] = None) -> Optional[str]:
        version = self.server_version(heartbeat)
        if version:
            parsed = _version_tuple(version)
            if parsed and parsed < MIN_ROMM_VERSION:
                raise RommVersionError(
                    f"RomM {version} is too old. RecompDeck needs RomM {MIN_ROMM_VERSION_TEXT} or newer."
                )
        return version

    def mint_token(self, username: str, password: str, *, token_name: str = TOKEN_NAME) -> str:
        username = username.strip()
        if not username or not password:
            raise RommConfigError("Enter your RomM username and password.")
        self.check_version()
        result = self._basic_request(
            "POST",
            "/api/client-tokens",
            username,
            password,
            body={"name": token_name, "scopes": ROMM_TOKEN_SCOPES, "expires_in": "never"},
        )
        token = result.get("raw_token") if isinstance(result, dict) else None
        if not isinstance(token, str) or not token.strip():
            raise RommAuthError("RomM did not return a usable API token.")
        return token.strip()

    def exchange_pairing_code(self, code: str) -> str:
        normalized = "".join(str(code).split()).replace("-", "").upper()
        if not normalized:
            raise RommConfigError("Enter the pairing code RomM shows.")
        self.check_version()
        invalid = (
            "That pairing code is invalid or expired, or the token it belongs to was removed. "
            "Generate a new code in RomM and try again."
        )
        try:
            result = self._request_json(
                "POST",
                "/api/client-tokens/exchange",
                body={"code": normalized},
                auth=False,
            )
        except RommNotFoundError as exc:
            raise RommAuthError(invalid) from exc
        except RommAuthError as exc:
            raise RommAuthError(f"{invalid} ({exc})") from exc
        token = result.get("raw_token") if isinstance(result, dict) else None
        if not isinstance(token, str) or not token.strip():
            raise RommAuthError(invalid)
        return token.strip()

    def current_user(self) -> dict[str, Any]:
        result = self._request_json("GET", "/api/users/me")
        return result if isinstance(result, dict) else {}

    # ---- library ----

    def list_platforms(self) -> list[dict[str, Any]]:
        result = self._request_json("GET", "/api/platforms")
        if not isinstance(result, list):
            raise RommError("RomM's platform list has an unexpected format.")
        return [item for item in result if isinstance(item, dict)]

    def list_roms(
        self,
        platform_ids: list[int],
        *,
        limit: int = 100,
        offset: int = 0,
        with_files: bool = True,
    ) -> dict[str, Any]:
        params: list[tuple[str, str]] = [
            ("limit", str(limit)),
            ("offset", str(offset)),
            ("order_by", "id"),
            ("with_provider_metadata", "false"),
            ("with_char_index", "false"),
            ("with_filter_values", "false"),
            ("with_rom_id_index", "false"),
            ("with_total", "true" if offset == 0 else "false"),
            ("with_files", "true" if with_files else "false"),
        ]
        for platform_id in platform_ids:
            params.append(("platform_ids", str(int(platform_id))))
        query = urllib.parse.urlencode(params)
        result = self._request_json("GET", f"/api/roms?{query}")
        if isinstance(result, list):
            return {"items": [item for item in result if isinstance(item, dict)], "total": len(result)}
        if not isinstance(result, dict) or not isinstance(result.get("items"), list):
            raise RommError("RomM's ROM list has an unexpected format.")
        items = [item for item in result["items"] if isinstance(item, dict)]
        return {**result, "items": items}

    def get_rom(self, rom_id: int) -> dict[str, Any]:
        result = self._request_json("GET", f"/api/roms/{int(rom_id)}")
        if not isinstance(result, dict):
            raise RommError("RomM's ROM details have an unexpected format.")
        return result

    # ---- saves ----

    def list_saves(self, rom_id: int) -> list[dict[str, Any]]:
        result = self._request_json("GET", f"/api/saves?rom_id={int(rom_id)}")
        if isinstance(result, dict):
            items = result.get("items")
            if isinstance(items, list):
                result = items
        if not isinstance(result, list):
            raise RommError("RomM's save list has an unexpected format.")
        return [item for item in result if isinstance(item, dict)]

    def download_save_content(
        self,
        save_id: int,
        dest: Path,
        *,
        progress: Optional[Callable[[int, int], None]] = None,
        cancel=None,
    ) -> int:
        return self.download_to(
            f"/api/saves/{int(save_id)}/content",
            dest,
            progress=progress,
            cancel=cancel,
        )

    def upload_save(
        self,
        rom_id: int,
        file_path: Path,
        *,
        emulator: str = "recompdeck",
        slot: Optional[str] = "recompdeck",
        overwrite: bool = False,
        autocleanup: bool = True,
        autocleanup_limit: int = 10,
        content_hash: Optional[str] = None,
        cancel=None,
    ) -> dict[str, Any]:
        file_path = Path(file_path)
        if not file_path.is_file():
            raise RommError("The save file to upload no longer exists.")
        try:
            size = file_path.stat().st_size
        except OSError as exc:
            raise RommError(f"The save file could not be read: {exc}") from exc
        if size > MAX_SAVE_UPLOAD_BYTES:
            raise RommError("The save file is larger than RecompDeck allows to upload.")
        if cancel is not None and cancel.is_set():
            raise Cancelled("Upload cancelled.")
        try:
            data = file_path.read_bytes()
        except OSError as exc:
            raise RommError(f"The save file could not be read: {exc}") from exc
        if cancel is not None and cancel.is_set():
            raise Cancelled("Upload cancelled.")
        filename = file_path.name.replace("\r", "").replace("\n", "").replace('"', "_").replace("\\", "_")
        filename = filename.strip() or "save.bin"
        boundary = "----RecompDeck" + secrets.token_hex(16)
        head = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="saveFile"; filename="{filename}"\r\n'
            "Content-Type: application/octet-stream\r\n\r\n"
        ).encode("utf-8")
        tail = f"\r\n--{boundary}--\r\n".encode("utf-8")
        body = head + data + tail
        params: list[tuple[str, str]] = [
            ("rom_id", str(int(rom_id))),
            ("emulator", str(emulator or "recompdeck")),
        ]
        if slot:
            params.append(("slot", str(slot)))
        if overwrite:
            params.append(("overwrite", "true"))
        if content_hash:
            params.append(("content_hash", str(content_hash)))
        if autocleanup and slot:
            params.append(("autocleanup", "true"))
            params.append(("autocleanup_limit", str(max(1, int(autocleanup_limit)))))
        query = urllib.parse.urlencode(params)
        result = self._request_raw(
            "POST",
            f"/api/saves?{query}",
            data=body,
            content_type=f"multipart/form-data; boundary={boundary}",
            auth=True,
            accept="application/json",
        )
        if not isinstance(result, dict):
            raise RommError("RomM's save upload response has an unexpected format.")
        return result

    # ---- firmware ----

    def list_firmware(self) -> list[dict[str, Any]]:
        platforms = self.list_platforms()
        by_id = {
            int(item["id"]): item
            for item in platforms
            if isinstance(item.get("id"), int) or str(item.get("id", "")).isdigit()
        }
        out: list[dict[str, Any]] = []
        seen: set[tuple[int, str, str]] = set()
        for platform in platforms:
            firmware_list = platform.get("firmware")
            if not isinstance(firmware_list, list):
                continue
            for raw in firmware_list:
                if not isinstance(raw, dict) or raw.get("missing_from_fs"):
                    continue
                try:
                    firmware_id = int(raw.get("id"))
                except (TypeError, ValueError):
                    continue
                if firmware_id <= 0:
                    continue
                file_name = raw.get("file_name")
                if not isinstance(file_name, str) or not file_name.strip():
                    continue
                owner = platform
                raw_platform_id = raw.get("platform_id")
                if raw_platform_id is not None:
                    try:
                        owner = by_id.get(int(raw_platform_id), platform)
                    except (TypeError, ValueError):
                        owner = platform
                fs_slug = str(owner.get("fs_slug") or owner.get("slug") or "").strip()
                slug = str(owner.get("slug") or "").strip()
                if not fs_slug:
                    continue
                key = (firmware_id, file_name.strip(), fs_slug)
                if key in seen:
                    continue
                seen.add(key)
                row = dict(raw)
                row.update(
                    {
                        "id": firmware_id,
                        "file_name": file_name.strip(),
                        "platform_id": owner.get("id"),
                        "platform_slug": slug,
                        "platform_fs_slug": fs_slug,
                        "platform_name": str(owner.get("name") or slug or fs_slug),
                    }
                )
                out.append(row)
        out.sort(key=lambda item: (str(item.get("platform_name") or "").casefold(), str(item.get("file_name") or "").casefold(), int(item.get("id") or 0)))
        return out

    def download_firmware(
        self,
        firmware_id: int,
        filename: str,
        dest: Path,
        *,
        progress: Optional[Callable[[int, int], None]] = None,
        cancel=None,
    ) -> int:
        encoded = urllib.parse.quote(filename, safe="")
        return self.download_to(
            f"/api/firmware/{int(firmware_id)}/content/{encoded}",
            dest,
            progress=progress,
            cancel=cancel,
        )

    # ---- downloads ----

    def download_to(
        self,
        path: str,
        dest: Path,
        *,
        progress: Optional[Callable[[int, int], None]] = None,
        cancel=None,
        timeout: Optional[float] = None,
    ) -> int:
        dest = Path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        headers = self._headers(auth=True, accept="application/octet-stream")
        req = urllib.request.Request(self.base_url + path, headers=headers, method="GET")
        try:
            with self._opener_instance.open(req, timeout=timeout or self.timeout) as resp:
                length_header = resp.headers.get("Content-Length")
                total = int(length_header) if length_header and length_header.isdigit() else 0
                if total > MAX_DOWNLOAD_BYTES:
                    raise RommDownloadError("The RomM file is larger than RecompDeck allows.")
                done = 0
                with open(dest, "wb") as handle:
                    while True:
                        if cancel is not None and cancel.is_set():
                            raise Cancelled("Download cancelled.")
                        chunk = resp.read(128 * 1024)
                        if not chunk:
                            break
                        handle.write(chunk)
                        done += len(chunk)
                        if done > MAX_DOWNLOAD_BYTES:
                            raise RommDownloadError("The RomM file is larger than RecompDeck allows.")
                        if progress is not None:
                            progress(done, total or done)
                    handle.flush()
                if total and done != total:
                    raise RommDownloadError(
                        f"The RomM download was incomplete ({done} of {total} bytes)."
                    )
                if done == 0:
                    raise RommDownloadError("RomM returned an empty file.")
                return done
        except RommError:
            raise
        except urllib.error.HTTPError as exc:
            try:
                raw = exc.read()
            except Exception:
                raw = b""
            finally:
                try:
                    exc.close()
                except Exception:
                    pass
            detail = _error_detail(raw)
            suffix = f" {detail}" if detail else ""
            if exc.code in (401, 403):
                raise RommAuthError(f"RomM refused the download (HTTP {exc.code}).{suffix}".strip()) from exc
            if exc.code == 404:
                raise RommDownloadError(
                    f"RomM has no downloadable file for this ROM (404).{suffix}".strip()
                ) from exc
            raise RommDownloadError(f"RomM download failed (HTTP {exc.code}).{suffix}".strip()) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            reason = getattr(exc, "reason", exc)
            raise RommDownloadError(f"RomM download failed: {reason}") from exc

    def download_rom_content(
        self,
        rom_id: int,
        filename: str,
        dest: Path,
        *,
        file_ids: Optional[tuple[int, ...]] = None,
        progress: Optional[Callable[[int, int], None]] = None,
        cancel=None,
    ) -> int:
        encoded = urllib.parse.quote(filename, safe="")
        path = f"/api/roms/{int(rom_id)}/content/{encoded}"
        if file_ids:
            path += "?file_ids=" + ",".join(str(int(i)) for i in file_ids)
        return self.download_to(path, dest, progress=progress, cancel=cancel)
