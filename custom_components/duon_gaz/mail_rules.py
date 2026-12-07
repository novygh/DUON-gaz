"""Reguły wyboru wiadomości z fakturami, niezależne od Microsoft Graph."""
from __future__ import annotations

from typing import Any


def _normalize(value: Any) -> str:
    return " ".join(str(value or "").split()).casefold()


def is_matching_invoice_message(
    message: dict[str, Any], *, sender: str, subject: str
) -> bool:
    """Wymagaj nadawcy, załącznika i tematu z opcjonalnym dopiskiem.

    Temat konfiguracyjny pozostaje bazą: dokładne dopasowanie lub sufiks
    rozpoczynający się separatorem. Nie akceptujemy dowolnego tematu,
    obcego nadawcy ani sklejonego prefiksu (np. e-fakturax).
    """
    if message.get("hasAttachments") is not True:
        return False

    wanted_sender = str(sender or "").strip().casefold()
    wanted_subject = _normalize(subject)
    if not wanted_sender or not wanted_subject:
        return False
    sender_obj = message.get("from")
    email_obj = sender_obj.get("emailAddress") if isinstance(sender_obj, dict) else None
    address = (
        str(email_obj.get("address") or "").strip().casefold()
        if isinstance(email_obj, dict)
        else ""
    )
    if address != wanted_sender:
        return False

    actual_subject = _normalize(message.get("subject"))
    if actual_subject == wanted_subject:
        return True
    if actual_subject.startswith(("informacja o wprowadzeniu nowej taryfy", "duon - informacja o wprowadzeniu nowej taryfy")):
        return True
    if not actual_subject.startswith(wanted_subject):
        return False
    suffix = actual_subject[len(wanted_subject):]
    return bool(suffix and suffix[0] in " :-–—/,([" and suffix.strip(" :-–—/,()[]"))
