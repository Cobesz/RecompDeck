"""Release lookups and update decisions, following RecompLauncher's rules."""

from __future__ import annotations

import urllib.error
import urllib.parse
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from . import assets as asset_rules
from .errors import NetworkError, ReleaseError
from .http import CachedJson, HttpClient, JsonCache, open_url
from .util import (
    parse_iso_time,
    read_json,
    same_tag,
    version_greater,
    is_version_tag,
)


def repo_ok(repo: str) -> bool:
    if not repo or not isinstance(repo, str):
        return False
    if repo.startswith("forgejo:"):
        rest = repo[len("forgejo:") :]
        parts = rest.split("/")
        return len(parts) == 3 and all(parts) and "." in parts[0]
    if repo.startswith(("gitlab:", "sourceforge:")):
        rest = repo.split(":", 1)[1]
        return len(rest.strip("/").split("/")) >= 1 and " " not in rest
    parts = repo.split("/")
    return len(parts) == 2 and all(p and p not in (".", "..") for p in parts)


def _measure(age: float, offline: bool, from_cache: bool) -> None:
    return None


@dataclass
class ReleaseList:
    data: list[dict]
    offline: bool = False
    age: int = 0


class ReleaseService:
    def __init__(
        self,
        http: HttpClient,
        cache: JsonCache,
        *,
        launcher_data_dir: Optional[Path] = None,
        api_base: Optional[str] = None,
        github_api: str = "https://api.github.com",
    ):
        self.http = http
        self.cache = cache
        self.launcher_data_dir = Path(launcher_data_dir) if launcher_data_dir else None
        self.api_base = (api_base or http.api_base).rstrip("/")
        self.github_api = github_api.rstrip("/")

    # ---- URLs ----
    def releases_url(self, repo: str) -> str:
        if repo.startswith("sourceforge:"):
            name = repo[len("sourceforge:") :]
            return f"{self.api_base}/api/sf.php?repo={urllib.parse.quote(name, safe='')}"
        if repo.startswith("forgejo:"):
            rest = repo[len("forgejo:") :]
            server, owner, name = rest.split("/", 2)
            return f"https://{server}/api/v1/repos/{urllib.parse.quote(owner, safe='')}/{urllib.parse.quote(name, safe='')}/releases?limit=30"
        if repo.startswith("gitlab:"):
            path = repo[len("gitlab:") :]
            return f"{self.api_base}/api/gl.php?repo={urllib.parse.quote(path, safe='')}"
        return f"{self.api_base}/api/gh.php?repo={urllib.parse.quote(repo, safe='/')}"

    def _github_url(self, repo: str) -> str:
        return f"{self.github_api}/repos/{repo}/releases?per_page=30"

    def _launcher_cache_file(self, repo: str) -> Optional[Path]:
        if not self.launcher_data_dir:
            return None
        safe = repo.replace(":", "_").replace("/", "__")
        return self.launcher_data_dir / "cache" / "releases" / f"{safe}.json"

    def _read_launcher_cache(self, repo: str) -> Optional[list[dict]]:
        path = self._launcher_cache_file(repo)
        if not path:
            return None
        try:
            data = read_json(path)
            if isinstance(data, list):
                return self._normalize_releases(data)
        except (OSError, ValueError):
            pass
        return None

    @staticmethod
    def _normalize_releases(raw: Any) -> list[dict]:
        if not isinstance(raw, list):
            raise NetworkError("Release list has an unexpected format.")
        out = []
        for item in raw:
            if not isinstance(item, dict) or not isinstance(item.get("tag_name"), str):
                continue
            rel = dict(item)
            rel["draft"] = bool(item.get("draft", False))
            rel["prerelease"] = bool(item.get("prerelease", False))
            assets = item.get("assets")
            rel["assets"] = [a for a in assets if isinstance(a, dict) and isinstance(a.get("name"), str)] if isinstance(assets, list) else []
            out.append(rel)
        return out

    def _is_site_only(self, repo: str) -> bool:
        return repo.startswith(("gitlab:", "sourceforge:"))

    def _has_stable(self, rels: list[dict]) -> bool:
        return any(not r.get("draft") and not r.get("prerelease") for r in rels)

    def _append_older_stable(self, repo: str, url: str, rels: list[dict], key: str) -> list[dict]:
        if len(rels) < 30 or self._has_stable(rels):
            return rels
        for page in range(2, 7):
            joiner = "&" if "?" in url else "?"
            page_url = f"{url}{joiner}page={page}"
            try:
                got = self.cache.get_json(
                    f"{key}:page:{page}",
                    page_url,
                    ttl=6 * 3600,
                    validator=lambda d: isinstance(d, list),
                )
                page_rels = self._normalize_releases(got.data)
            except NetworkError:
                break
            for r in page_rels:
                if not r.get("draft") and not r.get("prerelease"):
                    rels.append(r)
                    return rels
            if len(page_rels) < 30:
                break
        return rels

    def get_releases(
        self, repo: str, *, force: bool = False, ttl: float = 6 * 3600
    ) -> ReleaseList:
        if not repo_ok(repo):
            raise ReleaseError("Invalid project reference.")
        url = self.releases_url(repo)
        key = "releases:" + repo
        try:
            got: CachedJson = self.cache.get_json(
                key, url, ttl=ttl, force=force, validator=lambda d: isinstance(d, list)
            )
            rels = self._normalize_releases(got.data)
            rels = self._append_older_stable(repo, url, rels, key)
            return ReleaseList(rels, offline=got.offline, age=got.age)
        except NetworkError as first_error:
            if not self._is_site_only(repo):
                try:
                    gh_key = "releases-gh:" + repo
                    got = self.cache.get_json(
                        gh_key,
                        self._github_url(repo),
                        ttl=ttl,
                        force=force,
                        validator=lambda d: isinstance(d, list),
                        headers={"Accept": "application/vnd.github+json"},
                    )
                    rels = self._normalize_releases(got.data)
                    rels = self._append_older_stable(repo, self._github_url(repo), rels, gh_key)
                    return ReleaseList(rels, offline=got.offline, age=got.age)
                except NetworkError:
                    pass
            cached = self._read_launcher_cache(repo)
            if cached is not None:
                return ReleaseList(cached, offline=True, age=0)
            raise first_error

    def _release_by_tag_url(self, repo: str, tag: str) -> Optional[str]:
        quoted = urllib.parse.quote(tag, safe="")
        if repo.startswith("forgejo:"):
            rest = repo[len("forgejo:") :]
            server, owner, name = rest.split("/", 2)
            return f"https://{server}/api/v1/repos/{urllib.parse.quote(owner, safe='')}/{urllib.parse.quote(name, safe='')}/releases/tags/{quoted}"
        if self._is_site_only(repo):
            return None
        return f"{self.github_api}/repos/{repo}/releases/tags/{quoted}"

    def find_release(
        self, repo: str, rels: list[dict], tag: str, *, offline: bool = False
    ) -> Optional[dict]:
        for rel in rels:
            if not rel.get("draft") and same_tag(rel["tag_name"], tag):
                return rel
        url = self._release_by_tag_url(repo, tag)
        if not url:
            if offline:
                raise NetworkError("The site is offline and this release is not in the list.")
            return None
        try:
            resp = open_url(url, headers={"Accept": "application/json"}, timeout=self.http.timeout)
            with resp:
                import json

                data = json.loads(resp.read().decode("utf-8"))
            if not isinstance(data, dict) or not isinstance(data.get("tag_name"), str):
                return None
            rel = self._normalize_releases([data])[0]
            ts = parse_iso_time(rel.get("published_at")) or 0
            inserted = False
            for i, other in enumerate(rels):
                other_ts = parse_iso_time(other.get("published_at")) or 0
                if ts > other_ts:
                    rels.insert(i, rel)
                    inserted = True
                    break
            if not inserted:
                rels.append(rel)
            return rel
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return None
            raise NetworkError(f"Release lookup failed (status {exc.code}).") from exc
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            raise NetworkError(f"Release lookup failed: {exc}") from exc

    # ---- release selection ----
    @staticmethod
    def asset_pattern(entry: Optional[dict], os_name: str = "linux") -> Optional[str]:
        if not isinstance(entry, dict):
            return None
        value = entry.get("assets")
        if isinstance(value, dict) and isinstance(value.get(os_name), str):
            return value[os_name]
        return None

    @classmethod
    def build_asset(
        cls, release: dict, entry: Optional[dict], os_name: str = "linux", arch: str = "x64"
    ) -> Optional[dict]:
        return asset_rules.pick(
            release.get("assets") or [],
            os_name,
            arch,
            cls.asset_pattern(entry, os_name),
        )

    @staticmethod
    def catalog_tag_for(entry: Optional[dict], os_name: str = "linux") -> Optional[str]:
        if not isinstance(entry, dict):
            return None
        own_key = "linux_tag" if os_name == "linux" else "macos_tag" if os_name == "macos" else ""
        if own_key:
            own = entry.get(own_key)
            if isinstance(own, str) and own.strip():
                return own.strip()
        tag = entry.get("tag")
        if isinstance(tag, str) and tag.strip():
            return tag.strip()
        return None

    @staticmethod
    def looks_linux(asset_name: str) -> bool:
        n = asset_name.lower()
        return bool(n) and ("linux" in n or n.endswith(".appimage") or n.endswith(".flatpak"))

    @classmethod
    def fits_update(
        cls, installed: dict, entry: Optional[dict], release: dict, os_name: str = "linux", arch: str = "x64"
    ) -> bool:
        return cls.build_asset(release, entry, os_name, arch) is not None

    @classmethod
    def _newer_than_gone(cls, release: dict, installed: dict) -> bool:
        rel_tag = release.get("tag_name", "")
        old_tag = str(installed.get("tag") or "")
        if is_version_tag(rel_tag) and is_version_tag(old_tag):
            return not version_greater(old_tag, rel_tag)
        published = parse_iso_time(release.get("published_at"))
        if published is None:
            return False
        return published > int(installed.get("updated_at") or installed.get("installed_at") or 0)

    @classmethod
    def _latest_for(cls, rels: list[dict], installed_tag: str) -> Optional[dict]:
        published_before = [r for r in rels if not r.get("draft")]
        if not published_before:
            return None
        current = next((r for r in published_before if same_tag(r["tag_name"], installed_tag)), None)
        on_pre = bool(current and current.get("prerelease"))
        stable = [r for r in published_before if not r.get("prerelease")]
        if on_pre:
            candidate = published_before[0]
        else:
            candidate = stable[0] if stable else published_before[0]
        if current is not None:
            try:
                ci = published_before.index(current)
                ri = published_before.index(candidate)
                if ri > ci:
                    return None
            except ValueError:
                pass
        if not on_pre and not same_tag(candidate["tag_name"], installed_tag):
            if is_version_tag(candidate["tag_name"]) and is_version_tag(installed_tag):
                if version_greater(installed_tag, candidate["tag_name"]):
                    return None
        return candidate

    @classmethod
    def _with_build(
        cls, rels: list[dict], newest: dict, entry: Optional[dict], os_name: str, arch: str
    ) -> Optional[dict]:
        try:
            start = rels.index(newest)
        except ValueError:
            start = 0
        for rel in rels[start:]:
            if rel.get("draft"):
                continue
            if cls.build_asset(rel, entry, os_name, arch) is not None:
                return rel
        return None

    @classmethod
    def choose_update(
        cls, installed: dict, entry: Optional[dict], rels: list[dict], *, os_name: str = "linux", arch: str = "x64"
    ) -> Optional[dict]:
        if installed.get("pinned") or installed.get("local") or installed.get("proton"):
            return None
        old_tag = str(installed.get("tag") or "")
        checked = cls.catalog_tag_for(entry, os_name)
        if checked:
            if same_tag(checked, old_tag):
                return None
            rel = next((r for r in rels if not r.get("draft") and same_tag(r["tag_name"], checked)), None)
            if rel is None:
                return None
            if cls.build_asset(rel, entry, os_name, arch) is None:
                return None
            current_idx = next((i for i, r in enumerate(rels) if same_tag(r["tag_name"], old_tag)), None)
            rel_idx = rels.index(rel)
            newer = (rel_idx < current_idx) if current_idx is not None else cls._newer_than_gone(rel, installed)
            return rel if newer else None
        newest = cls._latest_for(rels, old_tag)
        if newest is None:
            return None
        chosen = cls._with_build(rels, newest, entry, os_name, arch)
        if chosen is None:
            return None
        current_idx = next((i for i, r in enumerate(rels) if same_tag(r["tag_name"], old_tag)), None)
        chosen_idx = rels.index(chosen)
        if current_idx is not None and chosen_idx > current_idx:
            return None
        if same_tag(chosen["tag_name"], old_tag):
            return None
        if current_idx is None and not cls._newer_than_gone(chosen, installed):
            return None
        if current_idx is None and cls._latest_for(rels, old_tag) is None:
            return None
        return chosen

    @classmethod
    def choose_install_release(
        cls, entry: dict, rels: list[dict], *, tag: Optional[str] = None, os_name: str = "linux", arch: str = "x64"
    ) -> tuple[dict, dict]:
        if not rels:
            raise ReleaseError("This project has no releases yet.")
        if tag:
            rel = next((r for r in rels if not r.get("draft") and same_tag(r["tag_name"], tag)), None)
            if rel is None:
                raise ReleaseError(f"Release {tag} is not available.")
            asset = cls.build_asset(rel, entry, os_name, arch)
            if asset is None:
                raise ReleaseError("This release has no Linux x64 build.")
            return rel, asset
        checked = cls.catalog_tag_for(entry, os_name)
        if checked:
            rel = next((r for r in rels if not r.get("draft") and same_tag(r["tag_name"], checked)), None)
            if rel is None:
                raise ReleaseError("The store-approved version is not available.")
            asset = cls.build_asset(rel, entry, os_name, arch)
            if asset is None:
                raise ReleaseError("This recomp has no build for Linux x64.")
            return rel, asset
        newest = cls._latest_for(rels, "")
        non_draft = [r for r in rels if not r.get("draft")]
        if newest is None:
            if not non_draft:
                raise ReleaseError("This project has no usable release yet.")
            newest = non_draft[0]
        chosen = cls._with_build(rels, newest, entry, os_name, arch)
        if chosen is None:
            raise ReleaseError("This recomp has no build for Linux x64.")
        asset = cls.build_asset(chosen, entry, os_name, arch)
        assert asset is not None
        return chosen, asset
