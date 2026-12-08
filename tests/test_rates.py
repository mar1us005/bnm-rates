from datetime import date, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from defusedxml import EntitiesForbidden
from fastapi.testclient import TestClient

from bnm_rates.app import create_app
from bnm_rates.bnm import BNMError, fetch, parse
from bnm_rates.cli import main
from bnm_rates.store import Store

TODAY = date(2026, 12, 8)  # a Tuesday


def xml(day: date, eur: str, usd: str = "18.5862") -> str:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<ValCurs Date="{day:%d.%m.%Y}" name="Official exchange rate">
  <Valute ID="47"><NumCode>978</NumCode><CharCode>EUR</CharCode><Nominal>1</Nominal><Name>Euro</Name><Value>{eur}</Value></Valute>
  <Valute ID="44"><NumCode>840</NumCode><CharCode>USD</CharCode><Nominal>1</Nominal><Name>US Dollar</Name><Value>{usd}</Value></Valute>
  <Valute ID="40"><NumCode>643</NumCode><CharCode>RUB</CharCode><Nominal>10</Nominal>
    <Name>Russian Ruble</Name><Value>2.3450</Value></Valute>
</ValCurs>"""


def published_for(requested: date) -> date:
    """Like BNM: Saturday and Sunday get Friday's rates."""
    return requested - timedelta(days=max(0, requested.weekday() - 4))


def fake_bnm(requests: list | None = None) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        requested = datetime.strptime(request.url.params["date"], "%d.%m.%Y").date()
        if requests is not None:
            requests.append(requested)
        day = published_for(requested)
        eur = Decimal("20.0000") + Decimal("0.0100") * (day - date(2026, 11, 1)).days
        return httpx.Response(200, text=xml(day, f"{eur:.4f}"))
    return httpx.Client(transport=httpx.MockTransport(handler))


@pytest.fixture
def store(tmp_path) -> Store:
    store = Store(tmp_path / "rates.sqlite3")
    store.sync(days=40, today=TODAY, client=fake_bnm())
    return store


def test_parse_bnm_xml():
    day, rates = parse(xml(date(2026, 12, 5), "20.1307"))
    assert day == date(2026, 12, 5)
    assert [(r.code, r.nominal, str(r.value)) for r in rates] == [("EUR", 1, "20.1307"), ("USD", 1, "18.5862"), ("RUB", 10, "2.3450")]
    assert rates[2].per_unit == Decimal("0.2345")


@pytest.mark.parametrize("body, message", [
    ("nu e xml", "XML valid"), ("<Other/>", "ValCurs"), ('<ValCurs Date="05.12.2026"></ValCurs>', "nu are cursuri"),
])
def test_bad_responses(body, message):
    with pytest.raises(BNMError, match=message):
        parse(body)


def test_dangerous_xml_is_refused():
    bomb = '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><ValCurs Date="05.12.2026">&a;</ValCurs>'
    with pytest.raises(EntitiesForbidden):
        parse(bomb)


def test_request_uses_the_bnm_date_format():
    seen = []
    fetch(date(2026, 12, 5), fake_bnm(seen))
    assert seen == [date(2026, 12, 5)]


def test_http_errors_are_clear():
    client = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(503)))
    with pytest.raises(BNMError, match="nu răspunde"):
        fetch(TODAY, client)


def test_sync_downloads_only_missing_days(store):
    seen = []
    assert store.sync(days=40, today=TODAY, client=fake_bnm(seen)) == 1  # only today is refreshed
    assert seen == [TODAY]
    assert store.sync(days=45, today=TODAY, client=fake_bnm()) == 6


def test_weekend_uses_fridays_rates(store):
    friday, _ = store.rates(date(2026, 12, 5))
    sunday, rates = store.rates(date(2026, 12, 6))
    assert friday == sunday == date(2026, 12, 4)
    assert store.rates()[0] == TODAY


def test_conversion_through_mdl(store):
    eur = Decimal("20.0000") + Decimal("0.0100") * (TODAY - date(2026, 11, 1)).days  # 20.3700
    result, published, rate = store.convert(Decimal(100), "EUR", "MDL")
    assert (result, published) == (Decimal("2037.00"), TODAY)
    result, _, rate = store.convert(Decimal(100), "eur", "usd")
    assert rate == (eur / Decimal("18.5862")).quantize(Decimal("0.000001"))
    assert result == (100 * eur / Decimal("18.5862")).quantize(Decimal("0.01"))
    assert store.convert(Decimal(1000), "RUB", "MDL")[0] == Decimal("234.50")  # nominal of 10 is respected
    with pytest.raises(BNMError, match="XYZ"):
        store.convert(Decimal(1), "XYZ", "MDL")


def test_history_and_change(store):
    points = store.history("EUR", date(2026, 12, 1), TODAY)
    assert [d for d, _ in points] == [date(2026, 12, d) for d in (1, 2, 3, 4, 7, 8)]
    change = store.change("EUR", 7)
    assert change["rate"] == "20.3700" and change["change"] == "+0.0700" and change["percent"].startswith("+")


def test_empty_store_explains_what_to_do(tmp_path):
    with pytest.raises(BNMError, match="sincronizarea"):
        Store(tmp_path / "empty.sqlite3").rates()


def test_web_api(store):
    client = TestClient(create_app(store))
    assert "Cursul oficial BNM" in client.get("/").text
    rates = client.get("/api/rates").json()
    assert rates["date"] == "2026-12-08" and rates["rates"][0]["code"] == "EUR"
    assert client.get("/api/rates", params={"day": "2026-12-06"}).json()["date"] == "2026-12-04"
    converted = client.get("/api/convert", params={"amount": "100", "from": "EUR", "to": "MDL"}).json()
    assert converted["result"] == "2037.00"
    assert client.get("/api/convert", params={"amount": "abc", "from": "EUR", "to": "MDL"}).status_code == 422
    assert client.get("/api/convert", params={"amount": "1", "from": "XYZ", "to": "MDL"}).status_code == 404
    history = client.get("/api/history/eur", params={"days": 7}).json()
    assert history["code"] == "EUR" and history["points"][-1] == {"date": "2026-12-08", "rate": "20.3700"}
    assert client.get("/api/history/xyz").status_code == 404
    assert [card["code"] for card in client.get("/api/summary").json()] == ["EUR", "USD"]


def test_cli(store, capsys):
    db = ["--db", str(store.db.execute("PRAGMA database_list").fetchone()[2])]
    assert main([*db, "convert", "100", "EUR", "MDL", "--date", "2026-12-06"]) == 0
    assert "100 EUR = 2033.00 MDL" in capsys.readouterr().out
    assert main([*db, "rates"]) == 0 and "Cursul BNM din 08.12.2026" in capsys.readouterr().out
    assert main([*db, "convert", "x", "EUR", "MDL"]) == 2
