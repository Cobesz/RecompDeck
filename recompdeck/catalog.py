"""Catalog loading and the shared release metadata service."""

from __future__ import annotations

import copy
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


def normalize_catalog(raw: Any) -> dict:
    if not isinstance(raw, dict):
        raise NetworkError("The catalog has an unexpected format.")
    cat = copy.deepcopy(raw)
    apps = cat.get("apps")
    if not isinstance(apps, list):
        raise NetworkError("The catalog does not contain an apps list.")
    normalized: list[dict] = []
    for raw_app in apps:
        if isinstance(raw_app, dict) and isinstance(raw_app.get("id"), str):
            normalized.append(_normalize_entry(raw_app))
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
