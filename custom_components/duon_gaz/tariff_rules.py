"""Deterministyczne reguły taryf: pismo DUON, kontekst faktury i daty."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal
from io import BytesIO
import hashlib
import json
import re
from typing import Any

RATE_KEYS = ("gas_rate_net", "dist_var_rate_net", "subscription_net", "dist_fixed_net", "vat")
_NOTICE_TITLE = re.compile(r"Informacja o wprowadzeniu nowej Taryfy dla paliw gazowych nr\s+(\d+)", re.I)


def parse_tariff_notice(text: str) -> dict[str, Any] | None:
    """Rozpoznaj wyłącznie znany układ zawiadomienia z tabelami taryfowymi."""
    text = text.replace("\xa0", " ").replace("−", "-")
    title = _NOTICE_TITLE.search(" ".join(text.split()))
    if title is None:
        if re.search(r"informacja o wprowadzeniu nowej taryfy", " ".join(text.split()), re.I):
            raise ValueError("Brak rozpoznawalnego numeru lub typu taryfy.")
        return None
    if not re.search(r"DUON\s+Dystrybucja", text, re.I):
        raise ValueError("Pismo taryfowe nie zawiera identyfikacji DUON.")
    effective = re.search(r"Taryfa\s+zostaje\s+wprowadzona\s+z\s+dniem\s+(\d{2}\.\d{2}\.\d{4})", text, re.I)
    if effective is None:
        raise ValueError("Brak jednoznacznej daty obowiązywania taryfy.")
    day = datetime.strptime(effective.group(1), "%d.%m.%Y").date().isoformat()
    # Nie mieszaj wierszy tabel sprzedaży i dystrybucji. Tabele zawierają
    # grosze/kWh, abonament i opłatę miesięczną w PLN. Grupy mocowe E-5+
    # mają inne jednostki; nie próbujemy ich wyceniać jako miesięcznych.
    split = re.split(r"Wysokość\s+stawek\s+dystrybucyjnych\s*:", text, flags=re.I)
    if len(split) != 2 or not re.search(r"\[gr/kWh\]", split[0]) or not re.search(r"\[gr/kWh\]", split[1]):
        raise ValueError("Nieobsługiwany układ lub jednostki tabel taryfowych.")
    def amount(value: str, divisor: int = 1) -> float:
        return float(Decimal(value.replace(",", ".")) / divisor)
    sale = {}
    dist = {}
    number = r"(\d+(?:[,.]\d+)?)"
    for m in re.finditer(r"(?m)^\s*((?:EP|ES|EO)-[1-7])\s+" + number + r"\s+" + number + r"\s+" + number + r"[ \t]*$", split[0]):
        group = m.group(1)
        if group in sale:
            raise ValueError("Powtórzona grupa sprzedaży w piśmie taryfowym.")
        sale[group] = {"exempt": amount(m.group(2), 100), "heating": amount(m.group(3), 100), "subscription_net": amount(m.group(4))}
    for m in re.finditer(r"(?m)^\s*(E-[1-4])\s+" + number + r"\s+" + number + r"[ \t]*$", split[1]):
        group = m.group(1)
        if group in dist:
            raise ValueError("Powtórzona grupa dystrybucji w piśmie taryfowym.")
        dist[group] = {"dist_fixed_net": amount(m.group(2)), "dist_var_rate_net": amount(m.group(3), 100)}
    if not sale or not dist:
        raise ValueError("Brak obsługiwanych wierszy tabel taryfowych.")
    return {"number": title.group(1), "effective_from": day, "sale": sale, "distribution": dist}


def parse_tariff_notice_pdf(content: bytes) -> dict[str, Any] | None:
    from pypdf import PdfReader
    reader = PdfReader(BytesIO(content))
    if reader.is_encrypted:
        return None
    return parse_tariff_notice("\n".join(page.extract_text() or "" for page in reader.pages))


def select_notice_rates(notice: dict, context: dict) -> dict:
    """Wybierz dokładne stawki grupy i statusu akcyzy z faktury."""
    sale = notice["sale"].get(context.get("sale_group"))
    dist = notice["distribution"].get(context.get("distribution_group"))
    excise = context.get("excise")
    if sale is None or dist is None or excise not in ("exempt", "heating"):
        raise ValueError("Brak obsługiwanej grupy taryfowej lub statusu akcyzy.")
    rates = {"gas_rate_net": sale[excise], "subscription_net": sale["subscription_net"],
             "dist_var_rate_net": dist["dist_var_rate_net"], "dist_fixed_net": dist["dist_fixed_net"],
             "vat": context["vat"]}
    # Jeżeli pismo obowiązuje w najnowszym okresie, jego stawki muszą
    # występować w faktycznych pozycjach PDF (nie w średnich ważonych).
    if context["period_start"] <= notice["effective_from"] <= context["period_end"]:
        for key in RATE_KEYS:
            if key == "vat":
                continue
            if not any(abs(rates[key] - x) < 1e-8 for x in context["rates"][key]):
                raise ValueError("Stawki pisma nie zgadzają się z pozycjami faktury.")
    return rates


def effective_tariff(schedule: list[dict], day: date) -> dict | None:
    applicable = [event for event in schedule if date.fromisoformat(event["effective_from"]) <= day]
    return max(applicable, key=lambda event: event["effective_from"], default=None)


def tariff_fingerprint(fallback: dict, schedule: list[dict]) -> str:
    payload = json.dumps({"fallback": fallback, "schedule": schedule}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


def update_tariffs(data: dict, contexts: list[dict], notices: list[dict]) -> tuple[bool, list[str]]:
    """Etapuj potwierdzone taryfy; nie usuwaj ani nie zmieniaj faktur/kotwic.

    Nowa faktura jednolita potwierdza stawki do prognozowania od dnia po
    okresie (nie jest to data prawna zmiany). Dla faktury mieszanej nigdy
    nie zgadujemy kolejności stawek. Pismo daje rzeczywistą datę.
    """
    before = list(data.get("tariff_schedule", []))
    schedule = {event["effective_from"]: event for event in before}
    old_context = data.get("tariff_invoice_context")
    options = [c for c in [old_context, *contexts] if c]
    context = max(options, key=lambda c: (c["period_end"], c["issue_date"]), default=None)
    if context:
        data["tariff_invoice_context"] = context
    pending = {n["effective_from"]: n for n in data.get("tariff_notices", [])}
    errors = []
    conflicts = set(data.get("tariff_conflicts", []))
    for notice in notices:
        day = notice["effective_from"]
        if day in pending and pending[day] != notice:
            conflicts.add(day)
            errors.append("Sprzeczne pisma taryfowe dla tej samej daty.")
        else:
            pending[day] = notice
    data["tariff_conflicts"] = sorted(conflicts)
    if conflicts and not errors:
        errors.append("Nierozstrzygnięte sprzeczne pisma taryfowe.")
    data["tariff_notices"] = sorted(pending.values(), key=lambda n: n["effective_from"])
    if context is None:
        if pending:
            errors.append("Brak faktury pozwalającej rozpoznać grupę taryfową.")
        return False, errors

    # Rozpatruj nowe i oczekujące pisma. Nie interpretuj ponownie
    # już przyjętej historycznej taryfy według późniejszej grupy faktury.
    for day, notice in sorted(pending.items()):
        if day in conflicts or (day in schedule and schedule[day].get("source") == "notice"):
            continue
        try:
            rates = select_notice_rates(notice, context)
            if day < context["period_start"]:
                # Opóźnione pismo może zostać przyjęte tylko przy zgodnej
                # jednoznacznej fakturze; nie wolno cofnąć bieżącej ceny.
                if not all(
                    context["rates"].get(key) == [rates[key]]
                    for key in RATE_KEYS if key != "vat"
                ):
                    raise ValueError("Brak zgodnej faktury dla historycznego pisma taryfowego.")
        except (ValueError, KeyError) as err:
            errors.append(str(err))
            continue
        schedule[day] = {"effective_from": day, "source": "notice", "tariff_number": notice["number"],
                         "sale_group": context["sale_group"], "distribution_group": context["distribution_group"],
                         "rates": rates}

    # Jednolita faktura daje potwierdzone stawki bieżące nawet bez pisma.
    # Nie zastępuje przyszłego zawiadomienia ani nie udaje daty prawnej.
    day = date.fromisoformat(context["period_end"])
    after = (day + timedelta(days=1)).isoformat()
    confirmed = context["rates"]
    active = effective_tariff(list(schedule.values()), day)
    if all(len(confirmed.get(key, [])) == 1 for key in RATE_KEYS if key != "vat"):
        rates = {key: confirmed[key][0] for key in RATE_KEYS if key != "vat"}
        rates["vat"] = context["vat"]
        if after not in schedule and (active is None or active["rates"] != rates):
            schedule[after] = {"effective_from": after, "source": "invoice_confirmed_after_period",
                               "rates": rates, "sale_group": context.get("sale_group"),
                               "distribution_group": context.get("distribution_group")}
    elif (
        not active
        or active.get("source") != "notice"
        or not context["period_start"] <= active["effective_from"] <= context["period_end"]
        or not all(
            any(abs(active["rates"][key] - x) < 1e-8 for x in confirmed.get(key, []))
            for key in RATE_KEYS if key != "vat"
        )
    ):
        errors.append("Faktura z wieloma stawkami wymaga potwierdzonej daty i taryfy z pisma.")

    data["tariff_schedule"] = sorted(schedule.values(), key=lambda e: e["effective_from"])
    return before != data["tariff_schedule"], errors
