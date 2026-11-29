"""Locale conventions for number, money, percent and date output."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Locale:
    name: str
    decimal: str
    thousands: str
    currency: str
    currency_after: bool
    percent_space: bool
    date_format: str


EN = Locale("en", ".", ",", "$", False, False, "%b %d, %Y")
DE = Locale("de", ",", ".", "€", True, True, "%d.%m.%Y")
FR = Locale("fr", ",", " ", "€", True, True, "%d/%m/%Y")

_LOCALES = {loc.name: loc for loc in (EN, DE, FR)}


def get_locale(name):
    try:
        return _LOCALES[name]
    except KeyError:
        raise ValueError("unknown locale: %s" % name) from None
