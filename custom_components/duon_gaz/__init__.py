"""Integracja DUON Gaz."""
from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import TypeAlias

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_RECORDER_HOURLY_STATISTICS_GENERATED
from homeassistant.core import Event, HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.event import async_call_later, async_track_time_change
from homeassistant.util import dt as dt_util

from .canonical_statistics import (
    async_refresh_canonical_tail_statistics,
    forget_publication_lock,
)
from .const import (
    CONF_METER_NUMBER,
    CONF_MICROSOFT_CLIENT_ID,
    CONF_MICROSOFT_TOKEN,
    CONF_OUTLOOK_CHECK_HOUR,
    CONF_OUTLOOK_FOLDER,
    CONF_OUTLOOK_SENDER,
    CONF_OUTLOOK_SUBJECT,
    DEFAULT_OUTLOOK_CHECK_HOUR,
    DOMAIN,
    PLATFORMS,
)
from .diagnostics import DuonDiagnostics
from .graph import DuonGraphAuthError, DuonGraphClient, DuonGraphError
from .history_import import async_import_history_file
from .invoice_import import async_import_invoice
from .invoice_parser import DuonInvoiceParseError, parse_invoice_pdf
from .microsoft_auth import (
    DuonMicrosoftAuthError,
    DuonMicrosoftReauthRequired,
    MicrosoftTokenSession,
)
from .outlook_sync import DuonOutlookSynchronizer
from .outlook_retry import next_retry, retry_due
from .runtime import DuonGazRuntime

_LOGGER = logging.getLogger(__name__)

DuonGazConfigEntry: TypeAlias = ConfigEntry[DuonGazRuntime]

SERVICE_IMPORT_HISTORY = "import_history"
SERVICE_IMPORT_INVOICE = "import_invoice"
SERVICE_REFRESH_TAIL = "refresh_tail"
SERVICE_SYNC_OUTLOOK = "sync_outlook"

_IMPORT_HISTORY_SCHEMA = vol.Schema(
    {
        vol.Optional("path", default="duon_gaz_history_seed.json"): cv.string,
        vol.Optional("replace", default=False): cv.boolean,
    }
)

_IMPORT_INVOICE_SCHEMA = vol.Schema(
    {
        vol.Required("path"): cv.string,
        vol.Optional("source_message_id"): cv.string,
    }
)


def _config_file_path(hass: HomeAssistant, value: str) -> Path:
    """Zwróć bezpieczną ścieżkę do pliku znajdującego się w /config."""
    root = Path(hass.config.config_dir).resolve()
    candidate = (root / value).resolve()
    try:
        candidate.relative_to(root)
    except ValueError as err:
        raise ValueError("Plik faktury musi znajdować się w katalogu /config.") from err
    if not candidate.is_file():
        raise ValueError(f"Nie znaleziono pliku faktury: {value}")
    return candidate


def _outlook_is_configured(entry: ConfigEntry) -> bool:
    """Sprawdź, czy wpis zawiera komplet danych potrzebnych do automatyzacji."""
    token = entry.data.get(CONF_MICROSOFT_TOKEN)
    has_refresh_token = isinstance(token, dict) and bool(token.get("refresh_token"))
    return bool(
        entry.data.get(CONF_MICROSOFT_CLIENT_ID)
        and has_refresh_token
        and entry.data.get(CONF_OUTLOOK_FOLDER)
        and entry.data.get(CONF_OUTLOOK_SENDER)
        and entry.data.get(CONF_OUTLOOK_SUBJECT)
        and entry.data.get(CONF_METER_NUMBER)
    )


