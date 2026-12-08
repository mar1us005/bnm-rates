"""Command line:
    bnm-rates sync --days 90
    bnm-rates rates [--date 2026-12-05]
    bnm-rates convert 100 EUR USD [--date 2026-12-05]
"""
from __future__ import annotations

import argparse
import sys
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .bnm import BNMError
from .store import Store


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Cursurile oficiale BNM: istoric, conversie, rapoarte.")
    parser.add_argument("--db", type=Path, default=Path("data/rates.sqlite3"))
    commands = parser.add_subparsers(dest="command", required=True)
    sync = commands.add_parser("sync", help="descarcă zilele lipsă de la BNM")
    sync.add_argument("--days", type=int, default=30)
    rates = commands.add_parser("rates", help="cursurile unei zile")
    rates.add_argument("--date", type=date.fromisoformat)
    convert = commands.add_parser("convert", help="convertește o sumă")
    convert.add_argument("amount")
    convert.add_argument("source")
    convert.add_argument("target")
    convert.add_argument("--date", type=date.fromisoformat)
    args = parser.parse_args(argv)

    store = Store(args.db)
    try:
        if args.command == "sync":
            print(f"Zile descărcate: {store.sync(args.days)}")
        elif args.command == "rates":
            published, items = store.rates(args.date)
            print(f"Cursul BNM din {published:%d.%m.%Y}")
            for rate in items:
                print(f"{rate.code:4} {rate.nominal:>4} = {rate.value:>10} MDL  {rate.name}")
        else:
            amount = Decimal(args.amount.replace(",", "."))
            result, published, rate = store.convert(amount, args.source, args.target, args.date)
            print(f"{amount} {args.source.upper()} = {result} {args.target.upper()}  (curs {rate}, BNM {published:%d.%m.%Y})")
    except InvalidOperation:
        print("Eroare: suma nu este un număr.", file=sys.stderr)
        return 2
    except BNMError as error:
        print(f"Eroare: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
