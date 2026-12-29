"""Phase 0: conservative, auditable screening of USD SOFR swaption reports.

A screen pass is a candidate for manual convention review, NOT a valid implied vol.
CSV, DTCC ZIP, or typed mirror Parquet. No trade-level exports by default.
"""
import argparse
import csv
import io
import json
import re
import zipfile
from collections import Counter, defaultdict
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from acquire import days, sha256, DEFAULT_START, DEFAULT_END

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = ('dissemination_identifier', 'original_dissemination_identifier',
            'action_type', 'event_type', 'execution_timestamp', 'asset_class',
            'product_name', 'notional_amount_leg_1', 'notional_currency_leg_1',
            'option_premium_amount', 'option_premium_currency', 'strike_price',
            'strike_price_notation', 'first_exercise_date', 'expiration_date',
            'maturity_date_of_the_underlier', 'option_type', 'option_style',
            'package_indicator', 'delivery_type')
DESCRIPTORS = ('product_name', 'upi_fisn', 'upi_underlier_name', 'underlier_id_leg_1',
               'underlier_id_leg_2', 'underlying_asset_name',
               'underlying_asset_subtype_or_underlying_contract_subtype_leg_1',
               'underlying_asset_subtype_or_underlying_contract_subtype_leg_2')
EXPIRIES = {'3M': 91, '6M': 183, '1Y': 365}
TAILS = {'2Y': 730, '5Y': 1826, '10Y': 3652}


def normalize(s):
    return re.sub(r'[^a-z0-9]+', '_', s.lower()).strip('_')


def value(row, key):
    x = row.get(key)
    return '' if x is None else str(x).strip()


def upper(row, key):
    return value(row, key).upper()


def number(x):
    try:
        d = Decimal(x.replace(',', '').strip())
        return d if d.is_finite() else None
    except (InvalidOperation, AttributeError):
        return None


def flag(x):
    return {'Y': True, 'TRUE': True, '1': True, 'N': False, 'FALSE': False, '0': False}.get(x.upper())


def parse_date(x):
    try:
        return date.fromisoformat(x)
    except ValueError:
        return None


def execution_date(x):
    try:
        t = datetime.fromisoformat(x.replace('Z', '+00:00'))
        if t.tzinfo is None:
            return None
        from datetime import timezone
        return t.astimezone(timezone.utc).date()
    except ValueError:
        return None


def rows(path):
    """Return normalized header plus records; preserve identifiers and decimals."""
    if path.suffix.lower() == '.parquet':
        import pyarrow.parquet as pq
        parquet = pq.ParquetFile(path)
        names = [normalize(n) for n in parquet.schema_arrow.names]
        if len(names) != len(set(names)):
            raise ValueError('Duplicate normalized headers')
        records = [{normalize(k): v for k, v in r.items()}
                   for batch in parquet.iter_batches(batch_size=10000) for r in batch.to_pylist()]
        return names, records
    def read(f):
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            raise ValueError('Missing CSV header')
        names = [normalize(n) for n in reader.fieldnames]
        if len(names) != len(set(names)):
            raise ValueError('Duplicate normalized headers')
        records = []
        for r in reader:
            if None in r or any(v is None for v in r.values()):
                raise ValueError('Malformed CSV row: wrong number of fields')
            records.append(dict(zip(names, r.values())))
        return names, records
    if path.suffix.lower() == '.zip':
        with zipfile.ZipFile(path) as z:
            names = [n for n in z.namelist() if n.lower().endswith('.csv')]
            if len(names) != 1:
                raise ValueError('Expected exactly one CSV in ZIP')
            with z.open(names[0]) as stream, io.TextIOWrapper(stream, encoding='utf-8-sig', newline='') as f:
                return read(f)
    with path.open(encoding='utf-8-sig', newline='') as f:
        return read(f)


def describes(r):
    return ' '.join(upper(r, k) for k in DESCRIPTORS)


