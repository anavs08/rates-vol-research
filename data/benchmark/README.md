# Local benchmark inputs

The public repository intentionally does not distribute the manually transcribed benchmark dataset. If permitted, supply a local CSV named observatory_2026-12-07_11.csv based on the Open-Sourced Rates Observatory's published week table (https://irates.today/week/2026-12-11.html). Review the source terms (https://irates.today/about.html) first.

Required header: date,swap_2y_pct,swap_5y_pct,swap_10y_pct,swap_30y_pct,swaption_1y10y_normal_bp_sqrt_year

Use chronological daily rows; blank volatility cells mean unavailable, not zero. At least two observed volatility points are required by the current benchmark script. Run python src/benchmark.py only after providing the permitted input. The generated benchmark_analysis.json is ignored by Git. These are third-party derived estimates, not our own empirical results or a complete discount curve.
