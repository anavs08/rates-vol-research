"""Fixed beta=0 Hagan normal SABR approximation, with calibration diagnostics.

Rates and normal vols in decimal units; nu per sqrt-year; expiry in years.
This asymptotic approximation is not arbitrage-free by construction.
No market data are bundled or fetched.
"""
import math
from dataclasses import dataclass

import numpy as np
from scipy.optimize import least_squares


def normal_sabr_vol(forward, strike, expiry, alpha, rho, nu):
    if not all(math.isfinite(x) for x in (forward,strike,expiry,alpha,rho,nu)):
        raise ValueError("Nonfinite SABR input")
    if expiry < 0 or alpha <= 0 or abs(rho) >= 1 or nu < 0:
        raise ValueError("Invalid beta-zero SABR parameters")
    z = nu*(forward-strike)/alpha
    if abs(z) < 1e-5:
        ratio = 1-rho*z/2+(2-3*rho*rho)*z*z/12
    else:
        q = math.sqrt(1-rho*rho)
        x = math.asinh((z-rho)/q)-math.asinh(-rho/q)
        ratio = z/x
    correction = 1+(2-3*rho*rho)*nu*nu*expiry/24
    result = alpha*ratio*correction
    if not math.isfinite(result) or result <= 0:
        raise ValueError("SABR approximation outside positive finite domain")
    return result


@dataclass(frozen=True)
class Fit:
    alpha: float
    rho: float
    nu: float
    rmse_bp: float
    jacobian_rank: int
    condition_number: float
    boundary_hit: bool
    converged: bool
    starts: int


def fit_normal_sabr(forward, strikes, vols, expiry, weights=None):
    """Fit normal-vol marks, not executable trade signals.

    At least five distinct strikes and two on either side of the forward.
    weights are relative inverse variances, if known. Condition number is
    computed in log(alpha), rho, log(nu) coordinates, not raw parameter units.
    """
    k, v = np.asarray(strikes,dtype=float), np.asarray(vols,dtype=float)
    if (k.ndim != 1 or v.shape != k.shape or not np.isfinite(k).all()
            or not np.isfinite(v).all() or np.any(v <= 0)
            or not math.isfinite(forward) or not math.isfinite(expiry) or expiry <= 0):
        raise ValueError("Invalid calibration inputs")
    unique = np.unique(k)
    if len(unique)<5 or np.count_nonzero(unique<forward)<2 or np.count_nonzero(unique>forward)<2:
        raise ValueError("Insufficient independent two-sided strike coverage")
    if len(unique)!=len(k):
        raise ValueError("Aggregate duplicate strikes explicitly before calibration")
    w = np.ones_like(v) if weights is None else np.asarray(weights,dtype=float)
    if w.shape!=v.shape or not np.isfinite(w).all() or np.any(w<=0):
        raise ValueError("Invalid weights")
    w = np.sqrt(w/w.mean())
    # Bounded research domain, not a market convention.
    lower = np.array([math.log(1e-6),-0.95,math.log(1e-4)])
    upper = np.array([math.log(0.5),0.95,math.log(min(3.0,2/math.sqrt(expiry)))])
    if np.any(upper <= lower):
        raise ValueError("Expiry outside fit domain")
    def unpack(x):
        return math.exp(x[0]),float(x[1]),math.exp(x[2])
    def residual(x):
        predicted = np.array([normal_sabr_vol(forward,float(s),expiry,*unpack(x)) for s in k])
        return 1e4*w*(predicted-v)
    fits = []
    atm = float(v[np.argmin(abs(k-forward))])
    for rho0 in (-.5,0,.5):
        for nu0 in (.15,.5,1.0):
            x0 = np.clip([math.log(atm),rho0,math.log(nu0)],lower+1e-9,upper-1e-9)
            fits.append(least_squares(residual,x0,bounds=(lower,upper),
                                      max_nfev=1000,ftol=1e-11,xtol=1e-11,gtol=1e-11))
    best = min(fits,key=lambda f:f.cost)
    a,r,n = unpack(best.x)
    errors = 1e4*(np.array([normal_sabr_vol(forward,float(s),expiry,a,r,n) for s in k])-v)
    singular = np.linalg.svd(best.jac,compute_uv=False)
    rank = int(np.count_nonzero(singular>singular[0]*1e-8)) if singular[0]>0 else 0
    condition = float(singular[0]/singular[-1]) if singular[-1]>0 else math.inf
    return Fit(a,r,n,float(np.sqrt(np.mean(errors**2))),rank,condition,
               bool(np.any(best.active_mask) or np.any(np.minimum(best.x-lower,upper-best.x)<1e-6)),
               bool(best.success),len(fits))
