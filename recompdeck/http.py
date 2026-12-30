"""HTTP client, release URL validation and a small ETag-aware JSON cache."""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional

from . import __version__
from .errors import Cancelled, NetworkError
from .util import atomic_write_json, read_json, sha256_file


USER_AGENT = f"RecompDeck/{__version__} (Decky Loader plugin)"
_SSL_CONTEXT: Optional[ssl.SSLContext] = None


def ssl_context() -> ssl.SSLContext:
    """The shared verified TLS context used by outbound HTTPS requests."""
    return _ssl_context()


def _ssl_context() -> ssl.SSLContext:
    """Use the system CA bundle when an embedded Python lacks its default path."""
    global _SSL_CONTEXT
    if _SSL_CONTEXT is not None:
        return _SSL_CONTEXT
    candidates: list[str] = []
    env_file = os.environ.get("SSL_CERT_FILE", "")
    if env_file:
        candidates.append(env_file)
    candidates.extend(
        [
            "/etc/ssl/certs/ca-certificates.crt",
            "/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem",
            "/etc/pki/tls/certs/ca-bundle.crt",
            "/usr/local/share/certs/ca-root-nss.crt",
        ]
    )
    try:
        import certifi  # type: ignore

        candidates.append(certifi.where())
    except Exception:
        pass
    for candidate in candidates:
        if not candidate or not os.path.isfile(candidate):
            continue
        try:
            ctx = ssl.create_default_context(cafile=candidate)
            if ctx.get_ca_certs():
                _SSL_CONTEXT = ctx
                return ctx
        except (OSError, ssl.SSLError, ValueError):
            continue
    _SSL_CONTEXT = ssl.create_default_context()
    return _SSL_CONTEXT


def _is_loopback(host: str) -> bool:
    return host in ("localhost", "127.0.0.1", "::1")


def _check_url_safe(url: str) -> urllib.parse.ParseResult:
    parsed = urllib.parse.urlparse(url)
    if parsed.username or parsed.password:
        raise NetworkError("URLs with embedded credentials are not allowed.")
    if parsed.scheme == "https":
        pass
    elif parsed.scheme == "http" and parsed.hostname and _is_loopback(parsed.hostname):
        pass
    else:
        raise NetworkError("Only HTTPS URLs are allowed.")
    if not parsed.hostname:
        raise NetworkError("Invalid URL.")
    lower_path = parsed.path.lower()
    if "/../" in lower_path or "/./" in lower_path or "%2e%2e" in lower_path or "%2f" in lower_path:
        raise NetworkError("Suspicious path in download URL.")
    return parsed


def _host_suffix(host: str, suffix: str) -> bool:
    return host == suffix or host.endswith("." + suffix)


def validate_download_url(url: str, repo: str, api_base: str) -> None:
    """Allow only the project's own release hosts (plus the configured API host)."""
    parsed = _check_url_safe(url)
    host = (parsed.hostname or "").lower()
    path = parsed.path.lower()
    if host and _is_loopback(host):
        return
    api_host = (urllib.parse.urlparse(api_base).hostname or "").lower()
    if api_host and host == api_host:
        return
    if repo.startswith("forgejo:"):
        server = repo[len("forgejo:") :].split("/", 1)[0].lower()
        rest = repo[len("forgejo:") :].split("/")[1:]
        if host != server or len(rest) < 2:
            raise NetworkError("File does not come from this project's Forgejo server.")
        project = f"/{rest[0].lower()}/{rest[1].lower()}/"
        if not (path.startswith(project) or path.startswith("/attachments/")):
            raise NetworkError("File does not belong to this Forgejo project.")
        return
    if repo.startswith("sourceforge:"):
        name = repo[len("sourceforge:") :].lower()
        if not (_host_suffix(host, "sourceforge.net")):
            raise NetworkError("File does not come from SourceForge.")
        if host == "sourceforge.net" and not path.startswith(f"/projects/{name}/files/"):
            raise NetworkError("File does not belong to this SourceForge project.")
        return
    if repo.startswith("gitlab:"):
        project = repo[len("gitlab:") :].strip("/").lower()
        if host != "gitlab.com" or not (
            path.startswith(f"/{project}/") or path.startswith("/-/project/")
        ):
            raise NetworkError("File does not belong to this GitLab project.")
        return
    # GitHub (owner/repo): releases, API asset redirects and GitHub's signed asset hosts.
    if host in ("github.com", "api.github.com", "codeload.github.com"):
        parts = repo.strip("/").split("/")
        if len(parts) == 2 and host == "github.com":
            if f"/{parts[0].lower()}/{parts[1].lower()}/" not in path:
                raise NetworkError("File does not belong to this GitHub repository.")
        return
    if host in ("objects.githubusercontent.com", "release-assets.githubusercontent.com"):
        return
    raise NetworkError("Download comes from a host that is not allowed.")


