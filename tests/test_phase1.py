"""Synthetic data only; do not use actual UPIs or transaction data."""
import csv
import tempfile
import unittest
from pathlib import Path

from test_phase0 import DAY, trade
from lifecycle import initial_executions
from phase1 import reassess
from upi import FIELDS, load_crosswalk, product_attributes


def row(i, **changes):
    fields = dict(unique_product_identifier='SYNTH-OPTION', product_name='',
                  upi_fisn='NA/O Call Epn OIS USD', upi_underlier_name='NA/Swap OIS USD',
                  non_standardized_term_indicator='FALSE', option_type='', option_style='',
                  delivery_type='', dissemination_timestamp='2026-12-07T15:05:00Z')
    fields.update(changes)
    return trade(i, **fields)


def mapping(**changes):
    attrs = dict(upi='SYNTH-OPTION', product='SWAPTION', underlying_upi='SYNTH-OIS',
                 underlying_product='FIXED_FLOAT_OIS', reference_rate='USD-SOFR-OIS',
                 currency='USD', settlement='PHYS', style='EURO', option_type='CALL',
                 option_evidence='synthetic test fixture', underlying_evidence='synthetic test fixture',
                 review_date='2026-12-28')
    attrs.update(changes)
    return {'SYNTH-OPTION': attrs}


def event(i, root, action, **changes):
    fields = dict(original_dissemination_identifier=str(root), action_type=action, event_type='',
                  dissemination_timestamp='2026-12-07T16:00:00Z')
    fields.update(changes)
    return row(i, **fields)


class Phase1(unittest.TestCase):
    def test_missing_mapping_discovery(self):
        result = reassess([row(i) for i in range(1, 9)], {DAY}, {})
        self.assertEqual(result['lookup_queue'][0]['new_messages'], 8)
        self.assertEqual(result['counts']['unmapped_upi'], 8)
        self.assertEqual(result['exact_count_gate_groups'], 0)

    def test_generic_ois_mapping_not_enough(self):
        for bad in [dict(reference_rate='OIS'), dict(settlement='CASH'),
                    dict(underlying_evidence=''), dict(underlying_product='BASIS_OIS')]:
            self.assertEqual(product_attributes(row(1), mapping(**bad))[0],
                             'ineligible_or_incomplete_mapping')

    def test_mapping_conflict(self):
        self.assertEqual(product_attributes(row(1, delivery_type='CASH'), mapping())[0],
                         'mapping_transaction_conflict')
        self.assertEqual(product_attributes(row(1), mapping(option_type='PUTO'))[0],
                         'mapping_transaction_conflict')

    def test_crosswalk_duplicate_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)/'review.csv'
            with p.open('w', newline='') as f:
                writer = csv.DictWriter(f, fieldnames=FIELDS); writer.writeheader()
                writer.writerow(mapping()['SYNTH-OPTION'])
                writer.writerow(mapping()['SYNTH-OPTION'])
            with self.assertRaises(ValueError):
                load_crosswalk(p)

    def test_same_contract_gate_not_pricing_ready(self):
        result = reassess([row(i, strike=str(.03 + .005*(i%5))) for i in range(1,9)], {DAY}, mapping())
        self.assertEqual(result['exact_count_gate_groups'], 1)
        self.assertFalse(result['pricing_ready'])

    def test_date_split(self):
        records = [row(i, strike=str(.03 + .001*i)) for i in range(1,5)]
        records += [row(i, strike='.04', maturity_date_of_the_underlier='2037-12-08') for i in range(5,9)]
        result = reassess(records, {DAY}, mapping())
        self.assertEqual(result['occupied_broad_cells'], 1)
        self.assertEqual(result['exact_group_count'], 2)
        self.assertEqual(result['exact_count_gate_groups'], 0)

    def test_option_upi_split(self):
        records = [row(i, strike=str(.03 + .001*i)) for i in range(1,5)]
        records += [row(i, strike=str(.03 + .001*i), unique_product_identifier='SYNTH-OTHER') for i in range(5,9)]
        m = mapping()
        m['SYNTH-OTHER'] = dict(m['SYNTH-OPTION'], upi='SYNTH-OTHER', underlying_upi='SYNTH-OIS2')
        result = reassess(records,{DAY},m)
        self.assertEqual(result['exact_group_count'],2)
        self.assertEqual(result['exact_count_gate_groups'],0)

    def test_correction_snapshot_not_double_counted(self):
        rows, counts = initial_executions([event(2,1,'CORR',strike_price='.055'), row(1)])
        self.assertEqual(counts['corrected_initial_execution'],1)
        self.assertEqual(rows[0]['strike_price'],'.055')
        self.assertEqual(rows[0]['original_execution_message_id'],'1')

    def test_amendment_then_correction_quarantined(self):
        rows, counts = initial_executions([row(1),event(2,1,'MODI'),event(3,1,'CORR',
                                           dissemination_timestamp='2026-12-08T17:00:00Z')])
        self.assertFalse(rows)
        self.assertEqual(counts['amended_history_quarantined'],1)

    def test_error_and_missing_root(self):
        rows, counts = initial_executions([row(1), event(2,1,'EROR'), event(3,99,'CORR')])
        self.assertFalse(rows)
        self.assertEqual(counts['error_or_revive_quarantined'],1)
        self.assertEqual(counts['ambiguous_or_orphan_component'],1)

    def test_termination_does_not_overwrite_original(self):
        rows, counts = initial_executions([row(1),event(2,1,'TERM',strike_price='.06')])
        self.assertEqual(rows[0]['strike_price'],'0.045')
        self.assertEqual(counts['original_later_terminated'],1)

    def test_incomplete_or_unordered_correction(self):
        rows, counts = initial_executions([row(1),event(2,1,'CORR',option_premium_amount='')])
        self.assertFalse(rows)
        self.assertEqual(counts['incomplete_or_conflicting_correction'],1)
        rows, counts = initial_executions([row(1),event(2,1,'CORR',dissemination_timestamp='')])
        self.assertFalse(rows)
        self.assertEqual(counts['ambiguous_dissemination_order'],1)

    def test_duplicate_or_indirect_link(self):
        rows, counts = initial_executions([row(1),row(1), event(2,1,'CORR')])
        self.assertFalse(rows)
        self.assertEqual(counts['ambiguous_or_orphan_component'],1)
        rows, counts = initial_executions([row(1), event(2,1,'CORR'),event(3,2,'CORR')])
        self.assertFalse(rows)
        self.assertEqual(counts['indirect_or_conflicting_links'],1)
