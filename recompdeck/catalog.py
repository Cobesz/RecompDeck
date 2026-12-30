"""Catalog loading and the shared release metadata service."""

from __future__ import annotations

import copy
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from .errors import NetworkError
from .http import CachedJson, HttpClient, JsonCache
from .util import read_json


def _normalize_entry(entry: dict) -> dict:
    host = str(entry.get("host") or "").strip().lower()
    repo = entry.get("repo")
    if not isinstance(repo, str):
        return entry
    if host == "forgejo" and not repo.startswith("forgejo:"):
        cleaned = repo.strip().rstrip("/")
        if "://" in cleaned:
            cleaned = cleaned.split("://", 1)[1]
        if cleaned.endswith(".git"):
            cleaned = cleaned[:-4]
        parts = cleaned.split("/")
        if len(parts) >= 3:
            server = parts[0].lower()
            entry["repo"] = "forgejo:" + server + "/" + "/".join(parts[1:3])
    elif host == "gitlab" and not repo.startswith("gitlab:"):
        cleaned = repo.strip().rstrip("/")
        if "://" in cleaned:
            cleaned = cleaned.split("://", 1)[1]
        if cleaned.startswith("gitlab.com/"):
            cleaned = cleaned[len("gitlab.com/") :]
        if cleaned.endswith(".git"):
            cleaned = cleaned[:-4]
        entry["repo"] = "gitlab:" + cleaned
    elif host == "sourceforge" and not repo.startswith("sourceforge:"):
        cleaned = repo.strip().rstrip("/").lower()
        if "/" in cleaned:
            cleaned = cleaned.rsplit("/", 1)[-1]
        entry["repo"] = "sourceforge:" + cleaned
    return entry


# RecompLauncher splits newer catalog entries into versioned ``apps_min``
# chunks. We understand the entry format up to this client version; the
# Android-only chunk uses a much higher sentinel and is skipped here.
_SUPPORTED_CATALOG_VERSION = "1.0.0"


def _catalog_version_key(version: Any) -> Optional[tuple]:
    text = str(version or "").strip()
    match = re.match(r"^(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?$", text)
    if not match:
        return None
    pre = match.group(4)
    if pre is None:
        pre_key: tuple = (1, ())
    else:
        pre_key = (
            0,
            tuple(
                (0, int(part)) if part.isdigit() else (1, part.lower())
                for part in re.split(r"[.-]", pre)
                if part
            ),
        )
    return (int(match.group(1)), int(match.group(2)), int(match.group(3)), pre_key)


def normalize_catalog(raw: Any) -> dict:
    if not isinstance(raw, dict):
        raise NetworkError("The catalog has an unexpected format.")
    cat = copy.deepcopy(raw)
    apps = cat.get("apps")
    if not isinstance(apps, list):
        raise NetworkError("The catalog does not contain an apps list.")
    normalized: list[dict] = []
    seen: set[str] = set()
    for raw_app in apps:
        if isinstance(raw_app, dict) and isinstance(raw_app.get("id"), str):
            entry = _normalize_entry(raw_app)
            normalized.append(entry)
            seen.add(entry["id"])
    supported = _catalog_version_key(_SUPPORTED_CATALOG_VERSION)
    extra = cat.get("apps_min")
    if isinstance(extra, list):
        for chunk in extra:
            if not isinstance(chunk, dict) or chunk.get("gone"):
                continue
            minimum = _catalog_version_key(chunk.get("min"))
            if minimum is None or supported is None or minimum > supported:
                continue
            chunk_apps = chunk.get("apps")
            if not isinstance(chunk_apps, list):
                continue
            for raw_app in chunk_apps:
                if not isinstance(raw_app, dict):
                    continue
                app_id = raw_app.get("id")
                if not isinstance(app_id, str) or not app_id or app_id in seen:
                    continue
                normalized.append(_normalize_entry(raw_app))
                seen.add(app_id)
    cat["apps"] = normalized
    return cat


def load_launcher_play_scores(launcher_data_dir: Optional[Path]) -> dict:
    """Read RecompLauncher's cached PC playability scores (score, ratings, verdicts)."""
    if not launcher_data_dir:
        return {}
    path = Path(launcher_data_dir) / "cache" / "play-scores.json"
    try:
        raw = read_json(path)
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    pc = raw.get("pc")
    return pc if isinstance(pc, dict) else {}


def app_by_id(catalog: dict, app_id: str) -> Optional[dict]:
    for app in catalog.get("apps", []):
        if isinstance(app, dict) and app.get("id") == app_id:
            return app
    return None


@dataclass
class CatalogData:
    data: dict
    offline: bool = False
    age: int = 0
    from_recomp_launcher: bool = False


class CatalogService:
    def __init__(
        self,
        http: HttpClient,
        cache: JsonCache,
        *,
        launcher_data_dir: Optional[Path] = None,
        api_base: Optional[str] = None,
    ):
        self.http = http
        self.cache = cache
        self.launcher_data_dir = Path(launcher_data_dir) if launcher_data_dir else None
        self.api_base = (api_base or http.api_base).rstrip("/")

    def _launcher_catalog(self) -> Optional[dict]:
        if not self.launcher_data_dir:
            return None
        path = self.launcher_data_dir / "cache" / "pc-catalog.json"
        try:
            raw = read_json(path)
            return normalize_catalog(raw)
        except (OSError, ValueError, NetworkError):
            return None

    def get(self, *, force: bool = False) -> CatalogData:
        url = f"{self.api_base}/pc-catalog.json"
        validator = lambda data: isinstance(data, dict) and isinstance(data.get("apps"), list)
        try:
            got: CachedJson = self.cache.get_json(
                "catalog", url, ttl=3600, force=force, validator=validator
            )
            return CatalogData(normalize_catalog(got.data), offline=got.offline, age=got.age)
        except NetworkError:
            fallback = self._launcher_catalog()
            if fallback is not None:
                return CatalogData(fallback, offline=True, age=0, from_recomp_launcher=True)
            raise

    def entry(self, catalog: dict, app_id: str) -> Optional[dict]:
        return app_by_id(catalog, app_id)
