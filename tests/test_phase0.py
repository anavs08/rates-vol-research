import csv
import io
import sys
import tempfile
import unittest
import zipfile
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from acquire import days, target, validate
from audit import REQUIRED, audit, rows, execution_date, report_date_from_name, unmapped_product_groups

DAY=date(2026,12,7)

def trade(i, strike='0.045', **overrides):
    # Synthetic only; deliberately not a downloaded record.
    result={k:'' for k in REQUIRED}
    result.update(dissemination_identifier=str(i), action_type='NEWT', event_type='TRAD',
                  execution_timestamp='2026-12-07T15:00:00Z', asset_class='IR',
                  product_name='InterestRate:Option:Swaption', upi_underlier_name='USD-SOFR-OIS',
                  notional_amount_leg_1='20,000,000', notional_currency_leg_1='USD',
                  option_premium_amount='100000', option_premium_currency='USD',
                  strike_price=strike, strike_price_notation='3', first_exercise_date='2027-12-07',
                  expiration_date='2027-12-07', maturity_date_of_the_underlier='2037-12-07',
                  option_type='CALL', option_style='EURO', package_indicator='N', delivery_type='PHYS')
    result.update(overrides)
    return result

class Phase0(unittest.TestCase):
    def test_download_paths(self):
        ds=list(days('2026-12-07','2026-12-11'))
        self.assertEqual(len(ds),5)
        self.assertTrue(target(ds[0],'dtcc')[0].endswith('/cftc/CFTC_CUMULATIVE_RATES_2026_12_07.zip'))
        self.assertTrue(target(ds[0],'mirror')[0].endswith('/regulator=cftc/date=2026-12-07/data.parquet'))

    def test_report_date_names(self):
        self.assertEqual(report_date_from_name(Path('CFTC_CUMULATIVE_RATES_2026_12_07.zip')),DAY)
        self.assertEqual(report_date_from_name(Path('cftc_rates_2026-12-07.parquet')),DAY)
        self.assertIsNone(report_date_from_name(Path('unknown.csv')))

    def test_zip_read_and_identifier(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'data.zip'
            r=trade(1234567890123456789)
            f=io.StringIO(); w=csv.DictWriter(f,fieldnames=list(r));w.writeheader();w.writerow(r)
            with zipfile.ZipFile(path,'w') as z:z.writestr('data.csv',f.getvalue())
            validate(path,'dtcc')
            headers, records=rows(path)
            self.assertEqual(records[0]['dissemination_identifier'],'1234567890123456789')
            self.assertFalse(set(REQUIRED)-set(headers))

    def test_invalid_zip(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'data.zip';path.write_text('<html>error</html>')
            with self.assertRaises(zipfile.BadZipFile):validate(path,'dtcc')

    def test_coverage(self):
        sample=[trade(i,str(0.03+(i%5)*0.005)) for i in range(1,9)]
        counts,missing,products,coverage=audit(sample,{DAY})
        self.assertEqual(counts['target_bucket_candidates'],8)
        cell=next(r for r in coverage if r['expiry']=='1Y' and r['tail']=='10Y')
        self.assertEqual(cell['distinct_absolute_strikes'],5)
        self.assertTrue(cell['count_gate_pass'])
        self.assertEqual(sum(r['candidate_messages'] for r in coverage),8)

    def test_capped_and_package_and_cash_excluded(self):
        rs=[trade(1,notional_amount_leg_1='100,000,000+'),trade(2,package_indicator='Y'),
            trade(3,delivery_type='CASH'),trade(4,notional_amount_leg_1_capped=True),
            trade(5,package_indicator=''),trade(6,option_premium_amount='0')]
        c,_,_,_=audit(rs,{DAY})
        self.assertEqual(c['capped_notional'],2)
        self.assertEqual(c['package_or_unknown_package'],2)
        self.assertEqual(c['not_explicit_physical'],1)
        self.assertEqual(c['invalid_usd_notional_or_premium'],1)

    def test_lifecycle_and_duplicates(self):
        rs=[trade(1),trade(2,original_dissemination_identifier='1',action_type='CORR'),trade(3),trade(3)]
        c,_,_,_=audit(rs,{DAY})
        self.assertEqual(c['ambiguous_or_linked_lifecycle'],4)
        self.assertEqual(c.get('screen_candidates',0),0)

    def test_unknown_conventions_and_dates(self):
        c,_,_,_=audit([trade(1,strike_price_notation='1'),trade(2,first_exercise_date='2027-12-06'),
                        trade(3,option_style='AMER'),trade(4,upi_underlier_name='USD-TERM-SOFR'),
                        trade(5,execution_timestamp='2026-12-08T01:00:00Z')],{DAY})
        self.assertEqual(c['strike_units_or_range_unconfirmed'],1)
        self.assertEqual(c['invalid_or_ambiguous_dates'],1)
        self.assertEqual(c['not_explicit_european'],1)
        self.assertEqual(c['non_vanilla_underlier_candidate'],1)
        self.assertEqual(c['execution_outside_window_or_invalid'],1)
        self.assertEqual(execution_date('2026-12-07T23:00:00-05:00'),date(2026,12,8))

    def test_no_cross_date_smile_pooling(self):
        day2=date(2026,12,8)
        rs=[trade(i,str(.03+i*.001)) for i in range(1,5)]
        rs += [trade(i,str(.03+i*.001),execution_timestamp='2026-12-08T15:00:00Z') for i in range(5,9)]
        _,_,_,coverage=audit(rs,{DAY,day2})
        self.assertEqual(sum(r['candidate_messages'] for r in coverage),8)
        self.assertFalse(any(r['count_gate_pass'] for r in coverage))

    def test_unmapped_product_discovery(self):
        rs=[trade(1,product_name='',upi_fisn='NA/O Call Epn USD',unique_product_identifier='TEST-UPI'),
            trade(2,product_name='',upi_fisn='NA/O Call Epn USD',maturity_date_of_the_underlier=''),
            trade(3,product_name='',upi_fisn='NA/O Call Epn USD',notional_currency_leg_1='EUR'),
            trade(4,product_name='',upi_fisn='NA/O Call Epn USD',unique_product_identifier='TEST-UPI',
                  execution_timestamp='2026-12-08T15:00:00Z')]
        c,_,_,_=audit(rs,{DAY})
        self.assertEqual(c['unmapped_option_like_messages'],1)
        self.assertEqual(c.get('screen_candidates',0),0)
        self.assertEqual(c['not_identified_as_swaption'],3)
        groups=unmapped_product_groups(rs,{DAY})
        self.assertEqual(len(groups),1)
        self.assertEqual(groups[0]['classification']['unique_product_identifier'],'TEST-UPI')
        self.assertEqual(groups[0]['messages'],1)

    def test_cms_reference_rate_is_excluded(self):
        c,_,_,_=audit([trade(1,upi_underlier_name='USD-SOFR ICE Swap Rate'),
                        trade(2,product_name='CMS Swaption')],{DAY})
        self.assertEqual(c['non_vanilla_underlier_candidate'],2)
        self.assertEqual(c.get('screen_candidates',0),0)

if __name__=='__main__':unittest.main()
