"""Official exchange rates published daily by the National Bank of Moldova (BNM), as XML."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

import httpx
from defusedxml import ElementTree

URL = "https://www.bnm.md/en/official_exchange_rates"


class BNMError(RuntimeError):
    pass


@dataclass(frozen=True)
class Rate:
    code: str
    name: str
    nominal: int
    value: Decimal  # MDL for `nominal` units

    @property
    def per_unit(self) -> Decimal:
        return self.value / self.nominal


def parse(xml: str | bytes) -> tuple[date, list[Rate]]:
    """The publication date and the rates from a BNM XML document."""
    try:
        root = ElementTree.fromstring(xml)
    except ElementTree.ParseError as error:
        raise BNMError("Răspunsul BNM nu este XML valid.") from error
    if root.tag != "ValCurs" or not root.get("Date"):
        raise BNMError("Răspunsul BNM nu are forma așteptată (ValCurs).")
    published = datetime.strptime(root.get("Date"), "%d.%m.%Y").date()
    rates = []
    for item in root.findall("Valute"):
        try:
            rates.append(Rate(
                code=(item.findtext("CharCode") or "").strip(),
                name=(item.findtext("Name") or "").strip(),
                nominal=int(item.findtext("Nominal") or 1),
                value=Decimal((item.findtext("Value") or "").strip()),
            ))
        except (InvalidOperation, ValueError) as error:
            raise BNMError(f"Curs invalid în răspunsul BNM: {error}") from error
    if not rates:
        raise BNMError(f"BNM nu are cursuri pentru {published:%d.%m.%Y}.")
    return published, rates


def fetch(day: date, client: httpx.Client | None = None) -> tuple[date, list[Rate]]:
    http = client or httpx.Client(timeout=20, follow_redirects=True)
    try:
        response = http.get(URL, params={"get_xml": 1, "date": day.strftime("%d.%m.%Y")})
        response.raise_for_status()
    except httpx.HTTPError as error:
        raise BNMError(f"BNM nu răspunde: {error}") from error
    return parse(response.content)