class _ValidatingRedirectHandler(urllib.request.HTTPRedirectHandler):
    def __init__(self, validator: Optional[Callable[[str], None]]):
        super().__init__()
        self._validator = validator

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if self._validator is not None:
            self._validator(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def open_url(
    url: str,
    *,
    headers: Optional[dict[str, str]] = None,
    timeout: float = 20,
    redirect_validator: Optional[Callable[[str], None]] = None,
    method: str = "GET",
):
    parsed = _check_url_safe(url)
    req_headers = {
        "User-Agent": USER_AGENT,
        "Accept": "*/*",
    }
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers, method=method)
    handlers: list[Any] = [
        urllib.request.HTTPSHandler(context=_ssl_context()),
        _ValidatingRedirectHandler(redirect_validator),
    ]
    if parsed.hostname and _is_loopback(parsed.hostname):
        handlers.append(urllib.request.ProxyHandler({}))
    opener = urllib.request.build_opener(*handlers)
    return opener.open(req, timeout=timeout)


@dataclass
class CachedJson:
    data: Any
    offline: bool = False
    age: int = 0
    from_cache: bool = False


class JsonCache:
    def __init__(self, cache_dir: Path, timeout: float = 15.0):
        self.dir = Path(cache_dir)
        self.timeout = timeout

    def _paths(self, key: str) -> tuple[Path, Path]:
        digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]
        return self.dir / f"{digest}.json", self.dir / f"{digest}.meta.json"

    def _load(self, data_path: Path, meta_path: Path, validator: Optional[Callable[[Any], bool]]):
        try:
            data = read_json(data_path)
        except (OSError, ValueError):
            return None, None
        if validator is not None and not validator(data):
            return None, None
        try:
            meta = read_json(meta_path)
            if not isinstance(meta, dict):
                meta = {}
        except (OSError, ValueError):
            meta = {}
        return data, meta

    def get_json(
        self,
        key: str,
        url: str,
        *,
        ttl: float = 3600,
        force: bool = False,
        validator: Optional[Callable[[Any], bool]] = None,
        headers: Optional[dict[str, str]] = None,
        timeout: Optional[float] = None,
        extra_headers_out: Optional[dict] = None,
    ) -> CachedJson:
        data_path, meta_path = self._paths(key)
        cached, meta = self._load(data_path, meta_path, validator)
        now = time.time()
        fetched_at = float(meta.get("fetched_at", 0)) if meta else 0.0
        age = max(0, int(now - fetched_at)) if fetched_at else 0
        if cached is not None and not force and fetched_at and (now - fetched_at) < ttl:
            return CachedJson(cached, offline=False, age=age, from_cache=True)
        req_headers = dict(headers or {})
        if cached is not None and meta:
            if meta.get("etag"):
                req_headers["If-None-Match"] = str(meta["etag"])
            if meta.get("modified"):
                req_headers["If-Modified-Since"] = str(meta["modified"])
        try:
            resp = open_url(url, headers=req_headers, timeout=timeout or self.timeout)
            with resp:
                body = resp.read()
                resp_headers = dict(resp.headers.items())
            try:
                data = json.loads(body.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise NetworkError("The server did not return valid JSON.") from exc
            if validator is not None and not validator(data):
                raise NetworkError("The server returned unexpected data.")
            new_meta = {
                "url": url,
                "fetched_at": time.time(),
                "etag": resp_headers.get("ETag") or resp_headers.get("etag"),
                "modified": resp_headers.get("Last-Modified") or resp_headers.get("last-modified"),
            }
            self.dir.mkdir(parents=True, exist_ok=True)
            atomic_write_json(data_path, data, mode=0o600)
            atomic_write_json(meta_path, new_meta, mode=0o600)
            if extra_headers_out is not None:
                extra_headers_out.update(resp_headers)
            return CachedJson(data, offline=False, age=0, from_cache=False)
        except urllib.error.HTTPError as exc:
            code = exc.code
            with contextlib.suppress(Exception):
                exc.close()
            if code == 304 and cached is not None:
                new_meta = dict(meta or {})
                new_meta["fetched_at"] = time.time()
                self.dir.mkdir(parents=True, exist_ok=True)
                atomic_write_json(meta_path, new_meta, mode=0o600)
                return CachedJson(cached, offline=False, age=0, from_cache=True)
            if cached is not None:
                return CachedJson(cached, offline=True, age=age, from_cache=True)
            raise NetworkError(f"Server returned status {code}.") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            if cached is not None:
                return CachedJson(cached, offline=True, age=age, from_cache=True)
            reason = getattr(exc, "reason", exc)
            raise NetworkError(f"Cannot reach the server: {reason}") from exc

    def fetch_json(
        self,
        url: str,
        *,
        validator: Optional[Callable[[Any], bool]] = None,
        headers: Optional[dict[str, str]] = None,
        timeout: Optional[float] = None,
    ) -> Any:
        try:
            resp = open_url(url, headers=headers, timeout=timeout or self.timeout)
            with resp:
                body = resp.read()
            data = json.loads(body.decode("utf-8"))
        except urllib.error.HTTPError as exc:
            code = exc.code
            with contextlib.suppress(Exception):
                exc.close()
            raise NetworkError(f"Server returned status {code}.") from exc
        except (urllib.error.URLError, TimeoutError, OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise NetworkError(f"Could not fetch data: {exc}") from exc
        if validator is not None and not validator(data):
            raise NetworkError("The server returned unexpected data.")
        return data


class HttpClient:
    def __init__(self, api_base: str = "https://recomplauncher.com", timeout: float = 20.0):
        self.api_base = api_base.rstrip("/")
        self.timeout = timeout
        self.max_download = 8 * 1024 * 1024 * 1024

    def request_json(
        self,
        url: str,
        *,
        headers: Optional[dict[str, str]] = None,
        timeout: Optional[float] = None,
    ) -> Any:
        try:
            resp = open_url(url, headers=headers, timeout=timeout or self.timeout)
            with resp:
                body = resp.read()
            return json.loads(body.decode("utf-8"))
        except urllib.error.HTTPError as exc:
            code = exc.code
            with contextlib.suppress(Exception):
                exc.close()
            raise NetworkError(f"Server returned status {code}.") from exc
        except (urllib.error.URLError, TimeoutError, OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise NetworkError(f"Could not fetch data: {exc}") from exc

    def download_public_asset(
        self,
        url: str,
        dest: Path,
        *,
        max_bytes: int = 8 * 1024 * 1024,
    ) -> int:
        """Download a public HTTPS image asset (for Steam shortcut art)."""
        dest = Path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.with_name(dest.name + ".part")
        validator = lambda target: _check_url_safe(target)
        try:
            validator(url)
            with open_url(url, timeout=self.timeout, redirect_validator=validator) as resp:
                length_header = resp.headers.get("Content-Length")
                if length_header and length_header.isdigit() and int(length_header) > max_bytes:
                    raise NetworkError("The image file is larger than allowed.")
                done = 0
                with open(part, "wb") as handle:
                    while True:
                        chunk = resp.read(128 * 1024)
                        if not chunk:
                            break
                        handle.write(chunk)
                        done += len(chunk)
                        if done > max_bytes:
                            raise NetworkError("The image file is larger than allowed.")
                    handle.flush()
                    os.fsync(handle.fileno())
            os.replace(part, dest)
            return done
        except urllib.error.HTTPError as exc:
            code = exc.code
            with contextlib.suppress(Exception):
                exc.close()
            raise NetworkError(f"Image download failed: server returned status {code}.") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise NetworkError(f"Image download failed: {getattr(exc, 'reason', exc)}") from exc
        finally:
            try:
                if part.exists():
                    part.unlink()
            except OSError:
                pass

    def download(
        self,
        url: str,
        dest: Path,
        *,
        repo: str,
        expected_sha256: str,
        expected_size: int = 0,
        progress: Optional[Callable[[int, int], None]] = None,
        cancel: Optional[threading.Event] = None,
        filename: str = "",
    ) -> tuple[str, int]:
        dest = Path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.with_name(dest.name + ".part")
        validator = lambda target: validate_download_url(target, repo, self.api_base)
        validator(url)
        headers = {}
        if filename:
            headers["Accept"] = "application/octet-stream"
        try:
            resp = open_url(
                url,
                headers=headers,
                timeout=self.timeout,
                redirect_validator=validator,
            )
            with resp:
                length_header = resp.headers.get("Content-Length")
                total = int(length_header) if length_header and length_header.isdigit() else int(expected_size or 0)
                if total > self.max_download:
                    raise NetworkError("The file is too large to download.")
                done = 0
                import hashlib

                digest = hashlib.sha256()
                with open(part, "wb") as f:
                    while True:
                        if cancel is not None and cancel.is_set():
                            raise Cancelled("Download cancelled.")
                        chunk = resp.read(256 * 1024)
                        if not chunk:
                            break
                        f.write(chunk)
                        digest.update(chunk)
                        done += len(chunk)
                        if done > self.max_download:
                            raise NetworkError("The file is larger than allowed.")
                        if progress is not None:
                            progress(done, total or done)
                    f.flush()
                    os.fsync(f.fileno())
            got_sha = digest.hexdigest()
            if expected_sha256 and got_sha.lower() != expected_sha256.lower():
                raise NetworkError(
                    "The SHA-256 of the download does not match. The file was not installed."
                )
            if expected_size and done != expected_size:
                raise NetworkError(
                    f"The download is incomplete ({done} of {expected_size} bytes)."
                )
            os.replace(part, dest)
            return got_sha, done
        except urllib.error.HTTPError as exc:
            code = exc.code
            with contextlib.suppress(Exception):
                exc.close()
            raise NetworkError(f"Download failed: server returned status {code}.") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise NetworkError(f"Download failed: {getattr(exc, 'reason', exc)}") from exc
        finally:
            if part.exists():
                try:
                    part.unlink()
                except OSError:
                    pass