def is_swaption(r):
    return bool(re.search(r'\bSWAPTION\b|\bSWAP\s+OPTION\b|\bSWAPTION[S]\b', describes(r)))


def is_unmapped_option_candidate(r):
    """Discover potentially missed options, not a positive swaption classification.

    Some public records carry only abbreviated UPI labels. Require a USD SOFR
    rates option with an apparent underlying maturity after exercise, but do not
    infer a vanilla swaption solely from these fields.
    """
    if is_swaption(r):
        return False
    if upper(r, 'asset_class') not in ('IR', 'RATES', 'INTEREST RATE', 'INTERESTRATE'):
        return False
    if upper(r, 'notional_currency_leg_1') != 'USD' or 'SOFR' not in describes(r):
        return False
    exercise = parse_date(value(r, 'first_exercise_date')) or parse_date(value(r, 'expiration_date'))
    maturity = parse_date(value(r, 'maturity_date_of_the_underlier'))
    return bool(exercise and maturity and maturity > exercise and
                (value(r, 'option_type') or value(r, 'option_style') or value(r, 'strike_price')))


def unmapped_product_groups(records, selected_days):
    """Private discovery profile; no transaction identifiers or prices are exported."""
    keys = ('unique_product_identifier', 'product_name', 'upi_fisn', 'upi_underlier_name')
    groups = Counter(tuple(value(r, key) for key in keys) for r in records
                     if execution_date(value(r, 'execution_timestamp')) in selected_days
                     and is_unmapped_option_candidate(r))
    return [{'classification': dict(zip(keys, group)), 'messages': n}
            for group, n in groups.most_common(50)]


def bucket(n, grid, tolerance):
    label, distance = min(((k, abs(v-n)) for k, v in grid.items()), key=lambda z: z[1])
    return label if distance <= tolerance else None


def lifecycle_index(records):
    ids = Counter(value(r, 'dissemination_identifier') for r in records)
    linked = {value(r, 'original_dissemination_identifier') for r in records} - {'', '0'}
    return ids, linked


def standalone_id(r, ids, linked):
    ident = value(r, 'dissemination_identifier')
    return bool(ident and ids[ident] == 1 and ident not in linked
                and value(r, 'original_dissemination_identifier') in ('', '0'))


def strike_stats(values):
    distinct = len(set(values))
    return {'candidate_messages': len(values), 'distinct_absolute_strikes': distinct,
            'strike_span_bp': float((max(values)-min(values))*10000) if values else None,
            'count_gate_pass': len(values) >= 8 and distinct >= 5}


def proxy_cell(key, observations):
    day, expiry, tail = key
    by_dates = defaultdict(list)
    by_upi = defaultdict(set)
    times = []
    for exercise, maturity, strike, stamp, upi in observations:
        by_dates[exercise, maturity].append(strike)
        if upi:
            by_upi[upi].add(strike)
        times.append(stamp)
    exact = [dict(exercise=ex.isoformat(), maturity=mat.isoformat(), **strike_stats(strikes))
             for (ex, mat), strikes in sorted(by_dates.items())]
    return dict(execution_date_utc=day.isoformat(), expiry=expiry, tail=tail,
                **strike_stats([o[2] for o in observations]), exact_dates=exact,
                distinct_upis=len(by_upi), max_strikes_per_upi=max(map(len, by_upi.values()), default=0),
                elapsed_seconds=(max(times)-min(times)).total_seconds() if times else None)


