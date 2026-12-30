"""Background job manager: one mutation at a time, progress, cancellation and log tail."""

from __future__ import annotations

import queue
import threading
import time
import traceback
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from .errors import Cancelled, RecompDeckError
from .util import now


@dataclass
class Job:
    id: str
    kind: str
    target_id: str
    name: str
    state: str = "queued"
    phase: str = ""
    progress: float = 0.0
    message: str = ""
    error: Optional[str] = None
    created_at: int = field(default_factory=now)
    updated_at: int = field(default_factory=now)
    cancel_requested: bool = False
    log: list[str] = field(default_factory=list)
    result: dict = field(default_factory=dict)
    transfer: Optional[dict] = None
    cancel_event: threading.Event = field(default_factory=threading.Event)

    def to_dict(self, *, include_log: bool = False) -> dict:
        out = {
            "id": self.id,
            "kind": self.kind,
            "target_id": self.target_id,
            "name": self.name,
            "state": self.state,
            "phase": self.phase,
            "progress": round(max(0.0, min(1.0, float(self.progress))), 4),
            "message": self.message,
            "error": self.error,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "cancel_requested": self.cancel_requested,
            "log_tail": self.log[-10:],
            "result": self.result,
            "transfer": self.transfer,
        }
        if include_log:
            out["log"] = self.log
        return out


class JobContext:
    def __init__(self, job: Job, manager: "JobManager"):
        self.job = job
        self.manager = manager
        self.cancel_event = job.cancel_event
        self._transfer_samples: list[tuple[float, int]] = []

    def check_cancel(self) -> None:
        if self.cancel_event.is_set():
            raise Cancelled("Job cancelled.")

    def phase(self, phase: str, message: str = "") -> None:
        self._transfer_samples.clear()
        self.manager._update(
            self.job,
            phase=phase,
            message=message or self.job.message,
            progress=self.job.progress,
            transfer=None,
        )

    def progress(self, fraction: float, message: Optional[str] = None) -> None:
        patch: dict[str, Any] = {"progress": max(0.0, min(1.0, float(fraction)))}
        if message is not None:
            patch["message"] = message
        self.manager._update(self.job, **patch)

    def download_progress(
        self,
        done: int,
        total: int,
        *,
        fraction: Optional[float] = None,
        message: Optional[str] = None,
    ) -> None:
        """Report a download's byte counters and a steady recent transfer speed."""
        done_value = max(0, int(done))
        total_value = max(0, int(total))
        if fraction is None:
            fraction = (done_value / total_value) if total_value else 0.0
        now = time.monotonic()
        samples = self._transfer_samples
        samples.append((now, done_value))
        # Keep a short sliding window so the speed stays calm but still reacts
        # when the connection gets faster or slower.
        while len(samples) > 1 and now - samples[0][0] > 2.0:
            samples.pop(0)
        speed = 0.0
        if len(samples) >= 2:
            elapsed = samples[-1][0] - samples[0][0]
            moved = samples[-1][1] - samples[0][1]
            if elapsed >= 0.2 and moved > 0:
                speed = moved / elapsed
        patch: dict[str, Any] = {
            "progress": max(0.0, min(1.0, float(fraction))),
            "transfer": {
                "done": done_value,
                "total": total_value,
                "bytes_per_second": round(speed),
            },
        }
        if message is not None:
            patch["message"] = message
        self.manager._update(self.job, **patch)

    def log(self, line: str) -> None:
        if not line:
            return
        if len(line) > 500:
            line = line[:497] + "..."
        self.manager._append_log(self.job, line)

    def result(self, data: dict) -> None:
        self.manager._update(self.job, result=data)


