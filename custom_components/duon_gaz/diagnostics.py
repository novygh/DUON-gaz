"""One persistent HA notification per entry, with automatic recovery."""
from __future__ import annotations

import logging

from homeassistant.components import persistent_notification
from homeassistant.util import dt as dt_util

from .canonical_statistics import canonical_refresh_required
from .diagnostic_rules import build_diagnostics, notification_message

_LOGGER = logging.getLogger(__name__)


class DuonDiagnostics:
    def __init__(self, runtime, *, outlook_configured: bool) -> None:
        self.runtime = runtime
        self.outlook_configured = outlook_configured
        self.notification_id = f"duon_gaz_diagnostics_{runtime.entry_id}"
        self._signature = None

    def update(self) -> None:
        report = build_diagnostics(
            self.runtime.data, today=dt_util.now().date(),
            outlook_configured=self.outlook_configured,
            publication_pending=canonical_refresh_required(self.runtime),
            active_tariff=self.runtime.current_tariff,
            auto_tariff=self.runtime.config.get("auto_tariff", True),
        )
        self.runtime.diagnostic_report = report
        self.runtime.async_notify()
        # Timestamps of every retry are diagnostic attributes, not a reason
        # to create a fresh notification. A changed issue or recovery is.
        signature = (
            tuple((issue["kod"], issue["wskazowka"]) for issue in report["problemy"]),
            report["odcisk_pdf_blokady"],
        ) if report["problemy"] else ()
        if signature == self._signature:
            return
        try:
            if signature:
                persistent_notification.async_create(
                    self.runtime.hass, notification_message(report),
                    title="DUON Gaz — problem z rozliczeniem",
                    notification_id=self.notification_id,
                )
            else:
                persistent_notification.async_dismiss(
                    self.runtime.hass, self.notification_id
                )
        except Exception:
            _LOGGER.exception("Nie udało się zaktualizować powiadomienia DUON Gaz")
            return
        self._signature = signature
