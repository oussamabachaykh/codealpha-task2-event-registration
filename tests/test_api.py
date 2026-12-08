import os
import tempfile
import unittest
from pathlib import Path

_tmp = tempfile.TemporaryDirectory()
os.environ["DATA_DIR"] = _tmp.name

import app as appmod  # noqa: E402


class EventRegistrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = appmod.Store(Path(self.tmp.name) / "db.json")
        self._orig = appmod.store
        appmod.store = self.store

    def tearDown(self):
        appmod.store = self._orig
        self.tmp.cleanup()

    def test_seed_events_exist(self):
        events = self.store.list_events()
        self.assertGreaterEqual(len(events), 3)
        self.assertTrue(all("id" in e and "title" in e for e in events))

    def test_get_event_detail(self):
        ev = self.store.get_event("evt_1001")
        self.assertIsNotNone(ev)
        self.assertEqual(ev["id"], "evt_1001")
        self.assertIn("remaining_seats", ev)

    def test_get_event_not_found(self):
        self.assertIsNone(self.store.get_event("evt_nope"))

    def test_register_success_and_link(self):
        rec, err = self.store.create_registration("evt_1001", "Alice", "alice@example.com")
        self.assertIsNone(err)
        self.assertEqual(rec["event_id"], "evt_1001")
        self.assertEqual(rec["email"], "alice@example.com")
        self.assertEqual(rec["status"], "registered")
        # visible in user's registrations
        mine = self.store.list_registrations("alice@example.com")
        self.assertEqual(len(mine), 1)
        self.assertEqual(mine[0]["id"], rec["id"])

    def test_duplicate_registration_blocked(self):
        rec1, err1 = self.store.create_registration("evt_1002", "Bob", "bob@example.com")
        self.assertIsNone(err1)
        rec2, err2 = self.store.create_registration("evt_1002", "Bob", "bob@example.com")
        self.assertEqual(err2, "already_registered")
        self.assertEqual(rec2["id"], rec1["id"])

    def test_register_unknown_event(self):
        rec, err = self.store.create_registration("evt_missing", "X", "x@example.com")
        self.assertIsNone(rec)
        self.assertEqual(err, "event_not_found")

    def test_cancel_registration(self):
        rec, err = self.store.create_registration("evt_1003", "Carol", "carol@example.com")
        self.assertIsNone(err)
        cancelled, code = self.store.cancel_registration(rec["id"], "carol@example.com")
        self.assertIsNone(code)
        self.assertEqual(cancelled["status"], "cancelled")
        # can re-register after cancel
        rec2, err2 = self.store.create_registration("evt_1003", "Carol", "carol@example.com")
        self.assertIsNone(err2)
        self.assertEqual(rec2["status"], "registered")

    def test_cancel_forbidden_wrong_email(self):
        rec, _ = self.store.create_registration("evt_1001", "Dave", "dave@example.com")
        cancelled, code = self.store.cancel_registration(rec["id"], "other@example.com")
        self.assertIsNone(cancelled)
        self.assertEqual(code, "forbidden")

    def test_capacity_limit(self):
        # create a tiny-capacity event
        with self.store._lock:
            self.store._data["events"]["evt_small"] = {
                "id": "evt_small", "title": "Small", "description": "", "date": "2026-12-30T10:00:00+00:00",
                "location": "Online", "capacity": 1, "created_at": "2026-01-01T00:00:00+00:00"
            }
            self.store._persist()
        r1, e1 = self.store.create_registration("evt_small", "A", "a@example.com")
        self.assertIsNone(e1)
        r2, e2 = self.store.create_registration("evt_small", "B", "b@example.com")
        self.assertIsNone(r2)
        self.assertEqual(e2, "event_full")

    def test_validation(self):
        name, email, err = appmod.validate_registration_payload({"name": "", "email": "a@b.com"})
        self.assertIsNotNone(err)
        name, email, err = appmod.validate_registration_payload({"name": "Ok", "email": "bad"})
        self.assertIsNotNone(err)
        name, email, err = appmod.validate_registration_payload({"name": "Ok", "email": "ok@example.com"})
        self.assertIsNone(err)


if __name__ == "__main__":
    unittest.main()
