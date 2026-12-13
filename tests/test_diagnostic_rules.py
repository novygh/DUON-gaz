from datetime import date
import importlib.util
from pathlib import Path
import unittest

PATH = Path(__file__).resolve().parents[1] / "custom_components" / "duon_gaz" / "diagnostic_rules.py"
SPEC = importlib.util.spec_from_file_location("duon_diagnostic_rules", PATH)
M = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(M)

PERIODS = [{"period_start": "2030-09-01", "period_end": "2030-09-30"},
           {"period_start": "2030-10-01", "period_end": "2030-10-31"},
           {"period_start": "2030-11-01", "period_end": "2030-11-30"}]


class Diagnostics(unittest.TestCase):
    def report(self, data, **kwargs):
        return M.build_diagnostics(data, today=date(2031, 1, 15), outlook_configured=True, **kwargs)

    def test_deadline_and_nonmonthly(self):
        self.assertEqual(M.monthly_invoice_deadline(PERIODS), date(2031, 1, 14))
        self.assertIsNone(M.monthly_invoice_deadline(PERIODS[:2]))
        self.assertIsNone(M.monthly_invoice_deadline([*PERIODS, {"period_start": "2030-12-01", "period_end": "2031-01-03"}]))
        r = self.report({"billing_periods": PERIODS, "last_outlook_sync": {"status": "ok"}})
        self.assertEqual(r["problemy"][0]["kod"], "missing_invoice")
        self.assertTrue(r["koszty_moga_byc_nieaktualne"])
        r = M.build_diagnostics({"billing_periods": PERIODS, "last_outlook_sync": {"status": "ok"}},
                                today=date(2031, 1, 14), outlook_configured=True)
        self.assertEqual(r["status"], "OK")

    def test_invoice_block_and_no_secret_leak(self):
        r = self.report({"last_outlook_sync": {"status": "blocked", "errors": [
            {"stage": "invoice_preflight", "error": "SECRET", "attachment": "PRIVATE"}]}})
        self.assertEqual(r["status"], "Błąd")
        self.assertEqual(r["problemy"][0]["kod"], "invoice_preflight")
        self.assertNotIn("SECRET", str(r))
        self.assertNotIn("PRIVATE", M.notification_message(r))

    def test_recovery_independent_of_old_publication_error(self):
        d = {"last_outlook_sync": {"status": "partial", "errors": [{"stage": "canonical_refresh"}]},
             "canonical_publication": {"verified": True}}
        self.assertEqual(self.report(d, publication_pending=True)["status"], "Błąd")
        self.assertEqual(self.report(d)["status"], "OK")

    def test_tariff_and_auth(self):
        r = self.report({"last_outlook_sync": {"status": "error", "errors": [{"stage": "auth"}]},
                         "tariff_sync": {"status": "partial"}})
        self.assertEqual({i["kod"] for i in r["problemy"]}, {"auth", "tariff"})
        self.assertTrue(r["koszty_moga_byc_nieaktualne"])

    def test_outlook_not_configured(self):
        r = M.build_diagnostics({}, today=date(2030, 1, 1), outlook_configured=False)
        self.assertFalse(r["problemy"])
        self.assertEqual(r["status"], "Outlook niepołączony")

    
    def test_outlook_retry_suppresses_only_transient_graph_issue(self):
        data = {"last_outlook_sync": {"status": "error", "errors": [
            {"stage": "graph", "error": "SECRET", "code": "token_transport_ClientConnectorError"}]},
            "outlook_retry": {"status": "pending", "failures": 1}}
        r = self.report(data)
        self.assertEqual(r["status"], "Ponawianie")
        self.assertEqual(r["problemy"], [])
        self.assertTrue(r["koszty_moga_byc_nieaktualne"])
        self.assertNotIn("SECRET", str(r))
        self.assertEqual(r["outlook_bledy_techniczne"][0]["code"], "token_transport_ClientConnectorError")
        self.assertEqual(self.report(data, publication_pending=True)["problemy"][0]["kod"], "canonical_refresh")
        data["outlook_retry"]["status"] = "exhausted"
        self.assertEqual(self.report(data)["problemy"][0]["kod"], "graph")
        data["last_outlook_sync"] = {"status": "error", "errors": [{"stage": "auth"}]}
        data["outlook_retry"]["status"] = "pending"
        self.assertEqual(self.report(data)["problemy"][0]["kod"], "auth")
        data["last_outlook_sync"] = {"status": "ok"}
        data.pop("outlook_retry")
        self.assertEqual(self.report(data)["status"], "OK")
