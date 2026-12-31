"""Private pre-mapping ceilings. Never manufacture product attributes or prices."""
from collections import Counter, defaultdict
from audit import (EXPIRIES, TAILS, bucket, execution_date, strike_stats, upper, value)
from upi import candidate_label


def new_trade(r):
    return upper(r, 'action_type') == 'NEWT' and upper(r, 'event_type') == 'TRAD'


def usd_rates(r):
    return (upper(r, 'asset_class') in ('IR', 'RATES', 'INTEREST RATE', 'INTERESTRATE')
            and upper(r, 'notional_currency_leg_1') == 'USD'
            and upper(r, 'notional_currency_leg_2') in ('', 'USD'))


def ois_label(r):
    return (upper(r, 'upi_underlier_name') == 'NA/SWAP OIS USD'
            and upper(r, 'upi_fisn') in ('NA/O CALL EPN OIS USD', 'NA/O P EPN OIS USD'))


def summarize(groups):
    stats = [strike_stats(strikes) for strikes in groups.values()]
    return dict(groups=len(stats), messages=sum(x['candidate_messages'] for x in stats),
                singletons=sum(x['candidate_messages'] == 1 for x in stats),
                multi_strike_groups=sum(x['distinct_absolute_strikes'] >= 2 for x in stats),
                max_messages=max((x['candidate_messages'] for x in stats), default=0),
                max_strikes=max((x['distinct_absolute_strikes'] for x in stats), default=0),
                count_passes=sum(x['count_gate_pass'] for x in stats))


def screen_stage(records, selected, screen):
    # Include non-discovery labels: reviewed mappings can bypass candidate_label.
    populations = ('all_usd', 'discovery', 'ois_call_put')
    totals = {name: Counter() for name in populations}
    levels = ('all_tenors', 'broad', 'exact_dates', 'exact_upi')
    groups = {name: {level: defaultdict(list) for level in levels} for name in populations}
    labels = {}
    for r in records:
        key = upper(r, 'unique_product_identifier')
        if not key or not usd_rates(r):
            continue
        day = execution_date(value(r, 'execution_timestamp'))
        if day not in selected:
            continue
        reason, contract = screen(r, day)
        active = ['all_usd']
        if candidate_label(r):
            active.append('discovery')
        if ois_label(r):
            active.append('ois_call_put')
        for name in active:
            totals[name]['input'] += 1
            totals[name][reason] += 1
        if contract is None:
            continue
        strike, ex, mat = contract
        e = bucket((ex-day).days, EXPIRIES, 14)
        t = bucket((mat-ex).days, TAILS, 30)
        dates = (day.isoformat(), ex.isoformat(), mat.isoformat())
        for name in active:
            g = groups[name]
            g['all_tenors'][dates + (key,)].append(strike)
            if e and t:
                g['broad'][day.isoformat(), e, t].append(strike)
                g['exact_dates'][dates].append(strike)
                g['exact_upi'][dates + (key,)].append(strike)
                labels.setdefault(key, set()).add(value(r, 'upi_fisn'))
    result = {}
    for name, g in groups.items():
        result[name] = {'counts': dict(totals[name]),
                        **{level: summarize(group) for level, group in g.items()},
                        'cells': [dict(day=d, expiry=e, tail=t, **strike_stats(strikes))
                                  for (d, e, t), strikes in sorted(g['broad'].items())]}
    return result, groups['all_usd']['exact_upi'], labels


def rank_upis(frequency, discovered, labels, stages, mapping):
    """Rank repeat strike support first, keep raw frequency as a separate rank."""
    impact = defaultdict(Counter)
    for stage, groups in stages.items():
        for (*_, upi), strikes in groups.items():
            c = impact[upi]
            c[stage] += len(strikes)
            if stage == 'strict':
                c['groups'] += 1
                c['multi'] += int(len(set(strikes)) >= 2)
                c['max'] = max(c['max'], len(set(strikes)))
    keys = set(impact) | set(discovered)
    order = sorted(keys, key=lambda k: (-frequency[k], k))
    rows = []
    for rank, key in enumerate(order, 1):
        c = impact[key]
        rows.append(dict(upi=key, frequency_rank=rank, new_messages=frequency[key],
                         discovery_messages=discovered[key], before_grid=c['before'],
                         strict_grid=c['strict'], sensitivity_grid=c['sensitivity'],
                         exact_groups=c['groups'], multi_strike_groups=c['multi'],
                         max_exact_strikes=c['max'], labels=' | '.join(sorted(labels[key])),
                         review='entry_present' if key in mapping else 'lookup_required'))
    rows.sort(key=lambda r: (-r['multi_strike_groups'], -r['max_exact_strikes'],
                             -r['strict_grid'], -r['sensitivity_grid'], -r['before_grid'],
                             r['frequency_rank']))
    return [dict(priority=i, **r) for i, r in enumerate(rows, 1)]


def compare_support(records, snapshots, extra, selected, screen, queue, mapping):
    """Hold economic filters fixed. 'before' ignores links and can count invalid roots."""
    originals = [r for r in records if new_trade(r)]
    frequency = Counter(upper(r, 'unique_product_identifier') for r in originals
                        if usd_rates(r) and execution_date(value(r, 'execution_timestamp')) in selected)
    discovered, labels = Counter(), defaultdict(set)
    for row in queue:
        if row['upi']:
            discovered[row['upi']] += row['new_messages']
            labels[row['upi']].add(row['fisn'])
    stages, groups = {}, {}
    for stage, rows in [('before', originals), ('strict', snapshots),
                        ('sensitivity', snapshots + extra)]:
        stages[stage], groups[stage], observed = screen_stage(rows, selected, screen)
        for key, names in observed.items():
            labels[key].update(names)
    corrected = sum('original_execution_message_id' in r for r in extra)
    # A deliberately overinclusive check on any reconstruction selecting
    # whole observed records. This double counts lifecycle messages by design.
    envelope, _, _ = screen_stage(records, selected, screen)
    return {'all_actions_envelope': envelope,
            'scope': 'Unverified upper bounds only. No SOFR, style or delivery inference.',
            'additional_single_corrections': corrected,
            'additional_termination_roots': len(extra) - corrected,
            'strict_grid_groups': [
                dict(day=d, exercise=ex, maturity=mat, upi=upi, **strike_stats(values))
                for (d, ex, mat, upi), values in sorted(groups['strict'].items())],
            'stages': stages,
            'priority': rank_upis(frequency, discovered, labels, groups, mapping)}
