"""Normal-rate variance estimates, in bp^2 per session (not log-price volatility).

The first previous close must be from the same individual futures contract.
Inputs must be consecutive complete sessions, in chronological order. Do not
splice a continuous future across rolls, substitute settlements for closes,
or silently forward-fill missing sessions.
"""
import math

import numpy as np

METHODS = ('close_to_close', 'close_squared', 'parkinson', 'garman_klass',
           'rogers_satchell', 'yang_zhang', 'gap_adjusted_gk')


def rate_bars(ohlc, units='imm'):
    """Convert OHLC columns into implied-rate bp, reversing high and low."""
    x = np.asarray(ohlc, dtype=float)
    if x.ndim != 2 or x.shape[1] != 4 or not len(x) or not np.isfinite(x).all():
        raise ValueError('Expected finite nonempty OHLC array with four columns')
    o, h, l, c = x.T
    if np.any(h < np.maximum(o, c)) or np.any(l > np.minimum(o, c)):
        raise ValueError('Inconsistent OHLC range')
    if units == 'imm':
        return 100 * (100 - x[:, [0, 2, 1, 3]])
    if units == 'rate_bp':
        return x.copy()
    raise ValueError('units must be imm or rate_bp')


def estimate(ohlc_bp, previous_close_bp):
    """Return daily variance estimates and gap diagnostics on the same n sessions.

    CC and YZ use sample (demeaned) variances. close_squared and gap_adjusted_gk
    are uncentered second-moment proxies. Range estimators omit the intersession
    gap unless explicitly adjusted. These are arithmetic analogues of OHLC
    log-return formulas under an additive price/rate process.
    """
    b = rate_bars(ohlc_bp, 'rate_bp')
    n = len(b)
    if n < 2 or not math.isfinite(previous_close_bp):
        raise ValueError('Need at least two sessions and a finite prior close')
    o, h, l, c = b.T
    prev = np.r_[previous_close_bp, c[:-1]]
    cc, gap, session = c-prev, o-prev, c-o
    width2 = (h-l)**2
    rs = np.mean((h-o)*(h-c)+(l-o)*(l-c))
    gk = np.mean(.5*width2-(2*math.log(2)-1)*session**2)
    k = .34/(1.34+(n+1)/(n-1))
    gap2 = np.mean(gap**2)
    gap_var, session_var = np.var(gap, ddof=1), np.var(session, ddof=1)
    result = dict(close_to_close=np.var(cc, ddof=1), close_squared=np.mean(cc**2),
                  parkinson=np.mean(width2)/(4*math.log(2)), garman_klass=gk,
                  rogers_satchell=rs, yang_zhang=gap_var+k*session_var+(1-k)*rs,
                  gap_adjusted_gk=gap2+gk, gap_variance=gap_var,
                  gap_mean_square=gap2, session_variance=session_var, yz_weight=k)
    if not all(math.isfinite(v) and v >= 0 for v in result.values()):
        raise ValueError('Nonfinite or negative variance; check inputs')
    return {key: float(v) for key,v in result.items()}


def annual_normal_vol(variance, sessions_per_year=252):
    """Convert daily bp^2 to annualized bp/sqrt(year), not percent volatility."""
    if not math.isfinite(variance) or variance < 0 or not math.isfinite(sessions_per_year) or sessions_per_year <= 0:
        raise ValueError('Invalid variance or annualization')
    return math.sqrt(variance*sessions_per_year)


def sampled_realized_variance(rate_path_bp, previous_close_bp):
    """One session, including explicit gap and sampled open-to-close increments.

    Path must include actual open/close with chronological samples; the caller
    checks the sampling grid and missing trades. No interpolation in this API.
    """
    x = np.asarray(rate_path_bp, dtype=float)
    if x.ndim != 1 or len(x)<2 or not np.isfinite(x).all() or not math.isfinite(previous_close_bp):
        raise ValueError('Need finite open, close and prior close')
    gap = float((x[0]-previous_close_bp)**2)
    intra = float(np.sum(np.diff(x)**2))
    return {'gap':gap, 'intraday':intra, 'total':gap+intra}


def forecast_rows(ohlc_bp, lookback=20, horizon=5, stride=None, decay=.94):
    """Strictly lagged forecasts and future close-squared daily variance targets.

    Origin indexes the last observed close. Training uses exactly lookback
    daily increments and hence lookback+1 closes. Default nonoverlapping
    evaluation horizons. EWMA is seeded with the first lookback squared
    increments, then updated one observed close at a time. Estimates are flat
    daily variance forecasts over horizon, not forecasts of an option payoff.
    """
    b = rate_bars(ohlc_bp, 'rate_bp')
    stride = horizon if stride is None else stride
    if any(not isinstance(v,int) for v in (lookback,horizon,stride)) or lookback<2 or horizon<1 or stride<1:
        raise ValueError('Invalid lookback, horizon or stride')
    if not 0<decay<1 or len(b)<lookback+horizon+1:
        raise ValueError('Invalid decay or insufficient complete sessions')
    d2 = np.diff(b[:,3])**2
    ewma = float(np.mean(d2[:lookback]))
    out = []
    for i in range(lookback,len(b)-horizon):
        if i>lookback:
            ewma=decay*ewma+(1-decay)*d2[i-1]
        if (i-lookback)%stride:
            continue
        estimates=estimate(b[i-lookback+1:i+1],b[i-lookback,3])
        forecasts={m:estimates[m] for m in METHODS}
        forecasts['ewma']=float(ewma)
        out.append({'origin':i,'target_start':i+1,'target_end':i+horizon,
                    'target_daily_variance':float(np.mean(d2[i:i+horizon])),
                    'forecasts':forecasts})
    return out


def score_forecasts(rows, variance_floor=1e-8):
    """MSE and QLIKE up to a target-only constant: log(f)+y/f.

    The form remains defined for zero realized variance. Apply a strictly
    positive floor only to QLIKE forecasts and report how often it binds.
    No inference from overlapping horizons or cross-contract dependence.
    """
    if not rows or not math.isfinite(variance_floor) or variance_floor<=0:
        raise ValueError('Need rows and positive variance floor')
    target=np.array([r['target_daily_variance'] for r in rows],dtype=float)
    if not np.isfinite(target).all() or np.any(target<0):
        raise ValueError('Invalid target variance')
    scores={}
    for m in (*METHODS,'ewma'):
        f=np.array([r['forecasts'][m] for r in rows],dtype=float)
        if not np.isfinite(f).all() or np.any(f<0):
            raise ValueError('Invalid forecast variance')
        q=np.maximum(f,variance_floor)
        scores[m]={'n':len(rows),'mse':float(np.mean((f-target)**2)),
                   'qlike':float(np.mean(np.log(q)+target/q)),
                   'floored':int(np.sum(f<variance_floor))}
    return scores
