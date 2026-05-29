# Index ↔ Stock ↔ ETF hierarchy: how it actually works, and where to get it

## The short answer to "is there one document with the hierarchy?"

No single authoritative file gives you a clean tree of *index → stocks → ETFs*,
because **the relationship is not a tree — it's a many-to-many graph.** A single
stock (say `AAPL`) is simultaneously:

- **listed on** exactly one exchange (Nasdaq) — this is the only true single-parent relationship,
- **a constituent of** several *indices* (S&P 500 `^GSPC`, Nasdaq-100 `^NDX`, Nasdaq Composite `^IXIC`, Dow `^DJI`),
- **held by** dozens of *ETFs* (`QQQ`, `SPY`, `VTI`, `XLK`, …) at different weights,
- **classified into** a sector/industry (GICS: Information Technology → Tech Hardware).

So `SOXQ` and `AAPL` are not "under Nasdaq" in the same sense. `AAPL` is a stock
*listed on* Nasdaq; `SOXQ` is an ETF *listed on* Nasdaq (Cboe/Nasdaq) that *holds*
semiconductor stocks. They share a listing venue, not a parent-child membership.

The practical model is three separate relationships, each with its own source:

| Relationship | Cardinality | Cleanest source |
|---|---|---|
| Security → Exchange (listed on) | many-to-one | Nasdaq Trader Symbol Directory |
| Index → Constituent stocks | many-to-many | Index provider / Wikipedia |
| ETF → Holdings | many-to-many (with weights) | ETF issuer holdings file / SEC N-PORT |
| Stock → Sector/Industry | many-to-one | GICS (S&P/MSCI) |

This project models all four: the first via `raw.symbols.exchange`, and the
membership relationships via the `index_membership` seed (extensible to ETF
holdings and GICS).

---

## Where to get each piece (free first, then paid)

### 1. Security → Exchange (the full universe)
- **Nasdaq Trader Symbol Directory** — the canonical, nightly-updated list of every
  US-listed security and whether it's an ETF:
  - `https://www.nasdaqtrader.com/dynamic/symdir/nasdaqlisted.txt`
  - `https://www.nasdaqtrader.com/dynamic/symdir/otherlisted.txt` (NYSE/AMEX/Arca/…)
  - This is exactly what `ingest/symbols.py` consumes.

### 2. Index → Constituents
- **Dow 30** — only 30 names; Wikipedia and slickcharts.com track changes promptly.
- **S&P 500** — Wikipedia "List of S&P 500 companies" (scrapeable table); the
  *official, licensed* source is S&P Dow Jones Indices.
- **Nasdaq-100** — Wikipedia "Nasdaq-100", or Nasdaq's own index pages.
- **Nasdaq Composite** — ~3,000+ names = essentially all Nasdaq-listed common stocks,
  so you can derive it from the symbol directory (`exchange = 'Nasdaq'`).
- Note: full real-time constituents + weights for S&P/Dow are **licensed data**;
  the free sources are accurate for membership but lag slightly on weights.

### 3. ETF → Holdings (with weights)
- **Issuer holdings files** (free, authoritative, updated daily):
  - iShares (BlackRock): per-ETF holdings CSV on each fund page.
  - Invesco (QQQ, SOXQ): holdings CSV/XLS on each fund page.
  - State Street (SPY, sector SPDRs): holdings on each fund page.
- **SEC EDGAR N-PORT / N-PORT-P** filings: regulatory, structured holdings for any fund.

### 4. Stock → Sector/Industry
- **GICS** (Global Industry Classification Standard, S&P + MSCI) is the market standard.
- Free approximations: Financial Modeling Prep, Finnhub, yfinance's `.info` sector field.

### Convenience APIs (combine several of the above)
- **Financial Modeling Prep** — `/sp500_constituent`, `/nasdaq_constituent`, `/dowjones_constituent`, ETF holdings endpoints (free tier + paid).
- **Polygon.io**, **Tiingo**, **EOD Historical Data** — reference + fundamentals incl. index/ETF membership (paid).

---

## How this project stores the hierarchy

`raw.index_membership` (and the version-controlled dbt seed
`seeds/index_membership.csv`) is a tidy edge list:

```
parent_symbol | parent_type | member_symbol | weight | as_of_date
^GSPC         | INDEX       | AAPL          | 0.065  | 2026-05-01
QQQ           | ETF         | AAPL          | 0.085  | 2026-05-01
SOXQ          | ETF         | NVDA          | 0.1038 | 2026-05-01
```

This edge-list shape is deliberate: it represents the many-to-many graph
directly, supports weights and `as_of_date` history, and lets the
`mart_index_vs_constituents` model compare a parent's return against the
(weighted) average return of its members. To go from the curated seed to the
*full* membership, point an extension at the issuer holdings files / FMP
endpoints above and append rows with the same schema.

> The weights shipped in the seed are **illustrative snapshots** (top holdings,
> approximate, dated 2026-05-01). Replace them with issuer/SEC data for
> production-grade tracking-error analysis.
