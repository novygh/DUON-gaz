"""Ścisłe parsowanie wartości dziesiętnych z formularzy HA."""
from decimal import Decimal, InvalidOperation
import re

BOUNDS = {
    "conversion_factor": (8, 14),
    "gas_rate_net": (0, 5),
    "dist_var_rate_net": (0, 5),
    "subscription_net": (0, 500),
    "dist_fixed_net": (0, 500),
    "vat": (0, 1),
}


def normalize_decimal_settings(values):
    result = dict(values)
    errors = {}
    for key, (low, high) in BOUNDS.items():
        raw = str(values.get(key, "")).strip()
        try:
            if not re.fullmatch(r"\d+(?:[,.]\d+)?", raw):
                raise ValueError
            value = Decimal(raw.replace(",", "."))
            if not Decimal(low) <= value <= Decimal(high):
                raise ValueError
            result[key] = float(value)
        except (InvalidOperation, ValueError):
            errors[key] = "invalid_decimal"
    return result, errors


def suggested_settings(values):
    result = dict(values)
    for key in BOUNDS:
        if key in result:
            result[key] = str(result[key])
    result.setdefault("auto_tariff", True)
    return result
