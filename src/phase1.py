"""Private Phase 1 report: UPI review queue, lifecycle and exact-contract coverage.

No provider credentials or remote calls. Inputs and outputs stay untracked.
Coverage remains a diagnostic; no curve, premium timing or pricing validation.
"""
import argparse
import csv
import json
import os
import re
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

from acquire import ROOT, DEFAULT_START, DEFAULT_END, days, sha256
from audit import (REQUIRED, DESCRIPTORS, EXPIRIES, TAILS, bucket, flag, number, value, upper,
                   describes, execution_date, report_date_from_name, rows, screened_dates,
                   screened_strike, strike_stats, write_csv)
from coverage_bounds import compare_support
from lifecycle import initial_executions
from upi import FIELDS, candidate_label, load_crosswalk, lookup_queue, product_attributes

EXTRA = ('unique_product_identifier', 'dissemination_timestamp', 'upi_fisn',
         'upi_underlier_name', 'notional_currency_leg_2', 'non_standardized_term_indicator',
         'notional_amount_leg_1_capped', 'other_payment_amount', 'other_payment_type')
PROJECTED = set(REQUIRED + DESCRIPTORS + EXTRA)
REQUIRED_HEADERS = set(REQUIRED + ('unique_product_identifier', 'upi_fisn',
                                   'upi_underlier_name', 'non_standardized_term_indicator'))


def economic_screen(r, day):
    if re.search(r'TERM[\s_-]*SOFR|\bBASIS\b|CROSS[\s_-]*CURRENCY|\bCMS\b|SOFR[\s_-]*ICE[\s_-]*SWAP[\s_-]*RATE', describes(r)):
        return 'conflicting_nonvanilla_descriptor', None
    if flag(value(r, 'package_indicator')) is not False:
        return 'package_or_unknown', None
    if flag(value(r, 'non_standardized_term_indicator')) is not False:
        return 'nonstandard_or_unknown', None
    n = value(r, 'notional_amount_leg_1')
    notional, premium = number(n), number(value(r, 'option_premium_amount'))
    if '+' in n or flag(value(r, 'notional_amount_leg_1_capped')) is True:
        return 'capped_notional', None
    if notional is None or notional <= 0 or premium is None or premium <= 0 or upper(r, 'option_premium_currency') != 'USD':
        return 'invalid_premium_or_notional', None
    # Exclude explicit other-payment economics; unknown payment fields remain a pricing blocker.
    extra = value(r, 'other_payment_amount')
    if (extra and number(extra) != Decimal(0)) or value(r, 'other_payment_type'):
        return 'other_payment_requires_review', None
    strike, dates = screened_strike(r), screened_dates(r, day)
    if strike is None or dates is None:
        return 'invalid_strike_or_dates', None
    return 'candidate', (strike, *dates)


