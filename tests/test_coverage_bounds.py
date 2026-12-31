"""Synthetic evidence for the pre-mapping bound and lifecycle comparison."""
import unittest

from test_phase1 import DAY, event, mapping, row
from phase1 import reassess


def support(records):
    return reassess(records, {DAY}, {})['unverified_support']


class CoverageBounds(unittest.TestCase):
    def test_priority_counts_strikes_within_dates_not_across(self):
        active = [row(i, unique_product_identifier='BUSY') for i in range(1, 9)]
        active.append(row(9, unique_product_identifier='BUSY', strike='.035',
                          maturity_date_of_the_underlier='2037-12-08'))
        repeated = [row(10), row(11, strike='.035')]
        result = support(active + repeated)
        high, low = result['priority']
        self.assertEqual((high['frequency_rank'], high['multi_strike_groups']), (2, 1))
        self.assertEqual((low['frequency_rank'], low['multi_strike_groups']), (1, 0))
        self.assertEqual(result['priority'], support(list(reversed(active + repeated)))['priority'])

    def test_broad_pass_does_not_enter_confirmed_coverage(self):
        records = [row(i, strike=str(.01 * i), unique_product_identifier='OPT' + str(i % 2))
                   for i in range(1, 9)]
        r = reassess(records, {DAY}, {})
        self.assertFalse(r['coverage'])
        stage = r['unverified_support']['stages']['strict']['ois_call_put']
        self.assertEqual(stage['broad']['count_passes'], 1)
        self.assertEqual(stage['exact_upi']['count_passes'], 0)
        self.assertFalse(r['pricing_ready'])

    def test_review_can_bypass_short_name_discovery(self):
        records = [row(i, upi_fisn='OTHER', upi_underlier_name='', strike=str(.01 * i))
                   for i in range(1, 9)]
        r = reassess(records, {DAY}, mapping())
        self.assertEqual(r['exact_count_gate_groups'], 1)
        self.assertFalse(r['lookup_queue'])
        bounds = r['unverified_support']
        self.assertEqual(bounds['stages']['strict']['all_usd']['exact_upi']['count_passes'], 1)
        self.assertEqual(bounds['stages']['strict']['discovery']['exact_upi']['messages'], 0)
        self.assertEqual(bounds['priority'][0]['discovery_messages'], 0)
        self.assertEqual(bounds['stages'], support(records)['stages'])

    def test_missing_times_link_only_stress_is_separate(self):
        records = [row(1, dissemination_timestamp=''), row(2, dissemination_timestamp=''),
                   event(3, 1, 'CORR', strike='.035', dissemination_timestamp=''),
                   event(4, 2, 'TERM', strike='.060', dissemination_timestamp='')]
        r = support(records)
        self.assertEqual(r['additional_single_corrections'], 1)
        self.assertEqual(r['additional_termination_roots'], 1)
        self.assertEqual(r['stages']['before']['all_usd']['exact_upi']['max_strikes'], 1)
        self.assertEqual(r['stages']['strict']['all_usd']['exact_upi']['messages'], 0)
        s = r['stages']['sensitivity']['all_usd']
        self.assertEqual(s['exact_upi']['messages'], 2)
        self.assertEqual(s['cells'][0]['strike_span_bp'], 100)
        self.assertEqual(r['all_actions_envelope']['all_usd']['exact_upi']['messages'], 4)

    def test_multiple_mixed_invalid_or_incomplete_events_stay_out(self):
        root = row(1, dissemination_timestamp='')
        corr = event(2, 1, 'CORR', dissemination_timestamp='')
        for events in ([corr, event(3, 1, 'CORR', dissemination_timestamp='')],
                       [corr, event(3, 1, 'TERM', dissemination_timestamp='')],
                       [dict(corr, option_premium_amount='')],
                       [dict(corr, dissemination_timestamp='bad')],
                       [event(2, 1, 'TERM')], [dict(corr, action_type='EROR')]):
            with self.subTest(events=events):
                r = support([root] + events)
                self.assertEqual(r['stages']['sensitivity']['all_usd']['exact_upi']['messages'], 0)

    def test_correction_replaces_upi_in_priority(self):
        r = support([row(1), event(2, 1, 'CORR', unique_product_identifier='CORRECTED')])
        first, second = r['priority']
        self.assertEqual((first['upi'], first['new_messages'], first['strict_grid']),
                         ('CORRECTED', 0, 1))
        self.assertEqual(second['strict_grid'], 0)
        self.assertEqual(len(r['strict_grid_groups']), 1)

    def test_identical_economic_and_window_exclusions(self):
        records = [row(1), row(2, package_indicator='Y'), row(3, other_payment_type='OTHER'),
                   row(4, notional_currency_leg_2='GBP'), row(5, unique_product_identifier=''),
                   row(6, execution_timestamp='2026-12-08T12:00:00Z')]
        r = support(records)
        for stage in r['stages'].values():
            self.assertEqual(stage['all_usd']['exact_upi']['messages'], 1)
        self.assertEqual(r['all_actions_envelope']['all_usd']['exact_upi']['messages'], 1)
