from datetime import datetime, timedelta, timezone
import importlib.util
from pathlib import Path
import unittest

PATH = Path(__file__).resolve().parents[1] / "custom_components" / "duon_gaz" / "outlook_retry.py"
SPEC = importlib.util.spec_from_file_location("duon_outlook_retry", PATH)
M = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(M)


class OutlookRetry(unittest.TestCase):
    def test_five_retries_before_alert_and_recovery_cadence(self):
        now = datetime(2030, 1, 1, tzinfo=timezone.utc)
        start = now
        state = None
        for failures, delay in enumerate((60, 300, 900, 3600, 10800), 1):
            state = M.next_retry(state, now)
            self.assertEqual(state["status"], "pending")
            self.assertEqual(state["failures"], failures)
            self.assertEqual(M.retry_due(state), now + timedelta(seconds=delay))
            self.assertEqual(state["first_failure_at"], start.isoformat())
            now = M.retry_due(state)
        self.assertEqual(now - start, timedelta(hours=4, minutes=21))
        state = M.next_retry(state, now)
        self.assertEqual(state["status"], "exhausted")
        self.assertEqual(state["failures"], 6)
        self.assertEqual(M.retry_due(state), now + timedelta(hours=3))
        state = M.next_retry(state, M.retry_due(state))
        self.assertEqual(state["failures"], 6)

    def test_manual_early_failure_does_not_exhaust_and_retry_after(self):
        now = datetime(2030, 1, 1, tzinfo=timezone.utc)
        state = M.next_retry(None, now)
        early = now + timedelta(seconds=5)
        self.assertEqual(M.next_retry(state, early), state)
        delayed = M.next_retry(state, early, 120)
        self.assertEqual(delayed["failures"], 1)
        self.assertEqual(M.retry_due(delayed), early + timedelta(seconds=120))

    def test_missing_or_invalid_schedule(self):
        self.assertIsNone(M.retry_due(None))
        self.assertIsNone(M.retry_due({"status": "pending", "next_at": "bad"}))
        self.assertIsNone(M.retry_due({"status": "pending", "next_at": "2030-01-01"}))
