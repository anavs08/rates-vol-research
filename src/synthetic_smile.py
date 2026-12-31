"""Reproducible synthetic SABR identifiability experiment; no market inputs."""
import json
import numpy as np
from sabr import normal_sabr_vol, fit_normal_sabr
from pricing import normal_futures_tree


def run():
    f,t=.04,.75
    true=(.009,-.35,.65)
    full=f+np.linspace(-.015,.015,11)
    narrow=f+np.linspace(-.002,.002,5)
    wide=f+np.linspace(-.015,.015,5)
    rng=np.random.default_rng(42)
    out={'source':'synthetic_model_generated','true_parameters':dict(zip(('alpha','rho','nu'),true)),
         'noise_std_bp':.5,'replicates':25,'cases':[]}
    for label,k in [('five_narrow',narrow),('five_wide',wide),('eleven_wide',full)]:
        clean=np.array([normal_sabr_vol(f,s,t,*true) for s in k])
        noiseless=fit_normal_sabr(f,k,clean,t)
        errors=[]
        rejected=0
        for _ in range(out['replicates']):
            noisy=clean+rng.normal(0,out['noise_std_bp']/1e4,len(k))
            if np.any(noisy<=0):
                rejected+=1
                continue
            fit=fit_normal_sabr(f,k,noisy,t)
            if not fit.converged or fit.jacobian_rank<3:
                rejected+=1
                continue
            holdout=np.array([normal_sabr_vol(f,s,t,fit.alpha,fit.rho,fit.nu) for s in full])
            truth=np.array([normal_sabr_vol(f,s,t,*true) for s in full])
            errors.append((fit.rho,fit.nu,fit.rmse_bp,float(np.sqrt(np.mean((1e4*(holdout-truth))**2))),fit.boundary_hit))
        a=np.asarray(errors)
        out['cases'].append({'case':label,'strikes':len(k),'strike_span_bp':float((k[-1]-k[0])*1e4),
                             'noiseless_jacobian_condition':noiseless.condition_number,
                             'retained':len(errors),'rejected':rejected,
                             'rho_p10_p90':np.percentile(a[:,0],[10,90]).tolist() if len(a) else [],
                             'nu_p10_p90':np.percentile(a[:,1],[10,90]).tolist() if len(a) else [],
                             'median_fit_rmse_bp':float(np.median(a[:,2])) if len(a) else None,
                             'median_wide_grid_error_bp':float(np.median(a[:,3])) if len(a) else None,
                             'boundary_hits':int(a[:,4].sum()) if len(a) else 0})
    # Illustrative early exercise premium, unrelated to any real settlement.
    args=(.04,.025,.5,.008,.05)
    e=normal_futures_tree(*args,steps=500,american=False)
    a=normal_futures_tree(*args,steps=500,american=True)
    out['tree_example']={'european_rate_pv':e,'american_rate_pv':a,'difference_rate_bp':1e4*(a-e)}
    return out


if __name__=='__main__':
    print(json.dumps(run(),indent=2,allow_nan=False))
