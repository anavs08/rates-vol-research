"""Analyze manually transcribed, attributed public aggregates; no raw records."""
import csv
import json
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    with (ROOT/'data/benchmark/observatory_2026-12-07_11.csv').open() as f:
        data = list(csv.DictReader(f))
    volkey = 'swaption_1y10y_normal_bp_sqrt_year'
    vols = [(r['date'], Decimal(r[volkey])) for r in data if r[volkey]]
    changes = {}
    for key in ('swap_2y_pct','swap_5y_pct','swap_10y_pct','swap_30y_pct'):
        changes[key] = float((Decimal(data[-1][key])-Decimal(data[0][key]))*100)
    rate_moves = []
    for before, after in zip(data, data[1:]):
        rate_moves.append({'date':after['date'], 'spot_10y_swap_change_bp':float((Decimal(after['swap_10y_pct'])-Decimal(before['swap_10y_pct']))*100)})
    out = {'source':'https://irates.today/week/2026-12-11.html', 'source_type':'third_party_derived_aggregates',
           'window':[data[0]['date'],data[-1]['date']], 'sessions':len(data),
           '1y10y_vol_observation_count':len(vols), 'coverage_fraction':len(vols)/len(data),
           'observations_bp_per_sqrt_year':[{'date':d,'vol':float(v)} for d,v in vols],
           'missing_vol_dates':[r['date'] for r in data if not r[volkey]],
           'first_to_last_observed_vol_change_bp':float(vols[-1][1]-vols[0][1]),
           'monday_to_friday_spot_swap_rate_changes_bp':changes, 'spot_10y_daily_rate_moves':rate_moves,
           'interpretation':'Sparse aggregate observations motivate a coverage gate. Neither this table nor its missingness measures raw strike-level liquidity. Spot 10Y is not the 1Y-forward 10Y swap rate.'}
    path = ROOT/'outputs/benchmark_analysis.json'
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(out, indent=2)+'\n')
    print(json.dumps(out, indent=2))


if __name__=='__main__':
    main()
