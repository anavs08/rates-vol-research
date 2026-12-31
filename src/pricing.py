"""Normal-model option benchmarks. Inputs are decimal rates, not percentages.

European prices are per unit of scale (e.g. discount factor or swap annuity
times notional). The American lattice assumes a premium-paid futures option,
constant absolute volatility and discount rate, and an additive martingale
for the futures quote. It is a benchmark, not a full exchange pricing model.
"""
import math

SQRT2 = math.sqrt(2)
SQRT2PI = math.sqrt(2 * math.pi)


def _check(forward, strike, expiry, vol, sign, scale=1.0):
    if not all(math.isfinite(x) for x in (forward, strike, expiry, vol, scale)):
        raise ValueError("Nonfinite pricing input")
    if expiry < 0 or vol < 0 or sign not in (-1, 1) or scale <= 0:
        raise ValueError("Invalid expiry, volatility, option sign or scale")


def normal_price(forward, strike, expiry, vol, sign=1, scale=1.0):
    """Bachelier PV. sign=+1 call on rate, -1 put on rate."""
    _check(forward, strike, expiry, vol, sign, scale)
    intrinsic = max(sign * (forward - strike), 0.0)
    s = vol * math.sqrt(expiry)
    if s == 0:
        return scale * intrinsic
    # Evaluate time value with the OTM formula, then add intrinsic.
    d = abs(forward - strike) / s
    time_value = s * (math.exp(-0.5 * d*d)/SQRT2PI - 0.5*d*math.erfc(d/SQRT2))
    return scale * (intrinsic + max(0.0, time_value))


def normal_vega(forward, strike, expiry, vol, scale=1.0):
    """Derivative with respect to 1.0 decimal annualized normal volatility."""
    _check(forward, strike, expiry, vol, 1, scale)
    if expiry == 0:
        return 0.0
    s = vol * math.sqrt(expiry)
    if s == 0:
        return scale * math.sqrt(expiry) / SQRT2PI if forward == strike else 0.0
    return scale * math.sqrt(expiry) * math.exp(-0.5*((forward-strike)/s)**2) / SQRT2PI


def implied_normal_vol(price, forward, strike, expiry, sign=1, scale=1.0,
                       price_tol=1e-12, max_vol=5.0):
    """Bracketed inversion in normalized price units. Reject uninformative premiums.

    price_tol is per unit of scale, not dollars. Caller must supply an
    economically meaningful tolerance reflecting quote precision.
    """
    _check(forward, strike, expiry, 0.0, sign, scale)
    if not all(math.isfinite(x) for x in (price, price_tol, max_vol)) or price_tol <= 0 or max_vol <= 0:
        raise ValueError("Invalid price or solver tolerance")
    intrinsic = max(sign*(forward-strike), 0.0)
    target = price/scale
    if target < intrinsic-price_tol:
        raise ValueError("Premium below intrinsic")
    if expiry == 0 or target-intrinsic <= price_tol:
        raise ValueError("Expiry or near-intrinsic premium has no reliable volatility")
    lo, hi = 0.0, min(0.01, max_vol)
    while normal_price(forward,strike,expiry,hi,sign) < target and hi < max_vol:
        hi = min(2*hi, max_vol)
    if normal_price(forward,strike,expiry,hi,sign) < target:
        raise ValueError("Volatility root outside configured bracket")
    for _ in range(160):
        mid = (lo+hi)/2
        pv = normal_price(forward,strike,expiry,mid,sign)
        if abs(pv-target) <= price_tol:
            return mid
        if pv < target:
            lo = mid
        else:
            hi = mid
    raise ArithmeticError("Implied volatility solver failed to reach price tolerance")


def imm_to_rate(imm):
    if not math.isfinite(imm):
        raise ValueError("Invalid IMM quote")
    return (100.0-imm)/100.0


def imm_option_to_rate(futures_imm, strike_imm, premium_imm, price_sign):
    """Convert IMM option inputs; price calls correspond to rate puts.

    IMM premium is in index points; normalized rate premium = premium/100.
    One contract has dollar multiplier 2500 per IMM point.
    """
    if price_sign not in (-1,1) or not math.isfinite(premium_imm) or premium_imm < 0:
        raise ValueError("Invalid IMM option premium/sign")
    return imm_to_rate(futures_imm), imm_to_rate(strike_imm), premium_imm/100, -price_sign


def normal_futures_tree(forward, strike, expiry, vol, discount_rate,
                        sign=1, steps=500, american=True):
    """Recombining arithmetic futures lattice: equal up/down probabilities.

    Premium-paid option, flat rate, constant normal vol. Returns normalized
    premium in decimal rate units. Exercise into a futures position is valued
    at intrinsic. No daily margining, stochastic discounting or smile dynamics.
    """
    _check(forward, strike, expiry, vol, sign)
    if not math.isfinite(discount_rate) or not isinstance(steps,int) or steps < 1:
        raise ValueError("Invalid rate or lattice size")
    if expiry == 0:
        return max(sign*(forward-strike),0.0)
    dt = expiry/steps
    jump = vol*math.sqrt(dt)
    disc = math.exp(-discount_rate*dt)
    values = [max(sign*(forward+(2*j-steps)*jump-strike),0.0)
              for j in range(steps+1)]
    for i in range(steps-1,-1,-1):
        for j in range(i+1):
            continuation = 0.5*disc*(values[j]+values[j+1])
            values[j] = max(continuation,sign*(forward+(2*j-i)*jump-strike)) if american else continuation
    return values[0]
