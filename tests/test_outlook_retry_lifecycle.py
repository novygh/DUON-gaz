"""Exercise the actual integration entry lifecycle with deterministic HA stubs."""
from __future__ import annotations

import importlib.util
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "duon_gaz"
PACKAGE = "duon_retry_lifecycle_test"


class AuthError(RuntimeError):
    def __init__(self, *, retryable=True):
        super().__init__("raw-private-body")
        self.retryable = retryable
        self.diagnostic_code = "token_transport_ClientConnectorError"
        self.http_status = None
        self.retry_after = 0


class Reauth(AuthError):
    pass


class GraphError(RuntimeError):
    pass


class GraphAuth(GraphError):
    pass


class Harness:
    def __init__(self, data=None, outcomes=()):
        self.now = datetime(2030, 1, 1, tzinfo=timezone.utc)
        self.data = data if data is not None else {}
        self.outcomes = list(outcomes)
        self.timers = []
        self.services = {}
        self.reports = []
        self.sync_reasons = []
        self.reauth = 0

    def module(self, name, **attrs):
        module = ModuleType(name)
        module.__dict__.update(attrs)
        return module

    def load(self, name, stubs, path=None):
        spec = importlib.util.spec_from_file_location(
            PACKAGE + "." + name, ROOT / (path or (name + ".py"))
        )
        module = importlib.util.module_from_spec(spec)
        # __init__.py is detected as a package; resolve its relative imports
        # against the isolated test package instead.
        module.__package__ = PACKAGE
        stubs[spec.name] = module
        with patch.dict(sys.modules, stubs):
            spec.loader.exec_module(module)
        return module

    def call_later(self, hass, delay, callback):
        timer = SimpleNamespace(delay=delay, callback=callback, cancelled=False, fired=False)
        self.timers.append(timer)

        def cancel():
            timer.cancelled = True

        return cancel

    def active_timer(self):
        active = [t for t in self.timers if not t.cancelled and not t.fired]
        if len(active) != 1:
            raise AssertionError(f"Expected one timer, got {len(active)}")
        return active[0]

    async def fire(self):
        timer = self.active_timer()
        timer.fired = True
        self.now += timedelta(seconds=timer.delay)
        await timer.callback(self.now)

    async def start(self):
        harness = self

        async def noop(*args, **kwargs):
            return True

        class Runtime:
            def __init__(self, hass, entry_id, config):
                self.hass = hass
                self.entry_id = entry_id
                self.config = config
                self.data = harness.data
                self.listeners = []

            async_load = noop
            async_save = noop
            async_notify = lambda self: None
            async_start = lambda self: None

            async def async_unload(self):
                for unsub in self.listeners:
                    unsub()
                self.listeners.clear()

        class Sync:
            def __init__(self, runtime, graph, config):
                self.runtime = runtime

            async def async_sync(self, *, reason):
                harness.sync_reasons.append(reason)
                outcome = harness.outcomes.pop(0)
                if isinstance(outcome, Exception):
                    raise outcome
                self.runtime.data["last_outlook_sync"] = {
                    "status": "ok", "reason": reason, "errors": [],
                    "finished_at": harness.now.isoformat(),
                }
                return self.runtime.data["last_outlook_sync"]

        class Diagnostics:
            def __init__(self, runtime, *, outlook_configured):
                self.runtime = runtime
                self.configured = outlook_configured

            def update(self):
                harness.reports.append(rules.build_diagnostics(
                    self.runtime.data, today=harness.now.date(),
                    outlook_configured=self.configured,
                ))

        def reauth(hass):
            self.reauth += 1

        data = {
            "meter_number": "m", "microsoft_client_id": "c",
            "microsoft_token": {"refresh_token": "private-token"},
            "outlook_folder": "f", "outlook_sender": "s", "outlook_subject": "sub",
        }
        self.entry = SimpleNamespace(entry_id="entry", data=data, async_start_reauth=reauth)
        self.hass = SimpleNamespace(
            services=SimpleNamespace(
                async_register=lambda d, n, handler, **kw: self.services.update({n: handler}),
                async_remove=lambda d, n: self.services.pop(n),
            ),
            config_entries=SimpleNamespace(async_forward_entry_setups=noop, async_unload_platforms=noop),
            bus=SimpleNamespace(async_listen=lambda *a: lambda: None),
        )
        m = self.module
        stubs = {
            PACKAGE: m(PACKAGE, __path__=[]),
            "voluptuous": m("voluptuous", Schema=lambda v: v,
                            Required=lambda v, **k: v, Optional=lambda v, **k: v),
            "homeassistant": m("homeassistant", __path__=[]),
            "homeassistant.config_entries": m("homeassistant.config_entries", ConfigEntry=list),
            "homeassistant.const": m("homeassistant.const", EVENT_RECORDER_HOURLY_STATISTICS_GENERATED="hour"),
            "homeassistant.core": m("homeassistant.core", Event=object, HomeAssistant=object, ServiceCall=object),
            "homeassistant.exceptions": m("homeassistant.exceptions", HomeAssistantError=RuntimeError),
            "homeassistant.helpers": m("homeassistant.helpers", __path__=[],
                                       config_validation=SimpleNamespace(string=str, boolean=bool)),
            "homeassistant.helpers.event": m("homeassistant.helpers.event",
                async_call_later=self.call_later, async_track_time_change=lambda *a, **k: lambda: None),
            "homeassistant.util": m("homeassistant.util", dt=SimpleNamespace(utcnow=lambda: self.now)),
        }
        definitions = {
            "canonical_statistics": dict(async_refresh_canonical_tail_statistics=noop, forget_publication_lock=lambda *a: None),
            "const": dict(CONF_METER_NUMBER="meter_number", CONF_MICROSOFT_CLIENT_ID="microsoft_client_id",
                CONF_MICROSOFT_TOKEN="microsoft_token", CONF_OUTLOOK_CHECK_HOUR="outlook_check_hour",
                CONF_OUTLOOK_FOLDER="outlook_folder", CONF_OUTLOOK_SENDER="outlook_sender",
                CONF_OUTLOOK_SUBJECT="outlook_subject", DEFAULT_OUTLOOK_CHECK_HOUR=7, DOMAIN="duon_gaz", PLATFORMS=[]),
            "diagnostics": dict(DuonDiagnostics=Diagnostics),
            "graph": dict(DuonGraphAuthError=GraphAuth, DuonGraphError=GraphError, DuonGraphClient=lambda *a: None),
            "history_import": dict(async_import_history_file=noop),
            "invoice_import": dict(async_import_invoice=noop),
            "invoice_parser": dict(DuonInvoiceParseError=ValueError, parse_invoice_pdf=lambda *a: None),
            "microsoft_auth": dict(DuonMicrosoftAuthError=AuthError, DuonMicrosoftReauthRequired=Reauth,
                MicrosoftTokenSession=lambda *a: None),
            "outlook_sync": dict(DuonOutlookSynchronizer=Sync),
            "runtime": dict(DuonGazRuntime=Runtime),
        }
        for name, attrs in definitions.items():
            qualified = PACKAGE + "." + name
            stubs[qualified] = m(qualified, **attrs)
        rules = self.load("diagnostic_rules", stubs)
        self.load("outlook_retry", stubs)
        self.integration = self.load("integration", stubs, "__init__.py")
        await self.integration.async_setup_entry(self.hass, self.entry)
        return self

    async def unload(self):
        await self.integration.async_unload_entry(self.hass, self.entry)


