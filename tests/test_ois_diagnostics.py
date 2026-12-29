"""Synthetic OIS labels test observability without asserting product identity."""
import unittest
from datetime import timedelta

from test_phase0 import DAY, trade
from audit import audit, ois_diagnostics


def labelled(i, **changes):
    fields = dict(product_name='', upi_underlier_name='NA/Swap OIS USD',
                  upi_fisn='NA/O Call Epn OIS USD', unique_product_identifier='TEST',
                  option_type='', option_style='', delivery_type='',
                  non_standardized_term_indicator='FALSE')
    fields.update(changes)
    return trade(i, **fields)


class OISDiagnostic(unittest.TestCase):
    def test_proxy_cannot_promote_a_strict_pass(self):
        rows = [labelled(i, strike=str(.01 + .001*i)) for i in range(1, 9)]
        strict, _, _, cells = audit(rows, {DAY})
        self.assertEqual(strict.get('screen_candidates', 0), 0)
        self.assertFalse(any(r['count_gate_pass'] for r in cells))
        proxy = ois_diagnostics(rows, {DAY})
        self.assertEqual(proxy['blank_fields_in_new_trade']['delivery_type'], 8)
        self.assertEqual(proxy['proxy_count_gate_cells'], 1)
        self.assertEqual(proxy['exact_date_gate_groups'], 1)

    def test_exact_dates_and_concentration(self):
        rows = [labelled(i, strike=str(.02 + .001*i)) for i in range(1, 5)]
        rows += [labelled(i, strike='0.03', maturity_date_of_the_underlier='2037-12-08',
                          execution_timestamp='2026-12-07T11:00:00-05:00',
                          upi_fisn='NA/O P Epn OIS USD', unique_product_identifier='TEST2')
                 for i in range(5, 9)]
        proxy = ois_diagnostics(rows, {DAY})
        self.assertEqual(proxy['exact_date_gate_groups'], 0)
        cell, = [r for r in proxy['coverage'] if r['count_gate_pass']]
        self.assertEqual(cell['distinct_absolute_strikes'], 5)
        self.assertEqual(cell['max_strikes_per_upi'], 4)
        self.assertEqual(cell['distinct_upis'], 2)
        self.assertEqual(cell['elapsed_seconds'], 3600)
        self.assertEqual([r['distinct_absolute_strikes'] for r in cell['exact_dates']], [4, 1])

    def test_conservative_funnel(self):
        rows = [labelled(1), labelled(2, package_indicator='TRUE'),
                labelled(3, notional_amount_leg_1_capped=True),
                labelled(4, notional_amount_leg_1='100+'),
                labelled(5, non_standardized_term_indicator=''),
                labelled(6, upi_fisn='NA/O Opt Epn OIS USD'),
                labelled(7, option_premium_currency=''),
                labelled(8, upi_underlier_name='USD-SOFR'),
                labelled(9, maturity_date_of_the_underlier=''),
                labelled(10, strike_price_notation='1'),
                labelled(11, notional_currency_leg_2='EUR'),
                labelled(12, first_exercise_date='2027-12-08'),
                labelled(13, option_premium_amount='0'),
                labelled(14, package_indicator='')]
        f = ois_diagnostics(rows, {DAY})['funnel']
        self.assertEqual(list(f.values()), [13, 13, 12, 11, 9, 8, 6, 4, 1, 1])

    def test_links_outside_window_and_duplicate_ids(self):
        rows = [labelled(1), labelled(2), labelled(2),
                labelled(3, original_dissemination_identifier='1', action_type='CORR',
                         execution_timestamp='2026-12-08T12:00:00Z', upi_fisn='')]
        f = ois_diagnostics(rows, {DAY})['funnel']
        self.assertEqual(f['new_trade'], 3)
        self.assertEqual(f['standalone_usd'], 0)

    def test_no_pooling_or_rounding_noise(self):
        rows = [labelled(i, strike='0.03000001' if i % 2 else '0.03') for i in range(1, 5)]
        rows += [labelled(i, strike=str(.04 + .001*i), execution_timestamp='2026-12-07T22:30:00-05:00')
                 for i in range(5, 9)]
        result = ois_diagnostics(rows, {DAY, DAY + timedelta(days=1)})
        self.assertEqual(len(result['coverage']), 18)
        self.assertEqual(result['proxy_count_gate_cells'], 0)
        self.assertEqual([r['distinct_absolute_strikes'] for r in result['coverage']
                          if r['candidate_messages']], [1, 4])