def ois_diagnostics(records, selected_days):
    """Measure observability only. Generic OIS labels cannot establish SOFR or delivery.

    Counts are cumulative within the funnel. All lifecycle links are checked
    across the full input, including actions outside the execution window.
    """
    ids, linked = lifecycle_index(records)
    cells = defaultdict(list)
    daily = {day: Counter() for day in sorted(selected_days)}
    blanks = Counter()
    fields = ('product_name', 'option_type', 'option_style', 'delivery_type',
              'maturity_date_of_the_underlier', 'unique_product_identifier')
    steps = ('ois_labels', 'new_trade', 'standalone_usd', 'call_or_put', 'non_package',
             'standard_terms', 'positive_uncapped', 'positive_usd_premium',
             'strike_and_dates', 'target_grid')
    for r in records:
        label = upper(r, 'upi_fisn')
        if label not in ('NA/O CALL EPN OIS USD', 'NA/O P EPN OIS USD', 'NA/O OPT EPN OIS USD'):
            continue
        if upper(r, 'upi_underlier_name') != 'NA/SWAP OIS USD' or upper(r, 'notional_currency_leg_1') != 'USD':
            continue
        day = execution_date(value(r, 'execution_timestamp'))
        if day not in daily or upper(r, 'asset_class') not in ('IR', 'RATES', 'INTEREST RATE', 'INTERESTRATE'):
            continue
        c = daily[day]
        c['ois_labels'] += 1
        if upper(r, 'action_type') != 'NEWT' or upper(r, 'event_type') != 'TRAD':
            continue
        c['new_trade'] += 1
        blanks.update(k for k in fields if not value(r, k))
        if not standalone_id(r, ids, linked) or upper(r, 'notional_currency_leg_2') not in ('', 'USD'):
            continue
        c['standalone_usd'] += 1
        if label == 'NA/O OPT EPN OIS USD':
            continue
        c['call_or_put'] += 1
        if flag(value(r, 'package_indicator')) is not False:
            continue
        c['non_package'] += 1
        if flag(value(r, 'non_standardized_term_indicator')) is not False:
            continue
        c['standard_terms'] += 1
        raw = value(r, 'notional_amount_leg_1')
        n = number(raw)
        if '+' in raw or flag(value(r, 'notional_amount_leg_1_capped')) is True or n is None or n <= 0:
            continue
        c['positive_uncapped'] += 1
        premium = number(value(r, 'option_premium_amount'))
        if premium is None or premium <= 0 or upper(r, 'option_premium_currency') != 'USD':
            continue
        c['positive_usd_premium'] += 1
        strike = screened_strike(r)
        dates = screened_dates(r, day)
        if strike is None or dates is None:
            continue
        c['strike_and_dates'] += 1
        exercise, maturity = dates
        expiry = bucket((exercise-day).days, EXPIRIES, 14)
        tail = bucket((maturity-exercise).days, TAILS, 30)
        if expiry and tail:
            c['target_grid'] += 1
            stamp = datetime.fromisoformat(value(r, 'execution_timestamp').replace('Z', '+00:00'))
            cells[day, expiry, tail].append((exercise, maturity, strike, stamp, value(r, 'unique_product_identifier')))
    coverage = [proxy_cell((day, e, t), cells[day, e, t]) for day in daily for e in EXPIRIES for t in TAILS]
    return {'scope': 'Unverified OIS labels only. No SOFR or settlement inference.',
            'funnel': {k: sum(c[k] for c in daily.values()) for k in steps},
            'daily': {d.isoformat(): {k: c[k] for k in steps} for d, c in daily.items()},
            'blank_fields_in_new_trade': {k: blanks[k] for k in fields},
            'proxy_count_gate_cells': sum(row['count_gate_pass'] for row in coverage),
            'exact_date_gate_groups': sum(x['count_gate_pass'] for row in coverage for x in row['exact_dates']),
            'coverage': coverage}


def screened_strike(r):
    strike = number(value(r, 'strike_price'))
    if (strike is not None and value(r, 'strike_price_notation') == '3'
            and Decimal('-0.10') <= strike <= Decimal('0.30')):
        # Absolute strike precision to 0.01bp (1e-6 rate), without moneyness inference.
        return strike.quantize(Decimal('0.000001'))
    return None


