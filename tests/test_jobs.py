import unittest
from unittest import mock

from recompdeck.jobs import Job, JobContext


class _StubManager:
    def _update(self, job, **patch):
        for key, value in patch.items():
            setattr(job, key, value)

    def _append_log(self, job, line):
        job.log.append(line)


class JobTransferTests(unittest.TestCase):
    def test_download_progress_reports_speed_and_clears_on_phase_change(self):
        job = Job(id="j1", kind="install", target_id="game", name="Game")
        ctx = JobContext(job, _StubManager())
        ctx.phase("download", "Downloading...")
        jobs_mod = __import__("recompdeck.jobs", fromlist=["time"])
        with mock.patch.object(jobs_mod.time, "monotonic", side_effect=[10.0, 10.5]):
            ctx.download_progress(100, 1000, fraction=0.1)
            ctx.download_progress(600, 1000, fraction=0.6)
        self.assertEqual(job.progress, 0.6)
        self.assertEqual(
            job.transfer,
            {"done": 600, "total": 1000, "bytes_per_second": 1000},
        )
        self.assertEqual(job.to_dict()["transfer"]["done"], 600)
        ctx.phase("unpack", "Extracting...")
        self.assertIsNone(job.transfer)
        self.assertEqual(job.progress, 0.6)
        self.assertIsNone(job.to_dict()["transfer"])

    def test_download_progress_without_total_and_first_sample(self):
        job = Job(id="j2", kind="install", target_id="game", name="Game")
        ctx = JobContext(job, _StubManager())
        ctx.phase("download", "Downloading...")
        jobs_mod = __import__("recompdeck.jobs", fromlist=["time"])
        with mock.patch.object(jobs_mod.time, "monotonic", return_value=5.0):
            ctx.download_progress(256, 0)
        self.assertEqual(job.progress, 0.0)
        self.assertEqual(
            job.transfer,
            {"done": 256, "total": 0, "bytes_per_second": 0},
        )


if __name__ == "__main__":
    unittest.main()
