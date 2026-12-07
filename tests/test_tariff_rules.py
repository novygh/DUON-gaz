from datetime import date
import importlib.util
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "duon_gaz"

def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

T = load("tariff_rules")
D = load("decimal_settings")

NOTICE = """
DUON Dystrybucja sp. z o.o.
Dotyczy: Informacja o wprowadzeniu nowej Taryfy dla paliw gazowych nr 99
Taryfa zostaje wprowadzona z dniem 18.11.2030 r.
Ceny paliwa [gr/kWh]
E-0 27,000 28,000
EP-2 26,000 27,000 4,50
ES-2 26,000 27,000 8,00
Wysokość stawek dystrybucyjnych:
stałe [zł/m-c] zmienne [gr/kWh]
E-0 9,000
E-2 7,48 7,712
E-5 0,795 5,958
"""

def context():
    return {
        "period_start": "2030-11-01", "period_end": "2030-11-30",
        "issue_date": "2030-12-03", "sale_group": "ES-2",
        "distribution_group": "E-2", "excise": "exempt", "vat": 0.23,
        "rates": {"gas_rate_net": [0.20, 0.26], "dist_var_rate_net": [0.0854, 0.07712],
                  "subscription_net": [8.0], "dist_fixed_net": [8.39, 7.48]},
    }

class Tariffs(unittest.TestCase):
    def test_notice_select_and_date(self):
        n = T.parse_tariff_notice(NOTICE)
        self.assertEqual(n["effective_from"], "2030-11-18")
        data = {"billing_periods": [{"invoice_number": "A"}]}
        changed, errors = T.update_tariffs(data, [context()], [n])
        self.assertTrue(changed)
        self.assertEqual(errors, [])
        self.assertIsNone(T.effective_tariff(data["tariff_schedule"], date(2030,11,17)))
        event = T.effective_tariff(data["tariff_schedule"], date(2030,11,18))
        self.assertEqual(event["rates"], {"gas_rate_net": 0.26, "dist_var_rate_net": 0.07712,
                         "subscription_net": 8.0, "dist_fixed_net": 7.48, "vat": 0.23})
        self.assertEqual(data["billing_periods"], [{"invoice_number": "A"}])
        self.assertEqual(T.update_tariffs(data, [context()], [n]), (False, []))

    def test_unrelated_pdf_and_malformed_notice(self):
        self.assertIsNone(T.parse_tariff_notice("Zwykła informacja."))
        with self.assertRaises(ValueError):
            T.parse_tariff_notice(NOTICE.replace("18.11.2030", "wkrótce"))
        with self.assertRaises(ValueError):
            T.parse_tariff_notice(NOTICE.replace("Wysokość stawek dystrybucyjnych:", ""))

    def test_no_guessing_mixed_rates(self):
        d = {}
        changed, errors = T.update_tariffs(d, [context()], [])
        self.assertFalse(changed)
        self.assertTrue(errors)
        self.assertEqual(d["tariff_schedule"], [])

    def test_old_rate_matching_one_of_multiple_rows_does_not_confirm_change(self):
        c = context()
        rates = {"gas_rate_net": 0.20, "dist_var_rate_net": 0.0854,
                 "subscription_net": 8.0, "dist_fixed_net": 8.39, "vat": 0.23}
        event = {"effective_from": "2030-10-01", "source": "notice", "rates": rates}
        d = {"tariff_schedule": [event]}
        changed, errors = T.update_tariffs(d, [c], [])
        self.assertFalse(changed)
        self.assertTrue(errors)
        self.assertEqual(d["tariff_schedule"], [event])

    def test_mismatch_refused(self):
        d = {}
        n = T.parse_tariff_notice(NOTICE.replace("26,000", "29,000"))
        changed, errors = T.update_tariffs(d, [context()], [n])
        self.assertFalse(changed)
        self.assertTrue(errors)

    def test_single_rate_invoice_confirms_open_tail_not_legal_date(self):
        c = context()
        c["rates"] = {key: [values[-1]] for key, values in c["rates"].items()}
        d = {}
        self.assertEqual(T.update_tariffs(d, [c], []), (True, []))
        event = d["tariff_schedule"][0]
        self.assertEqual(event["effective_from"], "2030-12-01")
        self.assertEqual(event["source"], "invoice_confirmed_after_period")

    def test_conflicting_notices_remain_blocked_on_subsequent_sync(self):
        c = context()
        n = T.parse_tariff_notice(NOTICE)
        different = T.parse_tariff_notice(NOTICE.replace("26,000", "25,000"))
        d = {}
        changed, errors = T.update_tariffs(d, [c], [n, different])
        self.assertFalse(changed)
        self.assertTrue(errors)
        changed, errors = T.update_tariffs(d, [], [])
        self.assertFalse(changed)
        self.assertTrue(errors)

    def test_future_notice_waits_for_date(self):
        n = T.parse_tariff_notice(NOTICE.replace("18.11.2030", "01.01.2031"))
        c = context()
        c["rates"] = {key: [values[0]] for key, values in c["rates"].items()}
        d = {}
        T.update_tariffs(d, [c], [n])
        self.assertEqual(T.effective_tariff(d["tariff_schedule"], date(2030,12,31))["rates"]["gas_rate_net"], 0.20)
        self.assertEqual(T.effective_tariff(d["tariff_schedule"], date(2031,1,1))["rates"]["gas_rate_net"], 0.26)

class DecimalSettings(unittest.TestCase):
    def test_precision_and_comma(self):
        values = {"conversion_factor": "11,315", "gas_rate_net": "0,26110",
                  "dist_var_rate_net": "0.07712", "subscription_net": "8",
                  "dist_fixed_net": "7,48", "vat": "0,23", "auto_tariff": False}
        normalized, errors = D.normalize_decimal_settings(values)
        self.assertEqual(errors, {})
        self.assertEqual(normalized["gas_rate_net"], 0.2611)
        self.assertEqual(normalized["subscription_net"], 8.0)
        self.assertEqual(normalized["dist_fixed_net"], 7.48)
        self.assertEqual(normalized["dist_var_rate_net"], 0.07712)
        self.assertFalse(normalized["auto_tariff"])
        self.assertEqual(D.suggested_settings(normalized)["gas_rate_net"], "0.2611")

    def test_invalid_is_not_silently_saved(self):
        _, errors = D.normalize_decimal_settings({"gas_rate_net": "0,2.1", "vat": "NaN"})
        self.assertIn("gas_rate_net", errors)
        self.assertIn("vat", errors)
