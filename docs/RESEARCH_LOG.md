# Research log — USD swaption volatility reconstruction

## 2026-12-28 — Phase 0: decision and feasibility

### Committee rationale

Objective: build a rates-volatility trading portfolio project using freely accessible data, with no Bloomberg or proprietary datasets. Prefer a defensible desk use case over model complexity. The simulated four-role committee compared listed SOFR options, OTC swaptions, FOMC event volatility, portfolio hedging and implied-versus-realized volatility. OTC swaptions were provisionally selected because the ability to reconstruct a sparse smile from imperfect public transactions is a more interesting research question than fitting an existing surface. Listed SOFR options remain a fallback, subject to historical data and terms. No independent autonomous agents or actual trader endorsements are claimed.

- Ideation: examine reliability of reconstruction, not just SABR fitting.
- Trader: rich/cheap residuals may reflect time mismatch, package trades or conventions, not an executable dislocation.
- Quant: verify report schema, event lifecycle, premiums, strikes, forward swap rates and annuity before calibration; no artificial fill.
- Recruiter: demonstrate nonlinear rates pricing, risk, model validation and communication using evidence-backed project results.

### Public sources and data lineage

- DTCC public dissemination dashboard: https://pddata.dtcc.com/ppd/cftcdashboard
- Candidate historical mirror: https://huggingface.co/datasets/trader298/dtcc-sdr
- Reference implementation (not imported into this repository): https://github.com/yieldcurvemonkey/Curvy-CUSIPs
- SOFR fixings: https://www.newyorkfed.org/markets/reference-rates/sofr
- Candidate Eris curve source: https://files.erisfutures.com/ftp/ — previously identified anonymous service retirement around January 1, 2027; verify replacement availability and rights before reliance.
- Third-party aggregate benchmark: https://irates.today/week/2026-12-11.html; methodology and terms at https://irates.today/about.html
- Listed options fallback: https://www.cmegroup.com/market-data/daily-bulletin.html

Free access is not equivalent to an open license. No source-specific redistribution rights have been established for publication of raw market data. The project will not publish raw reports, credentials or personal documents. In this public repository the transcribed benchmark table and derived benchmark JSON are also excluded pending rights review.

### Actual acquisition result

Sample: five weekdays, December 7–11, 2026 UTC. All five mirror download attempts failed due to temporary DNS name resolution errors. The raw audit could not proceed. Count of downloaded reports: 0/5. Number of usable trades and strikes: **unknown**, not zero. We have identified candidate URLs and report fields, not validated live archive bytes or a complete schema. A separate small analysis of published aggregate estimates motivated a coverage gate; these estimates are not our reconstructed implied vols and missingness is not a measure of raw transaction liquidity. The full local research log and benchmark remain separate; this public log preserves rationale and methodology without distributing the dataset.

### Implementation and working

Acquisition resolves dated URLs, requires an explicit permitted-use confirmation before downloads, writes temporary .part files, checks ZIP CRC/single CSV or Parquet magic bytes, atomically renames and records bytes and SHA-256. The Parquet check is superficial until fully read. The weekday helper is not a holiday calendar. Download or report failures must produce nonzero exit status.

The conservative audit normalizes headers, preserves identifiers without lossy float casts, reads ZIP/CSV or optional PyArrow Parquet, records hashes and missing fields, and blocks missing/duplicate/unrecognized report dates. It reports aggregate counts only. It is not a production lifecycle resolver.

Candidate screen:
1. Identify swaption and SOFR underlier heuristically; validate product classifications against actual data and reporting specifications.
2. Keep unique unlinked NEWT/TRAD messages. Exclude duplicates and ambiguous linked records; corrections outside loaded reports are not captured.
3. Require UTC execution in sample, USD rates instruments, and exclude identified term SOFR, cross-currency and basis candidates.
4. Require explicit European style, physical delivery, single payer/receiver type, negative package indicator and no known nonstandard terms. Missing term flags do not establish vanilla terms.
5. Require positive USD premium and notional; exclude visibly capped notional. Verify units, premium allocation, premium date and rounding.
6. Require a supported decimal strike notation and sensible range; first exercise equals expiry and precedes underlying maturity. Confirm the swap effective date, codes and schedules before pricing.

