"""Web app: today's rates, a currency converter and history charts."""
from __future__ import annotations

import os
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse

from .bnm import BNMError
from .store import Store

STATIC = Path(__file__).parent / "static"


def create_app(store: Store | None = None) -> FastAPI:
    app = FastAPI(title="BNM Rates", version="1.0.0")
    app.state.store = store or Store(Path(os.environ.get("BNM_RATES_DB", "data/rates.sqlite3")))

    def guard(call):
        try:
            return call()
        except BNMError as error:
            raise HTTPException(404, str(error)) from error

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC / "index.html")

    @app.get("/api/rates")
    def rates(day: date | None = None) -> dict:
        published, items = guard(lambda: app.state.store.rates(day))
        return {"date": published.isoformat(), "rates": [
            {"code": r.code, "name": r.name, "nominal": r.nominal, "value": str(r.value), "per_unit": f"{r.per_unit:.4f}"}
            for r in items]}

    @app.get("/api/history/{code}")
    def history(code: str, days: int = Query(90, ge=2, le=3650)) -> dict:
        end = guard(lambda: app.state.store.rates())[0]
        points = app.state.store.history(code, end - timedelta(days=days), end)
        if not points:
            raise HTTPException(404, f"Nu există istoric pentru {code.upper()}.")
        return {"code": code.upper(), "points": [{"date": d.isoformat(), "rate": f"{v:.4f}"} for d, v in points]}

    @app.get("/api/convert")
    def convert(amount: str, source: str = Query(alias="from"), target: str = Query(alias="to"), day: date | None = None) -> dict:
        try:
            value = Decimal(amount.replace(",", "."))
        except InvalidOperation as error:
            raise HTTPException(422, "Suma nu este un număr.") from error
        result, published, rate = guard(lambda: app.state.store.convert(value, source, target, day))
        return {"amount": str(value), "from": source.upper(), "to": target.upper(), "result": str(result),
                "rate": str(rate), "date": published.isoformat()}

    @app.get("/api/summary")
    def summary(codes: str = "EUR,USD,RON,UAH", days: int = 30) -> list[dict]:
        items = []
        for code in filter(None, (c.strip() for c in codes.split(","))):
            try:
                items.append(app.state.store.change(code, days))
            except BNMError:
                continue
        return items

    @app.post("/api/sync")
    def sync(days: int = Query(30, ge=1, le=400)) -> dict:
        return {"downloaded": guard(lambda: app.state.store.sync(days))}

    return app


app = create_app()
