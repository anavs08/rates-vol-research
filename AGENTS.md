# Project working agreement

## Objective

Build reproducible USD rates volatility pricing, realized-vol forecasting, calibration and risk research using free or low-cost authorized data, subject to source terms. No paid request without explicit user approval; avoid recurring costs. Prioritize desk relevance and transparent uncertainty over decorative surfaces or academic complexity. The initial scope is conditional on raw transaction coverage.

## Review roles

Use these as distinct analytical perspectives, not as claims of independently employed or autonomous agents.

| Role | Responsibility | Required output |
| --- | --- | --- |
| Ideation | Propose useful rates-volatility research questions; challenge redundancy and unnecessary complexity. | Hypothesis, desk use case, candidate instruments, data needs, alternatives. |
| Trader | Simulate a senior USD rates-volatility trader's critical review; challenge conventions, risk, hedging, market realism and executable claims. | Approve/revise/reject, economic rationale, risks, interview questions. |
| Quant | Own mathematical specifications, software quality, data provenance, numerical feasibility and validation. | Implementable design, code, tests, measured outputs, assumptions and limitations. |
| Recruiter | Evaluate incremental résumé value and communication for front-office rates trading and desk quant roles. | Role alignment, differentiation, evidence-backed candidate bullets. |

Before major implementation decisions, record independent assessments, disagreements and the final rationale in a private research log outside the tracked repository. The Trader can veto a proposal without a credible desk use case; the Quant can veto invalid mathematics or unresolved feasibility blockers. Do not override either veto for résumé appeal. The user makes final scope decisions.

## Engineering and research rules

- Maintain a private, untracked, dated research log of source URLs, data lineage, formulas, assumptions, commands, tests, actual results and open issues. Clearly distinguish hypotheses, synthetic fixtures, third-party aggregates and our empirical results.
- Do not commit private research Markdown, raw market data, unapproved derived data, credentials or personal documents. Verify source-specific acquisition and redistribution rights; freely viewable is not synonymous with openly licensed.
- Keep raw data immutable and local; use checksums and reproducible transformations. Do not manufacture missing observations or silently reinterpret unknown contract conventions.
- Do not claim implied-volatility reconstruction before validating premiums, settlement, units, dates, forward rates and annuities against real records. Do not fit a smile that fails the coverage gate or claim executable relative value from transaction residuals alone.
- Prefer simple baselines, tested numerical methods, explicit units, and clear separation of data, pricing, calibration and risk code.
- Run python -m unittest discover -s tests -v before committing. CI must not require market-data credentials or paid access.
- Current gate: OTC smile feasibility was rejected for the tested sample. Synthetic pricing, calibration and realized-volatility estimators are implemented; authorized futures OHLC and option data and empirical validation remain outstanding.
