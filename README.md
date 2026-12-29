# USD Swaption Volatility Reconstruction

**Phase 0 — empirical feasibility before SABR calibration.**

Research question: can sparse, asynchronous public USD SOFR swaption transactions support a reliable estimate of normal-volatility smiles, rather than a dealer-quality cube or an executable trading signal?

## Status (2026-12-28)

- Public data sources and archive naming identified; archive downloads failed in the local research environment.
- Actual raw-data audit: **blocked**, zero reports retrieved; usable trade counts remain unknown.
- Initial acquisition and screening utilities and synthetic tests are prepared. No empirical implied-volatility inversion, SABR calibration or trading result is claimed.
- See [research log](docs/RESEARCH_LOG.md) for methodology, decisions and limitations and [AGENTS.md](AGENTS.md) for the four research review roles.

## Reproduce

Python 3.10+; standard library for CSV/ZIP screening, optional PyArrow for Parquet.

```bash
python -m unittest discover -s tests -v
python src/acquire.py --source dtcc --dry-run
```

On a network-enabled machine, after reviewing source terms and confirming permitted access and use:

```bash
python -m pip install -r requirements.txt
python src/acquire.py --source mirror --confirm-permitted-use
python src/audit.py
```

Alternatively, obtain the official dated rates ZIPs from the [DTCC dashboard](https://pddata.dtcc.com/ppd/cftcdashboard) (CFTC → Cumulative Reports → Rates) to `data/raw/`. Keep one source per report date. The default sample is December 7–11, 2026 UTC; use `--start` and `--end` to change it. The weekday helper is not a holiday calendar.

The acquisition manifest records URLs, success/failure, byte counts and SHA-256 hashes. The audit writes local coverage statistics. The screen requires validation against actual reporting encodings, lifecycle events, contract conventions and curves before pricing.

## Research roadmap

1. Acquire and validate public reports; measure same-day distinct-strike coverage.
2. Construct dated SOFR discount curves, swap forwards and annuities.
3. Invert Bachelier premiums and validate repricing, parity and sensitivities.
4. Fit supported SABR smiles against simpler baselines; quantify fit and parameter uncertainty.
5. Analyze relative value, smile risk and hedging limitations; do not infer executable mispricing from residuals alone.

## Data and licensing

This public repository excludes raw market data, personal documents, credentials and the locally transcribed third-party benchmark table. Freely accessible data is not necessarily openly licensed. No software license has been selected by the owner yet; publication does not imply a redistribution license for third-party data.

The project is research, not a production trading system. Record actual results, assumptions and design changes in the research log.