async def async_setup_entry(hass: HomeAssistant, entry: DuonGazConfigEntry) -> bool:
    """Skonfiguruj DUON Gaz z wpisu integracji."""
    runtime = DuonGazRuntime(hass, entry.entry_id, dict(entry.data))
    await runtime.async_load()
    entry.runtime_data = runtime
    runtime.async_start()

    synchronizer: DuonOutlookSynchronizer | None = None
    if _outlook_is_configured(entry):
        auth_session = MicrosoftTokenSession(hass, entry)
        synchronizer = DuonOutlookSynchronizer(
            runtime,
            DuonGraphClient(hass, auth_session),
            dict(entry.data),
        )

    diagnostics = DuonDiagnostics(runtime, outlook_configured=synchronizer is not None)

    async def _record_outlook_failure(stage: str, reason: str, err: Exception) -> None:
        detail = {"stage": stage, "error": type(err).__name__}
        # Only locally generated codes and HTTP status; never raw OAuth/Graph bodies.
        if isinstance(err, (DuonMicrosoftAuthError, DuonGraphError)):
            detail["code"] = getattr(err, "diagnostic_code", "unknown")
            status = getattr(err, "http_status", None)
            if status is not None:
                detail["http_status"] = status
        runtime.data["last_outlook_sync"] = {
            "status": "error", "reason": reason,
            "finished_at": dt_util.utcnow().isoformat(),
            "errors": [detail],
        }
        try:
            await runtime.async_save()
        finally:
            diagnostics.update()

    async def _mark_publication_failure() -> None:
        if (runtime.data.get("canonical_publication") or {}).get("verified"):
            runtime.data["canonical_refresh_pending"] = True
            try:
                await runtime.async_save()
            finally:
                diagnostics.update()
        else:
            diagnostics.update()

    async def _handle_import_history(call: ServiceCall) -> None:
        try:
            await async_import_history_file(
                runtime,
                call.data["path"],
                replace=call.data["replace"],
            )
        except (OSError, ValueError) as err:
            raise HomeAssistantError(str(err)) from err

    async def _handle_import_invoice(call: ServiceCall) -> None:
        meter_number = str(entry.data.get(CONF_METER_NUMBER) or "").strip()
        if not meter_number:
            raise HomeAssistantError(
                "Brak numeru licznika DUON. Użyj Przekonfiguruj i podaj numer licznika."
            )

        try:
            path = _config_file_path(hass, call.data["path"])
            invoice = await hass.async_add_executor_job(
                parse_invoice_pdf,
                path,
                meter_number,
            )
            result = await async_import_invoice(
                runtime,
                invoice,
                source_message_id=call.data.get("source_message_id"),
                source_attachment_name=path.name,
            )
        except (DuonInvoiceParseError, OSError, ValueError) as err:
            raise HomeAssistantError(str(err)) from err

        refresh_result = None
        # Koszty zmieniają się również po fakturze bez nowej kotwicy.
        if result.get("status") == "imported":
            if (runtime.data.get("canonical_publication") or {}).get("verified"):
                runtime.data["canonical_refresh_pending"] = True
                await runtime.async_save()
            try:
                refresh_result = await async_refresh_canonical_tail_statistics(
                    runtime,
                    reason="invoice_import",
                )
            except Exception as err:
                await _mark_publication_failure()
                refresh_result = {
                    "status": "error",
                    "reason": str(err),
                }
                _LOGGER.warning(
                    "Faktura DUON została zaimportowana, ale przebudowa historii kanonicznej nie powiodła się: %s",
                    err,
                )

        runtime.data["last_invoice_import"] = {
            **result,
            "path": call.data["path"],
            "canonical_refresh": refresh_result,
        }
        await runtime.async_save()
        runtime.async_notify()
        diagnostics.update()

    async def _handle_refresh_tail(_call: ServiceCall) -> None:
        try:
            await async_refresh_canonical_tail_statistics(
                runtime,
                reason="manual_service",
            )
        except Exception as err:
            await _mark_publication_failure()
            raise HomeAssistantError(str(err)) from err
        diagnostics.update()

    outlook_lock = asyncio.Lock()
    retry_cancel = None
    retry_generation = 0
    outlook_closed = False

    def _cancel_retry() -> None:
        nonlocal retry_cancel, retry_generation
        retry_generation += 1
        if retry_cancel is not None:
            retry_cancel()
            retry_cancel = None

    def _close_outlook() -> None:
        nonlocal outlook_closed
        outlook_closed = True
        _cancel_retry()

    runtime.listeners.append(_close_outlook)

    def _schedule_retry() -> None:
        nonlocal retry_cancel
        _cancel_retry()
        due = retry_due(runtime.data.get("outlook_retry"))
        if outlook_closed or due is None:
            return
        generation = retry_generation

        async def _retry_callback(_now) -> None:
            nonlocal retry_cancel
            if generation != retry_generation or outlook_closed:
                return
            retry_cancel = None
            await _run_outlook_sync(reason="automatic_retry", raise_service_error=False,
                                    expected_generation=generation)

        delay = max(1, (due - dt_util.utcnow()).total_seconds())
        retry_cancel = async_call_later(hass, delay, _retry_callback)

    async def _run_outlook_sync(
        *,
        reason: str,
        raise_service_error: bool,
        expected_generation: int | None = None,
    ) -> None:
        async with outlook_lock:
            if outlook_closed or (expected_generation is not None and expected_generation != retry_generation):
                return
            _cancel_retry()
            await _run_outlook_sync_locked(reason=reason, raise_service_error=raise_service_error)

    async def _run_outlook_sync_locked(
        *,
        reason: str,
        raise_service_error: bool,
    ) -> None:
        if synchronizer is None:
            if raise_service_error:
                raise HomeAssistantError(
                    "Outlook nie jest jeszcze połączony z DUON Gaz. Użyj akcji Przekonfiguruj / Połącz Outlook w integracji."
                )
            return

        try:
            result = await synchronizer.async_sync(reason=reason)
        except (DuonMicrosoftReauthRequired, DuonGraphAuthError) as err:
            runtime.data.pop("outlook_retry", None)
            await _record_outlook_failure("auth", reason, err)
            entry.async_start_reauth(hass)
            _LOGGER.warning("Autoryzacja Outlook DUON Gaz wymaga odnowienia: %s", type(err).__name__)
            if raise_service_error:
                raise HomeAssistantError(str(err)) from err
            return
        except (DuonMicrosoftAuthError, DuonGraphError, ValueError) as err:
            if getattr(err, "retryable", False):
                state = next_retry(runtime.data.get("outlook_retry"), dt_util.utcnow(),
                                   getattr(err, "retry_after", 0))
                runtime.data["outlook_retry"] = state
                await _record_outlook_failure("graph", reason, err)
                _schedule_retry()
                _LOGGER.log(
                    logging.WARNING if state["status"] == "exhausted" else logging.DEBUG,
                    "Outlook DUON Gaz: %s (%s); próby: %s; następna: %s",
                    type(err).__name__, getattr(err, "diagnostic_code", "unknown"),
                    state["failures"], state["next_at"],
                )
            else:
                runtime.data.pop("outlook_retry", None)
                await _record_outlook_failure("graph", reason, err)
                _LOGGER.warning("Synchronizacja Outlook DUON Gaz nie powiodła się: %s", type(err).__name__)
            if raise_service_error:
                raise HomeAssistantError(str(err)) from err
            return
        except Exception as err:
            runtime.data.pop("outlook_retry", None)
            await _record_outlook_failure("unexpected", reason, err)
            _LOGGER.error("Nieoczekiwany błąd synchronizacji DUON Gaz: %s", type(err).__name__)
            if raise_service_error:
                raise HomeAssistantError("Nieoczekiwany błąd synchronizacji DUON Gaz.") from err
            return

        if runtime.data.pop("outlook_retry", None) is not None:
            await runtime.async_save()
        diagnostics.update()
        if result.get("status") != "ok":
            _LOGGER.warning(
                "Synchronizacja Outlook DUON Gaz zakończyła się częściowo: %s",
                result.get("errors"),
            )

    async def _handle_sync_outlook(_call: ServiceCall) -> None:
        await _run_outlook_sync(reason="manual_service", raise_service_error=True)

    async def _handle_hourly_statistics(_event: Event) -> None:
        try:
            result = await async_refresh_canonical_tail_statistics(
                runtime,
                reason="recorder_hourly_statistics_generated",
            )
        except Exception as err:
            await _mark_publication_failure()
            _LOGGER.warning(
                "Automatyczne odświeżenie bieżącego ogona DUON Gaz nie powiodło się: %s",
                type(err).__name__,
            )
            return

        diagnostics.update()
        if result.get("status") == "skipped":
            _LOGGER.debug(
                "Automatyczne odświeżenie bieżącego ogona DUON Gaz pominięto: %s",
                result.get("reason"),
            )

    hass.services.async_register(
        DOMAIN,
        SERVICE_IMPORT_HISTORY,
        _handle_import_history,
        schema=_IMPORT_HISTORY_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_IMPORT_INVOICE,
        _handle_import_invoice,
        schema=_IMPORT_INVOICE_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_REFRESH_TAIL,
        _handle_refresh_tail,
        schema=vol.Schema({}),
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SYNC_OUTLOOK,
        _handle_sync_outlook,
        schema=vol.Schema({}),
    )

    runtime.listeners.append(
        hass.bus.async_listen(
            EVENT_RECORDER_HOURLY_STATISTICS_GENERATED,
            _handle_hourly_statistics,
        )
    )

    if synchronizer is not None:
        check_hour = int(
            entry.data.get(CONF_OUTLOOK_CHECK_HOUR, DEFAULT_OUTLOOK_CHECK_HOUR)
        )

        async def _scheduled_outlook_sync(_now) -> None:
            await _run_outlook_sync(
                reason="daily_schedule",
                raise_service_error=False,
            )

        async def _startup_outlook_sync(_now) -> None:
            await _run_outlook_sync(
                reason="startup",
                raise_service_error=False,
            )

        runtime.listeners.append(
            async_track_time_change(
                hass,
                _scheduled_outlook_sync,
                hour=check_hour,
                minute=0,
                second=0,
            )
        )
        if retry_due(runtime.data.get("outlook_retry")) is not None:
            _schedule_retry()
        else:
            runtime.listeners.append(
                async_call_later(hass, 30, _startup_outlook_sync)
            )

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    diagnostics.update()
    return True


async def async_unload_entry(hass: HomeAssistant, entry: DuonGazConfigEntry) -> bool:
    """Wyładuj wpis integracji."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.services.async_remove(DOMAIN, SERVICE_IMPORT_HISTORY)
        hass.services.async_remove(DOMAIN, SERVICE_IMPORT_INVOICE)
        hass.services.async_remove(DOMAIN, SERVICE_REFRESH_TAIL)
        hass.services.async_remove(DOMAIN, SERVICE_SYNC_OUTLOOK)
        await entry.runtime_data.async_unload()
        forget_publication_lock(entry.entry_id)
    return unload_ok
