"""Pure diagnostic rules. Never expose tokens, message IDs or PDF contents."""
from __future__ import annotations

import calendar
from datetime import date, timedelta
from typing import Any

INVOICE_GRACE_DAYS = 14

_STAGE_HINTS = {
    "graph": "Sprawdź połączenie z Outlook, folder i dostęp do Internetu.",
    "auth": "Otwórz naprawę integracji i ponownie połącz Outlook.",
    "attachments": "Sprawdź załączniki w folderze faktur Outlook.",
    "pdf_probe": "Sprawdź, czy załącznik jest poprawnym PDF.",
    "invoice_preflight": "Sprawdź format faktury i numer licznika używany jako hasło PDF. Nie usuwaj historii.",
    "invoice_commit": "Sprawdź dziennik HA; paczka faktur została wstrzymana.",
    "store_commit": "Sprawdź wolne miejsce i błędy zapisu magazynu HA.",
    "tariff": "Sprawdź pismo taryfowe, datę, grupy i stawki na fakturze. Nie zgaduj cen.",
    "canonical_refresh": "Sprawdź Recorder i dziennik DUON Gaz. Integracja ponowi publikację automatycznie.",
    "unexpected": "Sprawdź dziennik HA dla integracji duon_gaz.",
}


def latest_invoice(periods: list[dict]) -> dict:
    valid = [item for item in periods if isinstance(item, dict) and item.get("period_end")]
    return max(valid, key=lambda item: (str(item["period_end"]), str(item.get("issue_date", ""))), default={})


def monthly_invoice_deadline(periods: list[dict]) -> date | None:
    """Warn only after three consecutive, complete calendar-month invoices."""
    months = set()
    for item in periods:
        try:
            start = date.fromisoformat(item["period_start"])
            end = date.fromisoformat(item["period_end"])
        except (KeyError, ValueError, TypeError):
            continue
        if start.day == 1 and end == date(start.year, start.month, calendar.monthrange(start.year, start.month)[1]):
            months.add(start.year * 12 + start.month - 1)
    if not months:
        return None
    last = max(months)
    if not {last, last - 1, last - 2}.issubset(months):
        return None
    latest = latest_invoice(periods)
    year, month = divmod(last, 12)
    last_end = date(year, month + 1, calendar.monthrange(year, month + 1)[1])
    if latest.get("period_end") != last_end.isoformat():
        return None
    next_year, next_month = divmod(last + 1, 12)
    next_end = date(next_year, next_month + 1, calendar.monthrange(next_year, next_month + 1)[1])
    return next_end + timedelta(days=INVOICE_GRACE_DAYS)