def screened_dates(r, day):
    exercise, expiry, maturity = (parse_date(value(r, k)) for k in
                                  ('first_exercise_date', 'expiration_date', 'maturity_date_of_the_underlier'))
    if exercise and maturity and exercise == expiry and day < exercise < maturity:
        return exercise, maturity
    return None


def audit(records, selected_days):
    ids, linked = lifecycle_index(records)
    counts, missing, products = Counter(), Counter(), Counter()
    cells = defaultdict(list)
    for r in records:
        counts['all_messages'] += 1
        if not is_swaption(r):
            if execution_date(value(r, 'execution_timestamp')) in selected_days and is_unmapped_option_candidate(r):
                counts['unmapped_option_like_messages'] += 1
            else:
                counts['not_identified_as_swaption'] += 1
            continue
        counts['identified_swaption_messages'] += 1
        products[upper(r, 'product_name') or '(missing)'] += 1
        for k in REQUIRED:
            if not value(r, k):
                missing[k] += 1
        def reject(reason):
            counts[reason] += 1
        if not standalone_id(r, ids, linked):
            reject('ambiguous_or_linked_lifecycle'); continue
        if upper(r, 'action_type') != 'NEWT' or upper(r, 'event_type') != 'TRAD':
            reject('not_new_trade'); continue
        day = execution_date(value(r, 'execution_timestamp'))
        if day not in selected_days:
            reject('execution_outside_window_or_invalid'); continue
        if upper(r, 'asset_class') not in ('IR', 'RATES', 'INTEREST RATE', 'INTERESTRATE'):
            reject('not_explicit_rates'); continue
        if upper(r, 'notional_currency_leg_1') != 'USD' or upper(r, 'notional_currency_leg_2') not in ('', 'USD'):
            reject('not_usd'); continue
        if 'SOFR' not in describes(r):
            reject('sofr_not_identified'); continue
        if re.search(r'TERM[\s_-]*SOFR|\bBASIS\b|CROSS[\s_-]*CURRENCY|\bCMS\b|SOFR[\s_-]*ICE[\s_-]*SWAP[\s_-]*RATE', describes(r)):
            reject('non_vanilla_underlier_candidate'); continue
        if upper(r, 'option_style') not in ('EURO', 'EUROPEAN'):
            reject('not_explicit_european'); continue
        if upper(r, 'delivery_type') not in ('PHYS', 'PHYSICAL'):
            reject('not_explicit_physical'); continue
        if upper(r, 'option_type') not in ('CALL', 'PUTO', 'PUT'):
            reject('not_single_payer_receiver'); continue
        if flag(value(r, 'package_indicator')) is not False:
            reject('package_or_unknown_package'); continue
        if flag(value(r, 'non_standardized_term_indicator')) is True:
            reject('nonstandard_terms'); continue
        notional_raw = value(r, 'notional_amount_leg_1')
        if '+' in notional_raw or flag(value(r, 'notional_amount_leg_1_capped')) is True:
            reject('capped_notional'); continue
        n, premium = (number(value(r,k)) for k in ('notional_amount_leg_1','option_premium_amount'))
        if n is None or n <= 0 or premium is None or premium <= 0 or upper(r, 'option_premium_currency') != 'USD':
            reject('invalid_usd_notional_or_premium'); continue
        strike = screened_strike(r)
        if strike is None:
            reject('strike_units_or_range_unconfirmed'); continue
        dates = screened_dates(r, day)
        if dates is None:
            reject('invalid_or_ambiguous_dates'); continue
        exercise, maturity = dates
        counts['screen_candidates'] += 1
        e = bucket((exercise-day).days, EXPIRIES, 14)
        tail = bucket((maturity-exercise).days, TAILS, 30)
        if e is None or tail is None:
            counts['screen_candidates_outside_target_buckets'] += 1
            continue
        counts['target_bucket_candidates'] += 1
        cells[(day.isoformat(),e,tail)].append(strike)
    coverage = []
    for day in sorted(selected_days):
        for e in EXPIRIES:
            for tail in TAILS:
                values = cells[(day.isoformat(), e, tail)]
                coverage.append({'execution_date_utc': day.isoformat(), 'expiry': e, 'tail': tail,
                                 **strike_stats(values)})
    return dict(counts), {k: missing[k] for k in REQUIRED}, dict(products.most_common(30)), coverage


