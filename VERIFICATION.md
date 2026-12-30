# MarketSeriesAudit v0.1.0 verification

- Offline Python 3.12.16, local setuptools 84.2.1 and wheel 0.48.0.
- 36/36 source unittest checks passed, then wheel built with `pip wheel --no-deps --no-index --no-build-isolation`.
- Separate fresh virtual environment installed the actual wheel with `pip --python .venv-verified/bin/python install --no-index --no-deps`; module imported from that environment's site-packages. All 36/36 tests passed again.
- Installed `marketseriesaudit examples/synthetic-prices.csv --format json --as-of 2026-03-01` returned expected 1 (intentional data findings), 8 records, 4 distinct comparable groups, 3 findings. Machine output parsed; wheel includes MIT license and ZIP integrity validated.
- Tests include identity separation (all nine dimensions), price class/currency, numeric precision, zero, duplicate/conflict, invalid dates/periods, stale period, leap day, missing coverage, malformed CSV/header, terminal-control characters, bounded file and rows, and CLI exit codes.
- Wheel SHA256 `86c8fc6f2b3b3fa9405bc336d1704d13eb4bf27d38a276a67cf4bac10d5799ec`, size 11,384 bytes.
- GitHub Actions CI workflow configured for Python 3.10–3.13 on standard ubuntu-latest; only Python 3.12 tested locally. Hosted CI not executed, no package/repository publicly published in this work.