def build_diagnostics(data: dict[str, Any], *, today: date, outlook_configured: bool,
                      publication_pending: bool = False, active_tariff: dict | None = None,
                      auto_tariff: bool = True) -> dict[str, Any]:
    sync = data.get("last_outlook_sync") or {}
    tariff = data.get("tariff_sync") or {}
    publication = data.get("canonical_publication") or {}
    guard = data.get("invoice_import_guard") or {}
    periods = data.get("billing_periods", [])
    latest = latest_invoice(periods)
    issues = {}
    stages = set()
    retry = data.get("outlook_retry") or {}
    retry_pending = False
    if outlook_configured:
        for error in sync.get("errors", []):
            stage = error.get("stage") if isinstance(error, dict) else None
            stages.add(stage if stage in _STAGE_HINTS else "unexpected")
        if sync.get("status") in ("error", "blocked", "partial") and not stages:
            stages.add("unexpected")
        # Publication failures are evaluated separately; an hourly recovery
        # must clear the alert even if the historical sync report failed.
        stages.discard("canonical_refresh")
        # Tariff status belongs to the last tariff scan, not an old error report.
        stages.discard("tariff")
        retry_pending = (
            retry.get("status") == "pending" and sync.get("status") == "error"
            and "graph" in stages
        )
        if retry_pending:
            stages.discard("graph")
        for stage in sorted(stages):
            issues[stage] = _STAGE_HINTS[stage]
        if tariff.get("status") == "partial":
            issues["tariff"] = _STAGE_HINTS["tariff"]
        if not sync.get("status") and not issues:
            state = "Oczekiwanie"
        else:
            state = "Ponawianie" if retry_pending else "OK"
        deadline = monthly_invoice_deadline(periods)
        if deadline and today > deadline:
            issues["missing_invoice"] = (
                "Brak oczekiwanej faktury miesięcznej po " + deadline.isoformat()
                + ". Sprawdź pocztę oraz reguły przenoszenia wiadomości do folderu DUON."
            )
    else:
        deadline = None
        state = "Outlook niepołączony"
    if publication_pending or data.get("canonical_refresh_pending"):
        issues["canonical_refresh"] = _STAGE_HINTS["canonical_refresh"]
    if issues:
        state = "Błąd" if any(k not in ("missing_invoice", "tariff") for k in issues) else "Ostrzeżenie"
    estimates_uncertain = retry_pending or bool(issues.keys() & {
        "graph", "auth", "attachments", "pdf_probe", "invoice_preflight",
        "invoice_commit", "store_commit", "unexpected", "tariff", "missing_invoice", "canonical_refresh",
    })
    return {
        "status": state,
        "problemy": [{"kod": k, "wskazowka": v} for k, v in sorted(issues.items())],
        "koszty_moga_byc_nieaktualne": estimates_uncertain,
        "ostatnia_synchronizacja": sync.get("finished_at"),
        "status_outlook": sync.get("status"),
        "outlook_ponawianie": {k: retry.get(k) for k in ("status", "failures", "first_failure_at", "next_at")} if outlook_configured and retry else None,
        "outlook_bledy_techniczne": [
            {k: item[k] for k in ("stage", "code", "http_status") if k in item}
            for item in sync.get("errors", []) if isinstance(item, dict) and "code" in item
        ] if outlook_configured else [],
        "liczba_pdf_ostatniej_synchronizacji": sync.get("pdf_count"),
        "liczba_wiadomosci_ostatniej_synchronizacji": sync.get("matched_messages"),
        "wersja_parsera_faktur": sync.get("parser_version") or guard.get("parser_version"),
        "etap_blokady_importu": guard.get("stage") if guard.get("status") == "blocked" else None,
        "odcisk_pdf_blokady": guard.get("fingerprint") if guard.get("status") == "blocked" else None,
        "ostatnia_poprawna_synchronizacja": data.get("last_outlook_success_at"),
        "ostatnia_faktura_od": latest.get("period_start"),
        "ostatnia_faktura_do": latest.get("period_end"),
        "liczba_faktur": len(periods),
        "termin_kontrolny_faktury": deadline.isoformat() if deadline else None,
        "status_taryfy": tariff.get("status"),
        "liczba_pism_taryfowych": tariff.get("recognized_notices"),
        "automatyczna_taryfa": auto_tariff,
        "aktywna_taryfa": {k: active_tariff.get(k) for k in ("effective_from", "tariff_number", "source", "rates")} if active_tariff else None,
        "publikacja_zweryfikowana": publication.get("verified", False),
        "ostatnia_publikacja": publication.get("verified_at"),
        "publikacja_oczekuje": bool(publication_pending or data.get("canonical_refresh_pending")),
    }


def notification_message(report: dict) -> str:
    lines = ["**DUON Gaz — wymagane sprawdzenie**", ""]
    lines.extend(f"- **{issue['kod']}** — {issue['wskazowka']}" for issue in report["problemy"])
    lines += ["", f"Ostatnia faktura do: {report['ostatnia_faktura_do'] or 'brak'}",
              "Dotychczasowe dane rozliczeniowe nie są zastępowane niezweryfikowanymi danymi. "
              "Szacunki lub publikacja kosztów mogą być nieaktualne.",
              "Szczegóły: encja diagnostyczna DUON Gaz → Diagnostyka synchronizacji."]
    return "\n".join(lines)