Screen nine provisional buckets: 3M, 6M and 1Y expiries by 2Y, 5Y and 10Y tails. Snap execution-to-exercise and exercise-to-maturity days with tolerances of 14 and 30 days respectively. Count absolute strikes on a 0.01 bp grid, not moneyness. Proposed minimum count gate: at least eight candidate messages and five distinct strikes in the same UTC execution day and bucket. This is a screening heuristic, not a market standard or sufficient for calibration. Need forward-relative strike support on both sides and repeated coverage; extend to around 60 sessions if the first five files pass schema checks. No cross-day pooling without an explicit dynamic model. Report dates and execution dates differ; expand ingestion for late reports/corrections before historical inference.

### Mathematical next stage (not yet implemented)

For a simplified single-curve, physically settled European SOFR swaption, with D(t) the discount factor:

    A = sum_i accrual_i * D(payment_i)
    F = [D(swap_start) - D(swap_end)] / A

The telescoping identity assumes simplified single-curve cashflows without payment-lag adjustments. Actual schedules, day count, holidays, payment lag, settlement and collateral conventions matter. A spot 10Y par swap rate is not the 1Y-forward 10Y rate. Discount deferred cash premiums to the valuation date.

For notional N, option expiry T in years, strike K, sign w = +1 payer / -1 receiver, normal volatility sigma_N in decimal rate per sqrt-year, and standard normal CDF/PDF Phi/phi:

    d = w*(F-K)/(sigma_N*sqrt(T))
    PV = N*A*[w*(F-K)*Phi(d) + sigma_N*sqrt(T)*phi(d)]

At zero vol use N*A*max(w*(F-K), 0). Reject below-intrinsic premiums; flag near-intrinsic inversion with negligible vega. Use bracketed root finding and reprice the premium; verify payer/receiver parity and curve sensitivity. Display vol in bp/sqrt-year = 10,000*sigma_N. Never infer point-in-time trading results from end-of-day curves.

SABR: initially consider normal beta=0 and fit alpha, rho and nu only on supported slices. Compare flat and simpler smile baselines; test parameter identifiability, holdout errors, bootstrap uncertainty and static strike monotonicity/convexity of option prices for a common underlying. Do not assume calendar arbitrage across distinct forwards. Residuals are diagnostics, not executable trades; any trading claims require price timestamps, bid/ask or a defensible cost model, hedge rules and out-of-sample evaluation.

### Tests and gates

Previous local run: 9 synthetic tests passed. They test date/URL naming, ZIP read and large identifiers, invalid ZIP, strike counts, capped/package/cash exclusions, linked lifecycle, unknown conventions, and no cross-date smile pooling. They do not validate actual raw data, Parquet reads, curve construction or SABR.

| Gate | Acceptance | Status |
| --- | --- | --- |
| Access | Five intact reports with SHA-256 | Blocked, 0/5 |
| Schema | Validate encodings, lifecycle, dates and instrument type | Unverified |
| Curves | Dated SOFR curve, actual schedules, forward/annuity validation | Unverified |
| Pricing | Repricing, parity and stress tests | Not implemented |
| Coverage | Repeated within-day support, at least 5 distinct strikes and 8 usable observations initially, both sides of forward | Not measured |
| Calibration | Stable fit and credible holdout diagnostics vs baseline | Not implemented |

Decision: provisional go for Phase 0 only. If smiles are too sparse, consider a time-varying ATM matrix or a few defensible slices. If curve reconstruction cannot be supported, reconsider listed SOFR options.

## GitHub publication

Only publish to anavs08/rates-vol-research. The public repository starts with the README and Phase 0 code. Preserve the original local bundle separately; this public version is a sanitized source snapshot rather than an upload of its original Git history. The research log has been condensed to omit the third-party table and personal details. No software license selected without owner approval. CI should run synthetic tests on Python 3.10 and 3.12 without fetching market data.
