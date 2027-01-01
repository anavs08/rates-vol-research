"""Seeded additive-process estimator comparison, with known variance.

Finite monitoring (512 intraday steps) misses some true extrema. The gap is
an independent Gaussian increment. This is not an empirical market forecast.
"""
import json
import numpy as np
from realized_vol import estimate, METHODS


def run(replicates=500, n=20, steps=512, seed=20270101):
    rng=np.random.default_rng(seed)
    result=[]
    for name,gap_sd,drift in [('diffusion',0.,0.),('opening_gaps',3.,0.),('gaps_and_drift',3.,4.)]:
        intraday_sd=5.
        truth=intraday_sd**2+gap_sd**2
        samples={m:[] for m in METHODS}
        for _ in range(replicates):
            gaps=rng.normal(0,gap_sd,n)
            inc=rng.normal(drift/steps,intraday_sd/np.sqrt(steps),(n,steps))
            session=np.column_stack([np.zeros(n),np.cumsum(inc,axis=1)])
            closes=400+np.cumsum(gaps+session[:,-1])
            opens=np.r_[400.,closes[:-1]]+gaps
            highs=np.maximum(opens+session.max(axis=1),closes)
            lows=np.minimum(opens+session.min(axis=1),closes)
            bars=np.column_stack([opens,highs,lows,closes])
            est=estimate(bars,400.)
            for m in METHODS:
                samples[m].append(est[m])
        # close_squared and gap_adjusted_gk target second moments, not necessarily
        # centered variance under drift. All are scored against centered total
        # innovation variance here to expose mismatch, not assert equal targets.
        result.append({'scenario':name,'true_daily_innovation_variance':truth,'drift_bp_per_session':drift,
                       'methods':{m:{'mean':float(np.mean(a)),
                                     'bias':float(np.mean(a)-truth),
                                     'rmse':float(np.sqrt(np.mean((np.array(a)-truth)**2)))}
                                  for m,a in samples.items()}})
    return {'source':'synthetic_additive_process','replicates_per_scenario':replicates,
            'sessions_per_sample':n,'steps_per_session':steps,'seed':seed,'scenarios':result}


if __name__=='__main__':
    print(json.dumps(run(),indent=2,allow_nan=False))