class JobManager:
    def __init__(self):
        self._lock = threading.Lock()
        self._jobs: dict[str, Job] = {}
        self._order: list[str] = []
        self._queue: "queue.Queue[Optional[str]]" = queue.Queue()
        self._worker = threading.Thread(target=self._run, name="recompdeck-jobs", daemon=True)
        self._closed = False
        self._current: Optional[str] = None
        self._worker.start()

    def _update(self, job: Job, **patch: Any) -> None:
        with self._lock:
            for key, value in patch.items():
                setattr(job, key, value)
            job.updated_at = now()

    def _append_log(self, job: Job, line: str) -> None:
        with self._lock:
            job.log.append(line)
            if len(job.log) > 400:
                del job.log[: -200]
            job.updated_at = now()

    def start(
        self,
        kind: str,
        target_id: str,
        name: str,
        work: Callable[[JobContext], Optional[dict]],
    ) -> dict:
        job = Job(id=uuid.uuid4().hex[:12], kind=kind, target_id=target_id, name=name)
        with self._lock:
            if self._closed:
                raise RecompDeckError("Plugin is shutting down.")
            active = any(
                self._jobs[jid].state in ("queued", "running")
                and self._jobs[jid].target_id == target_id
                and self._jobs[jid].kind == kind
                for jid in self._order
                if jid in self._jobs
            )
            if active:
                raise RecompDeckError("A job is already running for this recomp.")
            self._jobs[job.id] = job
            self._order.append(job.id)
            while len(self._order) > 60:
                old = self._order[0]
                old_job = self._jobs.get(old)
                if old_job and old_job.state in ("queued", "running"):
                    break
                self._order.pop(0)
                self._jobs.pop(old, None)
            snapshot = job.to_dict()
        self._queue.put((job.id, work))
        return snapshot

    def _run(self) -> None:
        while True:
            item = self._queue.get()
            if item is None:
                return
            job_id, work = item
            with self._lock:
                job = self._jobs.get(job_id)
                if job is None:
                    continue
                if job.cancel_requested:
                    job.state = "cancelled"
                    job.message = "Cancelled."
                    job.updated_at = now()
                    self._queue.task_done()
                    continue
                job.state = "running"
                job.phase = "start"
                job.updated_at = now()
                self._current = job_id
            ctx = JobContext(job, self)
            try:
                result = work(ctx)
                with self._lock:
                    if job.cancel_event.is_set():
                        job.state = "cancelled"
                        job.message = "Cancelled."
                    else:
                        job.state = "done"
                        job.progress = 1.0
                        job.phase = "done"
                        job.message = job.message or "Done."
                        if isinstance(result, dict):
                            job.result = result
                    job.updated_at = now()
            except Cancelled:
                with self._lock:
                    job.state = "cancelled"
                    job.message = "Cancelled."
                    job.updated_at = now()
            except RecompDeckError as exc:
                with self._lock:
                    job.state = "error"
                    job.error = str(exc)
                    job.message = str(exc)
                    job.updated_at = now()
            except Exception as exc:  # pragma: no cover - defensive
                with self._lock:
                    job.state = "error"
                    job.error = f"Unexpected error: {exc}"
                    job.message = job.error
                    job.updated_at = now()
                    job.log.append(traceback.format_exc(limit=4).strip().replace("\n", " | ")[:500])
            finally:
                with self._lock:
                    self._current = None
                try:
                    self._queue.task_done()
                except ValueError:
                    pass

    def get(self, job_id: str, *, include_log: bool = False) -> Optional[dict]:
        with self._lock:
            job = self._jobs.get(job_id)
            return job.to_dict(include_log=include_log) if job else None

    def list(self) -> list[dict]:
        with self._lock:
            jobs = [self._jobs[jid] for jid in reversed(self._order) if jid in self._jobs]
            return [j.to_dict() for j in jobs[:20]]

    def cancel(self, job_id: str) -> Optional[dict]:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return None
            if job.state in ("queued", "running"):
                job.cancel_requested = True
                job.cancel_event.set()
                job.message = "Cancelling..."
                job.updated_at = now()
            return job.to_dict()

    def clear_finished(self) -> int:
        """Remove finished jobs from the activity list; active jobs stay."""
        with self._lock:
            removed = [
                jid
                for jid in self._order
                if jid in self._jobs
                and self._jobs[jid].state not in ("queued", "running")
            ]
            for jid in removed:
                self._jobs.pop(jid, None)
            self._order = [jid for jid in self._order if jid in self._jobs]
            return len(removed)

    def close(self) -> None:
        with self._lock:
            self._closed = True
            for job in self._jobs.values():
                if job.state in ("queued", "running"):
                    job.cancel_requested = True
                    job.cancel_event.set()
        self._queue.put(None)
        self._worker.join(timeout=3)