class RetryLifecycle(unittest.IsolatedAsyncioTestCase):
    async def test_startup_error_manual_success_cancels_stale_retry(self):
        h = await Harness(outcomes=[AuthError(), True]).start()
        self.assertEqual(h.active_timer().delay, 30)
        await h.fire()
        self.assertEqual(h.reports[-1]["status"], "Ponawianie")
        self.assertEqual(h.reports[-1]["problemy"], [])
        self.assertNotIn("raw-private-body", str(h.data))
        old = h.active_timer()
        self.assertEqual(old.delay, 60)
        await h.services["sync_outlook"](None)
        self.assertTrue(old.cancelled)
        self.assertEqual(h.reports[-1]["status"], "OK")
        self.assertNotIn("outlook_retry", h.data)
        await old.callback(h.now)
        self.assertEqual(h.sync_reasons, ["startup", "manual_service"])
        await h.unload()

    async def test_exhaustion_and_automatic_recovery(self):
        h = await Harness(outcomes=[AuthError() for _ in range(6)] + [True]).start()
        for attempt in range(1, 6):
            await h.fire()
            self.assertEqual(h.data["outlook_retry"]["failures"], attempt)
            self.assertEqual(h.reports[-1]["problemy"], [])
        await h.fire()
        self.assertEqual(h.data["outlook_retry"]["status"], "exhausted")
        self.assertEqual(h.reports[-1]["problemy"][0]["kod"], "graph")
        self.assertEqual(h.active_timer().delay, 10800)
        await h.fire()
        self.assertEqual(h.reports[-1]["status"], "OK")
        self.assertNotIn("outlook_retry", h.data)
        await h.unload()

    async def test_reload_preserves_retry_due_and_unload_cancels_timer(self):
        h = await Harness(outcomes=[AuthError()]).start()
        await h.fire()
        timer = h.active_timer()
        await h.unload()
        self.assertTrue(timer.cancelled)
        resumed = Harness(data=h.data, outcomes=[Reauth()])
        resumed.now = h.now + timedelta(seconds=15)
        await resumed.start()
        self.assertEqual(resumed.active_timer().delay, 45)
        self.assertEqual(resumed.reports[-1]["problemy"], [])
        await resumed.fire()
        self.assertEqual(resumed.reauth, 1)
        self.assertNotIn("outlook_retry", resumed.data)
        self.assertEqual(resumed.reports[-1]["problemy"][0]["kod"], "auth")
        self.assertFalse([t for t in resumed.timers if not t.cancelled and not t.fired])
        await resumed.unload()
