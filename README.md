# USD Rates Volatility Research

**OTC feasibility diagnostics, normal-rate pricing and volatility forecast research.**

Research question: can sparse, asynchronous public USD SOFR swaption transactions support a reliable estimate of normal-volatility smiles, rather than a dealer-quality cube or an executable trading signal?

## Status

- A five-report local OTC diagnostic was completed; comparable strike coverage did not support empirical smile calibration. No verified full OTC cube or historical trading result is claimed.
- Source rights and historical access are not established for listed options. Website-visible data must not be assumed licensed for software research.
- A separate synthetic numerical benchmark implements European Bachelier pricing, an additive American futures-option tree, and fixed-beta-zero normal SABR fitting. None of these tests uses exchange data.
- Four review roles are defined in [AGENTS.md](AGENTS.md). Detailed learning notes and working results are kept privately, outside the public repository.

## Reproduce

Python 3.10+; standard library for CSV/ZIP screening, optional PyArrow for Parquet.

```bash
python -m pip install -r requirements-quant.txt
python -m unittest discover -s tests -v
python src/acquire.py --source dtcc --dry-run
```

On a network-enabled machine, after reviewing source terms and confirming permitted access and use:

```bash
python -m pip install -r requirements.txt
python src/run_phase0.py --source mirror --confirm-permitted-use
```

Alternatively, obtain the official dated rates ZIPs from the [DTCC dashboard](https://pddata.dtcc.com/ppd/cftcdashboard) (CFTC → Cumulative Reports → Rates) to `data/raw/`. Keep one source per report date. The default sample is December 7–11, 2026 UTC; use `--start` and `--end` to change it. The weekday helper is not a holiday calendar.

For manually obtained reports, run `python src/run_phase0.py --skip-download`. The runner keeps its Markdown report, acquisition manifest, coverage statistics and logs in the ignored `outputs/local/` directory. The audit flags unmapped option-like product groups for manual review rather than guessing classifications. A screen pass is not a priced trade. Validate real reporting encodings, lifecycle events, contract conventions and curves before pricing. CI runs synthetic tests only; do not run market-data acquisition or publish its outputs through public Actions.

## Research roadmap

1. Acquire and validate public reports; measure same-day distinct-strike coverage.
2. Construct dated SOFR discount curves, swap forwards and annuities.
3. Invert Bachelier premiums and validate repricing, parity and sensitivities.
4. Fit supported SABR smiles against simpler baselines; quantify fit and parameter uncertainty.
5. Analyze relative value, smile risk and hedging limitations; do not infer executable mispricing from residuals alone.

## Data and licensing

This public repository excludes raw market data, personal documents, credentials and the locally transcribed third-party benchmark table. Freely accessible data is not necessarily openly licensed. No software license has been selected by the owner yet; publication does not imply a redistribution license for third-party data.

The project is research, not a production trading system. Keep detailed research notes and derived data privately; publish only appropriately licensed and validated research outputs.

## Phase 1: reference-data and lifecycle diagnostics

On a local machine with the previously acquired reports:

```bash
python src/phase1.py
```

This creates an ignored, blank review template at private/upi_review.csv and an ignored, prioritized UPI lookup queue under outputs/local/phase1/. Review each relevant option UPI and its underlying instrument via the [DSB registered-user service](https://www.anna-dsb.com/upi-/), under its terms. The crosswalk uses our local normalized fields, not the DSB native export schema. Use SWAPTION, FIXED_FLOAT_OIS, USD-SOFR-OIS, USD, PHYS, EURO and CALL or PUTO only when the option and underlier evidence explicitly support those canonical values. Preserve the source/evidence for both records and review date. Mark other reviewed products with their actual product classification; do not guess missing attributes.

Rerun the command after completing the local review template. Include later dated reports with --reports-through to examine subsequently disseminated lifecycle events. The diagnostic separates original trades, conservative retrospective correction snapshots and quarantined histories; it is not a live position ledger. See [CFTC Technical Specification v3.2, Appendix A and lifecycle examples](https://www.cftc.gov/media/8261/Part43_45TechnicalSpecification03012023CLEAN/download).

The exact-contract screen groups by UTC execution day, exact exercise and underlying maturity, reviewed option and underlying UPI and option type. These groups are only candidates for further convention review; no curve, forward, premium timing, same-schedule or calibration validation is implied. Do not publish mapping records, raw data or private outputs. The current implementation is a small-sample in-memory diagnostic, not a validated 60-session ingestion system.

## Numerical benchmarks (synthetic only)

```bash
python -m pip install -r requirements-quant.txt
python -m unittest discover -s tests -v
python src/synthetic_smile.py
```

The synthetic study compares five narrow strikes, five wider strikes and eleven wider strikes under seeded normal-vol quote perturbations. The normal SABR fit is an asymptotic European smile approximation, not a calibration to American option prices. Lattice pricing is a constant-normal-volatility benchmark for a premium-paid futures option; it does not implement American SABR exercise. All rates/vols in the pricing API are decimal units. Outputs are synthetic research diagnostics; no trading claims.

## Realized normal volatility and forecast benchmarks

The estimator library uses absolute implied-rate changes in basis points rather than log returns of the IMM index. It includes close-to-close sample variance, mean squared changes, Parkinson, Garman–Klass, Rogers–Satchell, Yang–Zhang, gap-adjusted Garman–Klass, sampled intraday realized variance and EWMA forecasts. The seeded additive-process simulation tests finite-sample accuracy under gaps and drift; it is not market evidence.

```bash
python src/synthetic_realized_vol.py
```

For authorized local OHLC data, provide a CSV with `contract,session_date,open,high,low,close` (unadjusted outright contract, IMM points), and an independently verified calendar CSV with `contract,session_date` covering each complete sample. Do not use a continuous rolled contract or a calendar inferred from potentially missing bars. Trade closes and settlements are distinct. The local runner rejects missing/extra sessions and duplicate contract/session rows; it does not verify vendor provenance, liquidity or that user-supplied IDs are individual contracts.

```bash
python src/run_realized_vol.py --bars private/futures_ohlc.csv --calendar private/sessions.csv --lookback 20 --horizon 5 --confirm-permitted-use
```

Default output is ignored under `outputs/local/`. Forecasts use trailing sessions and are evaluated on subsequent mean squared rate changes, with nonoverlapping target horizons by default. MSE and QLIKE are reported per contract, not treated as independent evidence across contracts. No licensed data, private notes or derived market results are published. Actual market forecasting, option/underlying alignment and hedged P&L remain outstanding. Budget target is zero recurring expenditure; no paid request without explicit approval.
