from datetime import datetime, timezone
import importlib.util
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import patch
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "duon_gaz"
PACKAGE = "duon_diagnostic_notification_test"


def load(name, stubs):
    spec = importlib.util.spec_from_file_location(f"{PACKAGE}.{name}", ROOT / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    stubs[spec.name] = module
    with patch.dict(sys.modules, stubs):
        spec.loader.exec_module(module)
    return module


class NotificationLifecycle(unittest.TestCase):
    def test_create_deduplicate_update_dismiss(self):
        calls = []
        hass_module = ModuleType("homeassistant")
        components = ModuleType("homeassistant.components")
        components.persistent_notification = SimpleNamespace(
            async_create=lambda hass, message, **kwargs: calls.append(("create", kwargs["notification_id"], message)),
            async_dismiss=lambda hass, notification_id: calls.append(("dismiss", notification_id)),
        )
        util = ModuleType("homeassistant.util")
        util.dt = SimpleNamespace(now=lambda: datetime(2030, 12, 1, tzinfo=timezone.utc))
        package = ModuleType(PACKAGE)
        package.__path__ = []
        canonical = ModuleType(f"{PACKAGE}.canonical_statistics")
        canonical.canonical_refresh_required = lambda runtime: bool(runtime.data.get("canonical_refresh_pending"))
        stubs = {"homeassistant": hass_module, "homeassistant.components": components,
                 "homeassistant.util": util, PACKAGE: package, canonical.__name__: canonical}
        load("diagnostic_rules", stubs)
        diag = load("diagnostics", stubs)
        runtime = SimpleNamespace(
            data={"last_outlook_sync": {"status": "blocked", "errors": [{"stage": "invoice_preflight", "error": "SECRET"}]}},
            config={}, entry_id="test", hass=object(), current_tariff=None, async_notify=lambda: None,
        )
        controller = diag.DuonDiagnostics(runtime, outlook_configured=True)
        controller.update()
        controller.update()
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][:2], ("create", "duon_gaz_diagnostics_test"))
        self.assertNotIn("SECRET", calls[0][2])
        runtime.data["last_outlook_sync"] = {"status": "ok"}
        runtime.data["tariff_sync"] = {"status": "partial"}
        controller.update()
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1][1], calls[0][1])
        runtime.data["tariff_sync"] = {"status": "ok"}
        controller.update()
        controller.update()
        self.assertEqual(calls[-1], ("dismiss", "duon_gaz_diagnostics_test"))
        self.assertEqual(len(calls), 3)
        self.assertEqual(runtime.diagnostic_report["status"], "OK")

    
    def test_retry_does_not_notify_until_exhausted(self):
        calls = []
        hass_module = ModuleType("homeassistant")
        components = ModuleType("homeassistant.components")
        components.persistent_notification = SimpleNamespace(
            async_create=lambda hass, message, **kwargs: calls.append("create"),
            async_dismiss=lambda hass, notification_id: calls.append("dismiss"),
        )
        util = ModuleType("homeassistant.util")
        util.dt = SimpleNamespace(now=lambda: datetime(2030, 12, 1, tzinfo=timezone.utc))
        package = ModuleType(PACKAGE)
        package.__path__ = []
        canonical = ModuleType(f"{PACKAGE}.canonical_statistics")
        canonical.canonical_refresh_required = lambda runtime: False
        stubs = {"homeassistant": hass_module, "homeassistant.components": components,
                 "homeassistant.util": util, PACKAGE: package, canonical.__name__: canonical}
        load("diagnostic_rules", stubs)
        diag = load("diagnostics", stubs)
        runtime = SimpleNamespace(
            data={"last_outlook_sync": {"status": "error", "errors": [{"stage": "graph"}]},
                  "outlook_retry": {"status": "pending", "failures": 1}},
            config={}, entry_id="test", hass=object(), current_tariff=None, async_notify=lambda: None,
        )
        controller = diag.DuonDiagnostics(runtime, outlook_configured=True)
        for n in range(1, 6):
            runtime.data["outlook_retry"]["failures"] = n
            controller.update()
        self.assertNotIn("create", calls)
        runtime.data["outlook_retry"]["status"] = "exhausted"
        controller.update()
        controller.update()
        self.assertEqual(calls.count("create"), 1)
        runtime.data["last_outlook_sync"] = {"status": "ok"}
        runtime.data.pop("outlook_retry")
        controller.update()
        self.assertEqual(calls[-1], "dismiss")
