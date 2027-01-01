# MarketSeriesAudit

**A small, offline integrity guard for commodity and other local measurement time series.** Market analysts can validate a CSV before drawing conclusions, without accidentally treating wheat flour as wheat grain, retail and wholesale prices as interchangeable, or combining kg, bags and tonnes.

No runtime dependencies, no network, no account and no external data required. Python 3.10+.

## Install and try

```sh
python -m pip install .
marketseriesaudit examples/synthetic-prices.csv --as-of 2026-03-01
marketseriesaudit examples/synthetic-prices.csv --format json --as-of 2026-03-01 > report.json
```

The sample contains **fictional data**, including intentional gaps and conflicting prices, so exits 1. Exit 0 = no findings; 1 = audit completed with warnings/errors; 2 = usage/schema/file failure. JSON report goes to stdout (fatal input errors also JSON when requested). Text goes to stdout except fatal input errors on stderr. No file modification. The tool is also executable with `python -m marketseriesaudit`.

Library:

```python
from datetime import date
from marketseriesaudit import AuditError, audit_csv
report = audit_csv('examples/synthetic-prices.csv', as_of=date(2026, 3, 1), max_age_periods=3)
```

## Input contract (UTF-8 CSV, optionally BOM)

Required exactly once, order may vary. `note` is optional. Unknown headers are rejected so a provider cannot silently introduce a missing identity dimension.

| Field | Example | Meaning |
|---|---|---|
| `country` | AF | uppercase two-letter country code (format only, user maps actual geography) |
| `market_id` | KABUL-MARKET-01 | unique market/area identifier within country; not display name or national estimate |
| `commodity` | wheat | explicit commodity identifier |
| `subtype` | flour-high-grade | distinct subtype, use explicit stable value, never guess |
| `unit` | kg | exact source unit/package, e.g. `50kg-bag` is not `kg` |
| `currency` | AFN | uppercase three-letter code for prices; `NONE` for non-price measures |
| `grain` | monthly | daily/monthly/annual; no aggregation or resampling |
| `measure` | retail_price | retail_price / wholesale_price / farmgate_price for price series; other explicit non-price kinds require `NONE` |
| `source` | provider-A | stable source/version identifier appropriate to comparisons (token, not arbitrary URL) |
| `date` | 2026-02 | daily YYYY-MM-DD, monthly YYYY-MM, annual YYYY; future periods rejected |
| `value` | 31.25 | plain bounded decimal; no commas, exponents, NaN or infinity; negative prices invalid |

Identity tokens must be ASCII letters/numbers plus `_.:/ -` (160-character maximum, no leading/trailing whitespace); source IDs can be short stable tokens. Exact case sensitive matching means lowercase `wheat` and `Wheat` are intentionally distinct. Country/currency format checks do not independently verify ISO membership. Input file limit 16 MiB, 50,000 data records, at most 64 columns. Local regular files only. Source ID is part of identity: two different providers or versions never silently mix. Ensure upstream source IDs are stable and uniquely describe compatible collection methodology. Missing subtype or price type is not guessed. Unknown generic `price` is rejected: choose explicit price class.

## What is audited

- Exact group keys include all nine identity dimensions. No currency or package conversion, fuzzy matching, country joins or market aggregation.
- Identical numeric duplicate periods count once and warn, including textual forms `10` vs `10.00`. Conflicting values for a period cause the **entire series** statistics to be withheld: no arbitrary canonical price, averaging or skipping conflict to fabricate a clean trend. Missing/invalid value or date similarly quarantines statistics. A malformed row with a valid exact identity also quarantines only that series, and its valid-dated period is unusable even if another row reports a value. Malformed rows without a valid identity are global findings; no series is guessed.
- Date holes are counted within earliest/latest valid-dated source observations; invalid or conflicting periods are unusable. Report up to ten missing-period examples, explicit expected/usable counts, ratio, and age. No invented records or interpolation. An entirely absent series cannot be detected without a supplied manifest; leading/trailing missing periods beyond observed window are not inferred. Age is measured in the declared grain from `--as-of` (UTC today by default), with configurable `--max-age-periods` (default 3). Monthly/annual age uses calendar period difference, not elapsed days.
- Clean series with sparse calendar gaps may have descriptive statistics on *observed* comparable values; report warns and includes coverage. Exact decimal min/max, first/last and absolute endpoint change. Percent change only for positive first and nonnegative last, to six decimal places; no change with fewer than two distinct usable periods, and undefined zero/negative baseline yields null. No interpolation, annualization or forecast. Numeric JSON fields use decimal strings to avoid binary float rounding. Duplicate rows never inflate coverage.
- Output contains explicit row-level and series-level findings; deliberate fail-closed schema/size/date/identity validation. Unknown optional `note` is not used in any result. No copy of arbitrary notes in output.

## Use responsibly

This tool checks comparability and structure of source-provided data, not its truth. A plausible or valid numeric report is not evidence of source license, accurate geography, authenticity, official status, retail demand, customer count, inventory, shortage, food security or forecast; those need independent authoritative evidence. Don't combine incompatible sources just to fill gaps. Keep original source provenance, timestamps, units, quality flags, and licensing in your source workflow. Public/data sharing rights remain with their respective owners. No third-party data is included.

## Development

```sh
python -m pip install -e .
python -m unittest discover -s tests -v
python -m pip wheel --no-deps . -w dist
```

MIT licensed; see CONTRIBUTING.md and SECURITY.md. GitHub Actions runs tests on supported Python versions. The current release has no hosted runtime or network calls.