def report_date_from_name(path):
    """Recognize only documented names so missing report dates cannot appear as zero trades."""
    match = re.fullmatch(r'CFTC_CUMULATIVE_RATES_(\d{4}_\d{2}_\d{2})\.(?:zip|csv)', path.name, re.I)
    if match:
        return parse_date(match.group(1).replace('_','-'))
    match = re.fullmatch(r'cftc_rates_(\d{4}-\d{2}-\d{2})\.parquet', path.name, re.I)
    return parse_date(match.group(1)) if match else None


def write_csv(path, records):
    if records:
        with path.open('w', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=list(records[0]))
            writer.writeheader(); writer.writerows(records)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--raw', type=Path, default=ROOT/'data/raw')
    p.add_argument('--out', type=Path, default=ROOT/'outputs/local')
    p.add_argument('--start', default=DEFAULT_START)
    p.add_argument('--end', default=DEFAULT_END)
    a = p.parse_args()
    selected = set(days(a.start, a.end))
    if not selected:
        p.error('No weekdays selected')
    paths = sorted(p for p in a.raw.glob('*') if p.suffix.lower() in ('.zip','.csv','.parquet'))
    a.out.mkdir(parents=True, exist_ok=True)
    out = a.out/'audit.json'
    coverage_path = a.out/'daily_bucket_coverage.csv'
    coverage_path.unlink(missing_ok=True)
    result = {'status':'blocked', 'execution_window_utc':[a.start,a.end], 'files':[], 'counts':None,
              'reason':None, 'market_data_validated':False}
    records = []
    if not paths:
        result['reason'] = 'No raw files available; counts are unknown, not zero.'
    else:
        report_dates = Counter(report_date_from_name(p) for p in paths)
        result['missing_report_dates'] = sorted(d.isoformat() for d in selected if d not in report_dates)
        result['duplicate_report_dates'] = sorted(d.isoformat() for d,n in report_dates.items() if d is not None and n>1)
        result['unrecognized_filenames'] = [p.name for p in paths if report_date_from_name(p) is None]
        for path in paths:
            detail = {'filename':path.name, 'sha256':sha256(path), 'report_date': str(report_date_from_name(path))}
            try:
                headers, part = rows(path)
                absent = sorted(set(REQUIRED)-set(headers))
                detail.update(rows=len(part), missing_required_columns=absent, status='schema_missing' if absent else 'read')
                if not absent:
                    records.extend(part)
            except Exception as e:
                detail.update(status='read_failed', error=f'{type(e).__name__}: {e}')
            result['files'].append(detail)
        if result['missing_report_dates'] or result['duplicate_report_dates'] or result['unrecognized_filenames']:
            result['reason'] = 'Missing, duplicate or unrecognized report dates; use exactly one source per report day. No partial audit.'
        elif any(d['status']!='read' for d in result['files']):
            result['reason'] = 'One or more files could not be read or are missing columns; refusing partial audit.'
        else:
            counts, missing, products, coverage = audit(records, selected)
            result.update(status='screen_complete', counts=counts, blank_fields_in_identified_swaption_messages=missing,
                          product_names=products, unmapped_option_like_product_groups=unmapped_product_groups(records, selected),
                          ois_proxy=ois_diagnostics(records, selected),
                          count_gate_cells=sum(r['count_gate_pass'] for r in coverage),
                          reason='Count screen only; coverage, product mapping, lifecycle, units and curve checks remain.')
            write_csv(coverage_path, coverage)
    out.write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps(result, indent=2))
    return int(result['status']=='blocked')


if __name__=='__main__':
    raise SystemExit(main())
