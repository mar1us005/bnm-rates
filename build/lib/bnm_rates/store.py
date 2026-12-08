"""Rate history in SQLite, plus the calculations built on it."""
from __future__ import annotations

import sqlite3
import threading
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import httpx

from .bnm import BNMError, Rate, fetch

BASE = "MDL"


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.lock = threading.Lock()
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS rates (
                day TEXT NOT NULL, code TEXT NOT NULL, name TEXT NOT NULL, nominal INTEGER NOT NULL, value TEXT NOT NULL,
                PRIMARY KEY (day, code));
            CREATE TABLE IF NOT EXISTS fetched (requested TEXT PRIMARY KEY, published TEXT NOT NULL);
        """)

    # --- loading ---------------------------------------------------------------------------------------------------

    def sync(self, days: int = 30, today: date | None = None, client: httpx.Client | None = None) -> int:
        """Download the days that are not stored yet. Returns how many days were downloaded."""
        today = today or date.today()
        downloaded = 0
        for offset in range(days):
            day = today - timedelta(days=offset)
            if self._known(day) and day != today:
                continue
            published, rates = fetch(day, client)
            self.save(day, published, rates)
            downloaded += 1
        return downloaded

    def save(self, requested: date, published: date, rates: list[Rate]) -> None:
        with self.lock, self.db:
            self.db.executemany(
                "INSERT OR REPLACE INTO rates VALUES (?, ?, ?, ?, ?)",
                [(published.isoformat(), r.code, r.name, r.nominal, str(r.value)) for r in rates])
            self.db.execute("INSERT OR REPLACE INTO fetched VALUES (?, ?)", (requested.isoformat(), published.isoformat()))

    def _known(self, day: date) -> bool:
        return self.db.execute("SELECT 1 FROM fetched WHERE requested=?", (day.isoformat(),)).fetchone() is not None

    # --- reading ---------------------------------------------------------------------------------------------------

    def rates(self, day: date | None = None) -> tuple[date, list[Rate]]:
        """Rates valid on `day`: the last publication on or before it (weekends use Friday's rates)."""
        query = "SELECT MAX(day) FROM rates" + (" WHERE day <= ?" if day else "")
        found = self.db.execute(query, (day.isoformat(),) if day else ()).fetchone()[0]
        if not found:
            raise BNMError("Nu există cursuri salvate pentru această dată. Rulează întâi sincronizarea.")
        rows = self.db.execute("SELECT code, name, nominal, value FROM rates WHERE day=? ORDER BY code", (found,)).fetchall()
        return date.fromisoformat(found), [Rate(c, n, nom, Decimal(v)) for c, n, nom, v in rows]

    def history(self, code: str, start: date, end: date) -> list[tuple[date, Decimal]]:
        rows = self.db.execute(
            "SELECT day, value, nominal FROM rates WHERE code=? AND day BETWEEN ? AND ? ORDER BY day",
            (code.upper(), start.isoformat(), end.isoformat())).fetchall()
        return [(date.fromisoformat(d), Decimal(v) / n) for d, v, n in rows]

    def convert(self, amount: Decimal, source: str, target: str, day: date | None = None) -> tuple[Decimal, date, Decimal]:
        """Converted amount (rounded to 2 decimals), the rate date used, and the exchange rate source→target."""
        published, rates = self.rates(day)
        per_unit = {rate.code: rate.per_unit for rate in rates} | {BASE: Decimal(1)}
        source, target = source.upper(), target.upper()
        for code in (source, target):
            if code not in per_unit:
                raise BNMError(f"Valuta {code} nu există în cursul BNM din {published:%d.%m.%Y}.")
        rate = per_unit[source] / per_unit[target]
        converted = (amount * rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        return converted, published, rate.quantize(Decimal("0.000001"))

    def change(self, code: str, days: int, day: date | None = None) -> dict:
        """Current rate per unit and its change over `days`, for the dashboard cards."""
        published, _ = self.rates(day)
        series = self.history(code, published - timedelta(days=days), published)
        if not series:
            raise BNMError(f"Nu există istoric pentru {code}.")
        first, last = series[0][1], series[-1][1]
        return {"code": code.upper(), "date": published.isoformat(), "rate": f"{last:.4f}",
                "change": f"{last - first:+.4f}", "percent": f"{(last - first) / first * 100:+.2f}"}
