"""Local, explicitly reviewed UPI crosswalk; never infer SOFR from a FISN.

This is our normalized manual-review schema, NOT the provider's native export
format. A valid row documents review, not independent proof of authenticity.
"""
import csv
from collections import Counter
from pathlib import Path
from audit import upper, value, execution_date, parse_date, is_swaption, is_unmapped_option_candidate

FIELDS = ('upi', 'product', 'underlying_upi', 'underlying_product', 'reference_rate',
          'currency', 'settlement', 'style', 'option_type',
          'option_evidence', 'underlying_evidence', 'review_date')


def load_crosswalk(path):
    if not path.exists():
        return {}
    records = {}
    with path.open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        if tuple(reader.fieldnames or ()) != FIELDS:
            raise ValueError('Use the exact local UPI review template header')
        for row in reader:
            if None in row or any(v is None for v in row.values()):
                raise ValueError('Malformed UPI review row')
            row = {k: v.strip() for k, v in row.items()}
            key = row['upi'].upper()
            if not key or key in records:
                raise ValueError('Blank or duplicate UPI in reviewed crosswalk')
            if not row['product'] or not row['option_evidence'] or not parse_date(row['review_date']):
                raise ValueError('Every reviewed UPI needs product, evidence and review date')
            records[key] = row
    return records


def candidate_label(r):
    """Discovery only; include generic OIS labels even with blank product names."""
    generic = (upper(r, 'upi_underlier_name') == 'NA/SWAP OIS USD'
               and upper(r, 'upi_fisn').startswith('NA/O '))
    return (upper(r, 'notional_currency_leg_1') == 'USD'
            and upper(r, 'asset_class') in ('IR', 'RATES', 'INTEREST RATE', 'INTERESTRATE')
            and (generic or is_swaption(r) or is_unmapped_option_candidate(r)))


def lookup_queue(records, selected_days, mapping):
    counts = Counter()
    for r in records:
        if (upper(r, 'action_type') != 'NEWT' or upper(r, 'event_type') != 'TRAD'
                or execution_date(value(r, 'execution_timestamp')) not in selected_days
                or not candidate_label(r)):
            continue
        key = upper(r, 'unique_product_identifier')
        counts[(key, value(r, 'upi_fisn'), value(r, 'upi_underlier_name'))] += 1
    return [{'upi': key, 'fisn': fisn, 'underlier_label': underlier,
             'new_messages': count, 'review_status': ('missing_upi' if not key else
             'reviewed_entry_present' if key in mapping else 'lookup_required')}
            for (key, fisn, underlier), count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))]


def product_attributes(row, mapping):
    """Return explicit eligibility and normalized attributes; fail closed."""
    key = upper(row, 'unique_product_identifier')
    if not key or key not in mapping:
        return 'unmapped_upi', None
    m = mapping[key]
    if upper(m, 'product') != 'SWAPTION':
        return 'mapped_other_product', None
    required = dict(underlying_product='FIXED_FLOAT_OIS', reference_rate='USD-SOFR-OIS',
                    currency='USD', settlement='PHYS', style='EURO')
    if (any(upper(m, k) != v for k, v in required.items())
            or not value(m, 'underlying_upi') or upper(m, 'underlying_upi') == key
            or not value(m, 'underlying_evidence')
            or upper(m, 'option_type') not in ('CALL', 'PUTO')):
        return 'ineligible_or_incomplete_mapping', None
    # Explicit contradictory transaction attributes must not be overwritten.
    aliases = {'option_type': {'CALL': 'CALL', 'PUT': 'PUTO', 'PUTO': 'PUTO'},
               'option_style': {'EURO': 'EURO', 'EUROPEAN': 'EURO'},
               'delivery_type': {'PHYS': 'PHYS', 'PHYSICAL': 'PHYS'}}
    for field, mapped in [('option_type', 'option_type'), ('option_style', 'style'), ('delivery_type', 'settlement')]:
        raw = upper(row, field)
        if raw and aliases[field].get(raw) != upper(m, mapped):
            return 'mapping_transaction_conflict', None
    if (upper(row, 'notional_currency_leg_1') != 'USD'
            or upper(row, 'notional_currency_leg_2') not in ('', 'USD')):
        return 'mapping_transaction_conflict', None
    if upper(row, 'upi_fisn') in ('NA/O P EPN OIS USD', 'NA/O CALL EPN OIS USD'):
        expected = 'PUTO' if upper(row, 'upi_fisn') == 'NA/O P EPN OIS USD' else 'CALL'
        if expected != upper(m, 'option_type'):
            return 'mapping_transaction_conflict', None
    return 'mapped_vanilla_candidate', m
