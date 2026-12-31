"""Controlled, synthetic fixtures; never import market data."""
import math
import sys
import unittest
from pathlib import Path
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from pricing import normal_price, normal_vega, implied_normal_vol, imm_option_to_rate, normal_futures_tree
from sabr import normal_sabr_vol, fit_normal_sabr


class NormalPricing(unittest.TestCase):
    def test_atm_closed_form(self):
        self.assertAlmostEqual(normal_price(.04,.04,.5,.01),.01*math.sqrt(.5/(2*math.pi)),places=14)

    def test_parity_and_negative_rates(self):
        for forward in (-.01,.04):
            for k in (-.02,.03,.06):
                c=normal_price(forward,k,2,.02,1,3.4)
                p=normal_price(forward,k,2,.02,-1,3.4)
                self.assertAlmostEqual(c-p,3.4*(forward-k),places=13)

    def test_implied_vol_roundtrip(self):
        for k in (.02,.04,.06):
            for sign in (-1,1):
                p=normal_price(.04,k,.8,.012,sign,3.0)
                self.assertAlmostEqual(implied_normal_vol(p,.04,k,.8,sign,3.0),.012,places=9)

    def test_reject_near_intrinsic_and_below_intrinsic(self):
        for p in (.009,.01):
            with self.assertRaises(ValueError):
                implied_normal_vol(p,.04,.03,1)

    def test_vega(self):
        bump=1e-6
        fd=(normal_price(.04,.045,1,.01+bump)-normal_price(.04,.045,1,.01-bump))/(2*bump)
        self.assertAlmostEqual(fd,normal_vega(.04,.045,1,.01),places=7)

    def test_imm_direction_and_units(self):
        f,k,p,s=imm_option_to_rate(96.0,95.75,.10,1)
        self.assertAlmostEqual(f,.04)
        self.assertAlmostEqual(k,.0425)
        self.assertAlmostEqual(p,.001)
        self.assertEqual(s,-1)

    def test_lattice_european_limit(self):
        for sign in (-1,1):
            tree=normal_futures_tree(.04,.04,1,.01,.04,sign,600,False)
            analytical=normal_price(.04,.04,1,.01,sign,math.exp(-.04))
            self.assertLess(abs(tree-analytical),3e-6)

    def test_american_early_exercise_and_zero_rate(self):
        args=(.04,.025,.5,.008)
        european=normal_futures_tree(*args,.05,steps=300,american=False)
        american=normal_futures_tree(*args,.05,steps=300,american=True)
        self.assertGreaterEqual(american,.015-1e-14)
        self.assertGreater(american,european)
        self.assertAlmostEqual(normal_futures_tree(*args,0,steps=300,american=True),
                               normal_futures_tree(*args,0,steps=300,american=False),places=12)


class SABR(unittest.TestCase):
    def test_atm_and_zero_nu(self):
        self.assertAlmostEqual(normal_sabr_vol(.04,.04,1,.01,-.3,.5),.01*(1+(2-3*.3**2)*.5**2/24))
        self.assertAlmostEqual(normal_sabr_vol(-.01,.02,1,.01,-.3,0),.01)
        self.assertLess(abs(normal_sabr_vol(.04,.04+1e-10,1,.01,-.3,.5)
                            -normal_sabr_vol(.04,.04,1,.01,-.3,.5)),1e-9)

    def test_parameter_recovery(self):
        f,t=.04,.75
        k=f+np.linspace(-.015,.015,11)
        vols=[normal_sabr_vol(f,s,t,.009,-.35,.65) for s in k]
        result=fit_normal_sabr(f,k,vols,t)
        self.assertTrue(result.converged)
        self.assertFalse(result.boundary_hit)
        self.assertEqual(result.jacobian_rank,3)
        self.assertLess(result.rmse_bp,1e-6)
        self.assertAlmostEqual(result.alpha,.009,places=8)
        self.assertAlmostEqual(result.rho,-.35,places=6)
        self.assertAlmostEqual(result.nu,.65,places=6)

    def test_coverage_and_duplicates(self):
        for strikes in ([.03,.05],[.03,.035,.04,.04,.045,.05],[.04,.041,.042,.043,.044]):
            with self.assertRaises(ValueError):
                fit_normal_sabr(.04,strikes,[.01]*len(strikes),1)

    def test_synthetic_strike_arbitrage_sample(self):
        f,t=.04,.75
        strikes=f+np.linspace(-.015,.015,31)
        prices=np.array([normal_price(f,k,t,normal_sabr_vol(f,k,t,.009,-.35,.65)) for k in strikes])
        self.assertTrue(np.all(np.diff(prices)<=0))
        self.assertTrue(np.all(np.diff(prices,n=2)>=-1e-12))


if __name__=='__main__':
    unittest.main()
