import tempfile
import unittest
from pathlib import Path

from recompdeck.notifications import NotificationStore


class NotificationStoreTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.store = NotificationStore(Path(self.td.name))

    def test_update_notifications_are_batched_and_deduplicated(self):
        updates = [
            {"id": "a", "name": "Alpha", "tag": "v1.0.0"},
            {"id": "b", "name": "Beta", "tag": "v2.0.0"},
        ]
        first = self.store.update_notifications(updates)
        self.assertEqual(len(first), 1)
        self.assertEqual(first[0]["category"], "update")
        self.assertIn("2 recomp updates available", first[0]["title"])
        self.assertIn("Alpha (v1.0.0)", first[0]["body"])
        self.assertEqual(self.store.update_notifications(updates), [])
        changed = self.store.update_notifications(
            [
                {"id": "a", "name": "Alpha", "tag": "v1.0.0"},
                {"id": "b", "name": "Beta", "tag": "v2.0.1"},
            ]
        )
        self.assertEqual(len(changed), 1)
        self.assertIn("Beta (v2.0.1)", changed[0]["body"])
        self.assertNotIn("Alpha", changed[0]["body"])
        self.store.update_notifications([{"id": "a", "name": "Alpha", "tag": "v1.0.0"}])
        again = self.store.update_notifications(
            [{"id": "b", "name": "Beta", "tag": "v2.0.1"}]
        )
        self.assertEqual(len(again), 1)

    def test_job_notifications_once_for_done_and_error(self):
        jobs = [
            {"id": "j1", "kind": "update", "state": "done", "name": "Alpha", "message": "Update complete.", "created_at": 1},
            {"id": "j2", "kind": "install", "state": "error", "name": "Beta", "error": "Download failed", "created_at": 2},
            {"id": "j3", "kind": "rebuild", "state": "cancelled", "name": "Gamma", "message": "Cancelled.", "created_at": 3},
        ]
        first = self.store.job_notifications(jobs)
        self.assertEqual([item["title"] for item in first], ["Update complete", "Installation failed"])
        self.assertFalse(first[0]["critical"])
        self.assertTrue(first[1]["critical"])
        self.assertIn("Download failed", first[1]["body"])
        self.assertEqual(self.store.job_notifications(jobs), [])

    def test_save_error_notifications_dedupe_and_clear(self):
        errors = {"a": "Upload failed: timeout"}
        names = {"a": "Alpha"}
        first = self.store.save_error_notifications(errors, names)
        self.assertEqual(len(first), 1)
        self.assertEqual(first[0]["category"], "save")
        self.assertIn("Alpha", first[0]["title"])
        self.assertEqual(self.store.save_error_notifications(errors, names), [])
        self.assertEqual(self.store.save_error_notifications({}, names), [])
        again = self.store.save_error_notifications({"a": "Upload failed: timeout"}, names)
        self.assertEqual(len(again), 1)
        changed = self.store.save_error_notifications({"a": "Upload failed: auth"}, names)
        self.assertEqual(len(changed), 1)
        self.assertIn("auth", changed[0]["body"])

    def test_state_persists_between_instances(self):
        self.store.update_notifications([{"id": "a", "name": "Alpha", "tag": "v1"}])
        reloaded = NotificationStore(Path(self.td.name))
        self.assertEqual(
            reloaded.update_notifications([{"id": "a", "name": "Alpha", "tag": "v1"}]),
            [],
        )


if __name__ == "__main__":
    unittest.main()
