# BNM Rates: cursurile oficiale BNM, cu istoric, convertor și grafice

Descarcă zilnic cursul oficial publicat de Banca Națională a Moldovei, îl păstrează în SQLite și îl pune la dispoziție
prin API, linie de comandă și o pagină cu grafice. Merge oricând un program are nevoie de cursul unei zile:
facturi în valută, rapoarte, conversii.

**Stack:** Python 3.11+ · FastAPI · httpx · SQLite · defusedxml · Chart.js · pytest · GitHub Actions

## Ce face

- **Sincronizare:** descarcă doar zilele care lipsesc din istoric. Ziua de azi se reîmprospătează mereu.
- **Cursul unei zile:** în weekend și în zilele de sărbătoare se aplică ultimul curs publicat, ca în practica
  contabilă.
- **Conversie între oricare două valute,** prin MDL. Ține cont de nominal: 10 RUB, 100 JPY și altele.
- **Istoric și evoluție:** cursul pe o perioadă, cu variația în lei și în procente.
- **Pagină web** cu cardurile valutelor principale, convertor, grafic și tabelul complet.

Calculele se fac cu `Decimal`, nu cu `float`, ca sumele să nu piardă bani din cauza rotunjirilor.

## Pornire

```bash
python -m venv .venv && source .venv/bin/activate   # pe Windows: .venv\Scripts\activate
pip install -e ".[dev]"
bnm-rates sync --days 90                    # istoricul pe ultimele 90 de zile
uvicorn bnm_rates.app:app --reload          # http://127.0.0.1:8000
```

### Din linia de comandă

```bash
bnm-rates rates                             # cursul de azi
bnm-rates rates --date 2026-12-06           # duminică → cursul de vineri
bnm-rates convert 100 EUR USD
bnm-rates convert 1500 MDL EUR --date 2026-11-30
```

### API

| Metodă | Adresă | Exemplu |
|---|---|---|
| `GET` | `/api/rates?day=` | toate cursurile unei zile |
| `GET` | `/api/convert?amount=&from=&to=&day=` | `?amount=100&from=EUR&to=USD` |
| `GET` | `/api/history/{cod}?days=` | `/api/history/EUR?days=365` |
| `GET` | `/api/summary?codes=&days=` | cursul și variația pentru carduri |
| `POST` | `/api/sync?days=` | descarcă zilele lipsă |

Documentația interactivă e la `/docs`.

## Pornire cu Docker

```bash
docker compose up --build
```

Aplicația pornește pe http://localhost:8000. Imaginea rulează cu un utilizator fără drepturi de administrator și are verificare de sănătate (healthcheck). Baza cu cursurile se păstrează în volumul `data`, deci istoricul rămâne după repornire.

## Structura

```text
src/bnm_rates/
  bnm.py      descărcarea și citirea XML-ului BNM (cu protecție la XML periculos)
  store.py    istoricul în SQLite, cursul valabil, conversia, variația
  app.py      API-ul și pagina web
  cli.py      linia de comandă
tests/        14 teste, cu un server BNM simulat: XML, erori, weekend, nominal, conversii, API, CLI
```

## Teste

```bash
pytest -q
ruff check src tests
```

Testele nu se conectează la BNM: un server simulat întoarce XML în formatul real, inclusiv cursul de vineri pentru
zilele de weekend.

---

**English:** Downloads the National Bank of Moldova's official daily rates (XML), stores the history in SQLite and
serves it through a FastAPI API, a CLI and a Chart.js dashboard: rate on any date (weekends use the last published
rate), Decimal-exact conversion between any two currencies (respecting nominals), history and change. 14 tests
against a simulated BNM server, CI with GitHub Actions.

Autor: **Dicusară Marius** · Licență: [MIT](LICENSE)