def reassess(records, selected_days, mapping):
    queue = lookup_queue(records, selected_days, mapping)
    extra = []
    snapshots, lifecycle = initial_executions(records, link_only=extra)
    bounds = compare_support(records, snapshots, extra, selected_days, economic_screen, queue, mapping)
    counts, cells = Counter(), defaultdict(list)
    for r in snapshots:
        day = execution_date(value(r, 'execution_timestamp'))
        if day not in selected_days:
            continue
        key = upper(r, 'unique_product_identifier')
        if not candidate_label(r) and key not in mapping:
            continue
        if upper(r, 'asset_class') not in ('IR', 'RATES', 'INTEREST RATE', 'INTERESTRATE'):
            continue
        counts['initial_option_like_snapshots'] += 1
        reason, mapped = product_attributes(r, mapping)
        counts[reason] += 1
        if mapped is None:
            continue
        reason, contract = economic_screen(r, day)
        counts[reason] += 1
        if contract is None:
            continue
        strike, ex, mat = contract
        e = bucket((ex-day).days, EXPIRIES, 14)
        t = bucket((mat-ex).days, TAILS, 30)
        if e is None or t is None:
            counts['outside_target_grid'] += 1
            continue
        counts['target_grid'] += 1
        # Same day, exact dates, same reviewed option and underlying UPI.
        # Do NOT pool payer/receiver, differing underliers or different maturities.
        cells[(day.isoformat(), e, t, ex.isoformat(), mat.isoformat(),
               key, upper(mapped, 'underlying_upi'), upper(mapped, 'option_type'))].append(strike)
    labels = ('execution_date_utc', 'expiry_bucket', 'tail_bucket', 'exercise_date',
              'underlying_maturity', 'option_upi', 'underlying_upi', 'option_type')
    coverage = [dict(zip(labels, key), **strike_stats(strikes))
                for key, strikes in sorted(cells.items())]
    return {'counts': dict(counts), 'lifecycle_all_rates_messages': lifecycle,
            'lookup_queue': queue, 'unverified_support': bounds, 'exact_group_count': len(coverage),
            'exact_count_gate_groups': sum(row['count_gate_pass'] for row in coverage),
            'occupied_broad_cells': len({(row['execution_date_utc'],row['expiry_bucket'],row['tail_bucket']) for row in coverage}),
            'coverage': coverage, 'pricing_ready': False,
            'scope': 'Retrospective mapped candidates only. Exact dates and UPI do not prove equal swap start, schedules, forward, annuity or executable quotes.'}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--start', default=DEFAULT_START)
    p.add_argument('--end', default=DEFAULT_END)
    p.add_argument('--reports-through', help='Include later report dates to capture linked corrections')
    p.add_argument('--raw', type=Path, default=ROOT/'data/raw')
    p.add_argument('--mapping', type=Path, default=ROOT/'private/upi_review.csv')
    p.add_argument('--out', type=Path, default=ROOT/'outputs/local/phase1')
    a = p.parse_args()
    if os.environ.get('GITHUB_ACTIONS') == 'true':
        p.error('Real-data Phase 1 work must be private/local.')
    selected = set(days(a.start,a.end))
    report_days = set(days(a.start,a.reports_through or a.end))
    if not selected or not selected <= report_days:
        p.error('Report window must include the execution window')
    a.out.mkdir(parents=True, exist_ok=True)
    report = a.out/'phase1.json'
    for path in (report, a.out/'upi_lookup_queue.csv', a.out/'upi_priority.csv',
                 a.out/'exact_contract_coverage.csv'):
        path.unlink(missing_ok=True)
    # A blank review template is safe; never replace a completed crosswalk.
    if not a.mapping.exists():
        a.mapping.parent.mkdir(parents=True, exist_ok=True)
        with a.mapping.open('x', newline='', encoding='utf-8') as f:
            csv.writer(f).writerow(FIELDS)
    result = {'status':'blocked', 'pricing_ready':False, 'files':[], 'counts':None}
    try:
        mapping = load_crosswalk(a.mapping)
        files = defaultdict(list)
        for path in a.raw.glob('*'):
            if path.suffix.lower() not in ('.zip','.csv','.parquet'):
                continue
            day = report_date_from_name(path)
            if day is None:
                raise ValueError('Unrecognized raw report filename')
            if day in report_days:
                files[day].append(path)
        if any(len(files[d]) != 1 for d in report_days):
            raise ValueError('Exactly one report required for each requested weekday; holidays are not yet modeled')
        records = []
        for d in sorted(report_days):
            path, = files[d]
            header, part = rows(path)
            missing = sorted(REQUIRED_HEADERS-set(header))
            if missing:
                raise ValueError(f'Missing required headers: {missing}')
            result['files'].append({'date':d.isoformat(),'filename':path.name,'sha256':sha256(path),'messages':len(part),
                                    'dissemination_timestamp_header_present':'dissemination_timestamp' in header})
            records.extend({k:v for k,v in row.items() if k in PROJECTED and v not in (None,'')} for row in part)
            del part
        result.update(reassess(records, selected, mapping))
        result.update(status='diagnostic_complete' if mapping else 'mapping_required',
                      report_window=[a.start,a.reports_through or a.end],
                      execution_window=[a.start,a.end], reviewed_mapping_rows=len(mapping),
                      mapping_sha256=sha256(a.mapping))
        write_csv(a.out/'upi_lookup_queue.csv', result['lookup_queue'])
        write_csv(a.out/'upi_priority.csv', result['unverified_support']['priority'])
        write_csv(a.out/'exact_contract_coverage.csv', result['coverage'])
    except (ValueError, OSError, ImportError, csv.Error) as error:
        result.update(reason=str(error))
    report.write_text(json.dumps(result, indent=2)+'\n', encoding='utf-8')
    print(f"Phase 1 status: {result['status']}; private outputs: {a.out}")
    return int(result['status'] != 'diagnostic_complete')


if __name__ == '__main__':
    raise SystemExit(main())
