"""Synthetic fixtures only; no vendor data or credentials."""
import math
import sys
import tempfile
import unittest
from pathlib import Path
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from realized_vol import (rate_bars,estimate,annual_normal_vol,sampled_realized_variance,
                          forecast_rows,score_forecasts)
from run_realized_vol import run
from synthetic_realized_vol import run as simulation


class RealizedVol(unittest.TestCase):
    def test_imm_high_low_inverted(self):
        np.testing.assert_allclose(rate_bars([[96,96.1,95.9,95.95]]),[[400,410,390,405]])

    def test_negative_rates_and_invalid_bars(self):
        np.testing.assert_allclose(rate_bars([[100.1,100.2,100.0,100.15]]),[[-10,0,-20,-15]])
        for bad in ([[1,0,1,2]], [[1,2,0,float('nan')]], [[1,2,3]]):
            with self.assertRaises(ValueError):rate_bars(bad)

    def test_hand_computed(self):
        b=[[100,103,99,102],[105,108,104,106]]
        r=estimate(b,99)
        self.assertAlmostEqual(r['close_to_close'],.5)
        self.assertAlmostEqual(r['close_squared'],12.5)
        self.assertAlmostEqual(r['parkinson'],4/math.log(2))
        self.assertAlmostEqual(r['garman_klass'],8-(2*math.log(2)-1)*2.5)
        self.assertAlmostEqual(r['rogers_satchell'],(6+8)/2)
        k=.34/(1.34+3)
        self.assertAlmostEqual(r['yang_zhang'],2+k*.5+(1-k)*7)
        self.assertAlmostEqual(r['gap_adjusted_gk'],5+r['garman_klass'])

    def test_constant_and_gap_only(self):
        r=estimate([[100]*4,[100]*4],100)
        self.assertEqual(r['yang_zhang'],0.)
        r=estimate([[101]*4,[99]*4,[103]*4],100)
        for key in ('parkinson','garman_klass','rogers_satchell'):
            self.assertEqual(r[key],0.)
        self.assertAlmostEqual(r['yang_zhang'],r['close_to_close'])

    def test_translation_and_scale(self):
        x=np.array([[100,104,99,103],[106,108,104,105],[102,106,98,104]])
        a=estimate(x,99)
        b=estimate(2*x-1000,2*99-1000)
        for key in a:
            self.assertAlmostEqual(b[key],a[key]*(1 if key=='yz_weight' else 4))
        self.assertAlmostEqual(annual_normal_vol(25),5*math.sqrt(252))

    def test_insufficient_and_intraday(self):
        with self.assertRaises(ValueError):estimate([[100]*4],99)
        self.assertEqual(sampled_realized_variance([100,103,101],98),{'gap':4.,'intraday':13.,'total':17.})
        with self.assertRaises(ValueError):sampled_realized_variance([100],99)

    def test_no_lookahead(self):
        c=np.array([100,101,99,103,104,100,105,106,110,112],float)
        b=np.column_stack([c,c,c,c])
        x=forecast_rows(b,lookback=3,horizon=2)
        self.assertEqual([r['origin'] for r in x],[3,5,7])
        self.assertAlmostEqual(x[0]['target_daily_variance'],8.5)
        changed=b.copy();changed[4:]+=50
        y=forecast_rows(changed,lookback=3,horizon=2)
        self.assertEqual(x[0]['forecasts'],y[0]['forecasts'])
        self.assertNotEqual(x[0]['target_daily_variance'],y[0]['target_daily_variance'])

    def test_ewma_update_and_zero_target(self):
        c=np.array([0,1,3,6,6,6,6],float)
        x=forecast_rows(np.column_stack([c]*4),lookback=2,horizon=1,decay=.5)
        self.assertAlmostEqual(x[0]['forecasts']['ewma'],2.5)
        self.assertAlmostEqual(x[1]['forecasts']['ewma'],5.75)
        scores=score_forecasts(x)
        self.assertTrue(math.isfinite(scores['ewma']['qlike']))
        zero=forecast_rows(np.zeros((7,4)),lookback=2,horizon=1)
        self.assertEqual(score_forecasts(zero)['ewma']['floored'],len(zero))

    def test_csv_contract_separation_and_missing_sessions(self):
        with tempfile.TemporaryDirectory() as tmp:
            bars=Path(tmp)/'bars.csv';cal=Path(tmp)/'calendar.csv'
            bh='contract,session_date,open,high,low,close\n';ch='contract,session_date\n'
            for symbol,level in [('SYNTH_A',100),('SYNTH_B',200)]:
                for d in range(1,8):
                    bh+=f'{symbol},2026-12-{d:02},{level},{level},{level},{level}\n'
                    ch+=f'{symbol},2026-12-{d:02}\n'
            bars.write_text(bh);cal.write_text(ch)
            r=run(bars,cal,'rate_bp',2,2)
            for series in r['contracts'].values():
                self.assertEqual(series['scores']['close_squared']['mse'],0)
            bars.write_text(bh.replace('SYNTH_A,2026-12-03,100,100,100,100\n',''))
            with self.assertRaises(ValueError):run(bars,cal,'rate_bp',2,2)

    def test_seeded_simulation_diagnostics(self):
        x=simulation(replicates=150,steps=256)
        gaps=x['scenarios'][1]['methods']
        self.assertLess(gaps['parkinson']['mean'],gaps['yang_zhang']['mean'])
        self.assertLess(abs(gaps['yang_zhang']['bias']),abs(gaps['parkinson']['bias']))


if __name__=='__main__':unittest.main()
