"""Local realized-vol diagnostics on permitted normalized futures OHLC CSVs.

No market-data API access. Use one unadjusted outright contract per series.
The independently supplied expected-session list must cover each contract's
sample, including the leading close and evaluation horizon. No missing sessions
are silently bridged. All outputs default to an ignored local folder.
"""
import argparse
import csv
import json
import os
from collections import defaultdict
from datetime import date
from pathlib import Path

from realized_vol import rate_bars, forecast_rows, score_forecasts, annual_normal_vol

ROOT = Path(__file__).resolve().parents[1]


def read_contracts(path, required):
    groups=defaultdict(dict)
    with path.open(newline='',encoding='utf-8-sig') as f:
        reader=csv.DictReader(f)
        if not set(required)<=set(reader.fieldnames or ()):
            raise ValueError('Missing CSV fields: '+','.join(required))
        for row in reader:
            contract=row['contract'].strip()
            day=date.fromisoformat(row['session_date'])
            if not contract or day in groups[contract]:
                raise ValueError('Blank contract or duplicate contract/session')
            groups[contract][day]=row
    if not groups:
        raise ValueError('Empty input CSV')
    return groups


def run(bars_path, calendar_path, units='imm', lookback=20,horizon=5, sessions_per_year=252):
    bars=read_contracts(bars_path,('contract','session_date','open','high','low','close'))
    calendar=read_contracts(calendar_path,('contract','session_date'))
    if set(bars)!=set(calendar):
        raise ValueError('Contract identifiers do not match calendar')
    result={}
    for contract,group in sorted(bars.items()):
        if set(group)!=set(calendar[contract]):
            raise ValueError(f'Missing or unexpected session for {contract}; no bridging')
        days=sorted(group)
        data=[[float(group[d][col]) for col in ('open','high','low','close')] for d in days]
        b=rate_bars(data,units)
        rows=forecast_rows(b,lookback,horizon)
        for row in rows:
            for key in ('origin','target_start','target_end'):
                row[key+'_session']=days[row[key]].isoformat()
            row['forecast_annual_vol_bp']={k:annual_normal_vol(v,sessions_per_year)
                                          for k,v in row['forecasts'].items()}
        result[contract]={'sessions':len(days),'scores':score_forecasts(rows),'rows':rows}
    return {'scope':'user_supplied_ohlc_unverified_provenance', 'input_units':units,
            'lookback_sessions':lookback,'horizon_sessions':horizon,
            'sessions_per_year':sessions_per_year,'variance_units':'bp^2/session',
            'target':'future mean squared close-to-close rate changes',
            'contracts':result}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--bars',type=Path,required=True)
    p.add_argument('--calendar',type=Path,required=True)
    p.add_argument('--units',choices=['imm','rate_bp'],default='imm')
    p.add_argument('--lookback',type=int,default=20)
    p.add_argument('--horizon',type=int,default=5)
    p.add_argument('--sessions-per-year',type=float,default=252)
    p.add_argument('--out',type=Path,default=ROOT/'outputs/local/realized_vol.json')
    p.add_argument('--confirm-permitted-use',action='store_true')
    a=p.parse_args()
    if os.environ.get('GITHUB_ACTIONS')=='true' or not a.confirm_permitted_use:
        p.error('Use permitted data locally only; confirm applicable rights first.')
    result=run(a.bars,a.calendar,a.units,a.lookback,a.horizon,a.sessions_per_year)
    a.out.parent.mkdir(parents=True,exist_ok=True)
    a.out.write_text(json.dumps(result,indent=2,allow_nan=False)+'\n',encoding='utf-8')
    print('Private output:',a.out)


if __name__=='__main__':
    main()
