"""Small persisted store for RecompDeck Steam toast notifications."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Optional

from .util import atomic_write_json, read_json

FORMAT = 1

JOB_DONE_TITLES = {
    "install": "Installation complete",
    "update": "Update complete",
    "rebuild": "Rebuild complete",
    "emulation": "Added to Steam",
    "delete": "Delete complete",
    "cleanup": "Cleanup complete",
    "launcher": "RecompLauncher installed",
    "firmware": "Firmware downloaded",
    "save-upload": "Save uploaded",
    "save-download": "Save downloaded",
}
JOB_FAIL_TITLES = {
    "install": "Installation failed",
    "update": "Update failed",
    "rebuild": "Rebuild failed",
    "emulation": "RetroDECK game failed",
    "delete": "Delete failed",
    "cleanup": "Cleanup failed",
    "launcher": "RecompLauncher install failed",
    "firmware": "Firmware download failed",
    "save-upload": "Save upload failed",
    "save-download": "Save download failed",
}
MAX_NOTIFIED_JOBS = 100


def _clip(value: object, limit: int = 180) -> str:
    text = " ".join(str(value or "").split())
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


class NotificationStore:
    def __init__(self, settings_dir: Path):
        self.path = Path(settings_dir) / "notifications.json"
        self.data: dict[str, Any] = {
            "format": FORMAT,
            "notified_updates": {},
            "save_errors": {},
            "notified_jobs": [],
            "update_checked_at": 0,
        }
        self.load()

    def load(self) -> None:
        try:
            raw = read_json(self.path)
        except (OSError, ValueError):
            return
        if not isinstance(raw, dict) or raw.get("format") != FORMAT:
            return
        updates = raw.get("notified_updates")
        if isinstance(updates, dict):
            self.data["notified_updates"] = {
                str(key): str(value)
                for key, value in updates.items()
                if isinstance(key, str) and isinstance(value, str)
            }
        errors = raw.get("save_errors")
        if isinstance(errors, dict):
            self.data["save_errors"] = {
                str(key): str(value)
                for key, value in errors.items()
                if isinstance(key, str) and isinstance(value, str)
            }
        jobs = raw.get("notified_jobs")
        if isinstance(jobs, list):
            self.data["notified_jobs"] = [str(item) for item in jobs if isinstance(item, str)][-MAX_NOTIFIED_JOBS:]
        try:
            self.data["update_checked_at"] = max(0, int(raw.get("update_checked_at") or 0))
        except (TypeError, ValueError):
            self.data["update_checked_at"] = 0

    def save(self) -> None:
        try:
            atomic_write_json(self.path, self.data, mode=0o600)
        except Exception:
            pass

    def update_check_due(self, now: float, interval: float) -> bool:
        try:
            checked = float(self.data.get("update_checked_at") or 0)
        except (TypeError, ValueError):
            checked = 0.0
        return now - checked >= max(1.0, float(interval))

    def mark_update_checked(self, now: float) -> None:
        self.data["update_checked_at"] = max(0, int(now))
        self.save()

    def update_notifications(self, updates: list[dict[str, str]]) -> list[dict[str, Any]]:
        current: dict[str, str] = {}
        clean: list[dict[str, str]] = []
        for item in updates or []:
            if not isinstance(item, dict):
                continue
            rid = str(item.get("id") or "").strip()
            tag = str(item.get("tag") or "").strip()
            if not rid or not tag:
                continue
            current[rid] = tag
            clean.append(
                {
                    "id": rid,
                    "name": str(item.get("name") or rid).strip() or rid,
                    "tag": tag,
                }
            )
        old = self.data.get("notified_updates")
        old = old if isinstance(old, dict) else {}
        new = [item for item in clean if old.get(item["id"]) != item["tag"]]
        changed = old != current
        self.data["notified_updates"] = current
        if changed:
            self.save()
        if not new:
            return []
        names = [f"{item['name']} ({item['tag']})" for item in new]
        shown = names[:3]
        if len(names) > 3:
            shown.append(f"+{len(names) - 3} more")
        title = (
            f"Update available for {new[0]['name']}"
            if len(new) == 1
            else f"{len(new)} recomp updates available"
        )
        return [
            {
                "category": "update",
                "title": title,
                "body": ", ".join(shown),
                "critical": False,
            }
        ]

    def job_notifications(self, jobs: list[dict[str, Any]]) -> list[dict[str, Any]]:
        seen_list = self.data.get("notified_jobs")
        seen_list = [str(item) for item in seen_list if isinstance(item, str)] if isinstance(seen_list, list) else []
        seen = set(seen_list)
        out: list[dict[str, Any]] = []
        changed = False
        ordered = sorted(
            (job for job in jobs or [] if isinstance(job, dict)),
            key=lambda job: (int(job.get("created_at") or 0), str(job.get("id") or "")),
        )
        for job in ordered:
            jid = str(job.get("id") or "")
            if not jid or jid in seen:
                continue
            state = str(job.get("state") or "")
            if state not in ("done", "error", "cancelled"):
                continue
            seen.add(jid)
            seen_list.append(jid)
            changed = True
            if state == "cancelled":
                continue
            kind = str(job.get("kind") or "")
            if kind not in JOB_DONE_TITLES:
                continue
            name = str(job.get("name") or job.get("target_id") or "").strip()
            if state == "error":
                title = JOB_FAIL_TITLES.get(kind, "Job failed")
                detail = _clip(job.get("error") or job.get("message") or "Unknown error")
                body = f"{name}: {detail}" if name else detail
                critical = True
            else:
                title = JOB_DONE_TITLES.get(kind, "Job complete")
                detail = _clip(job.get("message") or "Finished.")
                body = f"{name}: {detail}" if name else detail
                critical = False
            out.append(
                {
                    "category": "job",
                    "title": title,
                    "body": body,
                    "critical": critical,
                }
            )
        if changed:
            self.data["notified_jobs"] = seen_list[-MAX_NOTIFIED_JOBS:]
            self.save()
        return out

    def save_error_notifications(
        self, errors: dict[str, str], names: dict[str, str]
    ) -> list[dict[str, Any]]:
        current = {
            str(rid): _clip(message)
            for rid, message in (errors or {}).items()
            if isinstance(rid, str) and isinstance(message, str) and message.strip()
        }
        old = self.data.get("save_errors")
        old = old if isinstance(old, dict) else {}
        changed_ids = [
            rid
            for rid, message in current.items()
            if old.get(rid) != message
        ]
        changed = old != current
        self.data["save_errors"] = current
        if changed:
            self.save()
        if not changed_ids:
            return []
        entries = [
            (str(names.get(rid) or rid), current[rid])
            for rid in changed_ids
        ]
        entries.sort(key=lambda item: item[0].casefold())
        if len(entries) == 1:
            name, message = entries[0]
            title = f"Save Sync failed for {name}"
            body = message
        else:
            title = f"Save Sync failed for {len(entries)} recomps"
            body = "; ".join(f"{name}: {message}" for name, message in entries[:2])
            if len(entries) > 2:
                body += f"; +{len(entries) - 2} more"
        return [
            {
                "category": "save",
                "title": title,
                "body": body,
                "critical": False,
            }
        ]
