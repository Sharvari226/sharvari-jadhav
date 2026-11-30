import sys
import numpy as np, pandas as pd
from pack_io import load_pack
from nmea import parse_gps
from clock import analyse_station
from stuck import usable_series

p = load_pack(sys.argv[1]); A = {}
for sid, o in p.obs.items():
    A[sid] = analyse_station(sid, o, parse_gps(p.gps_paths[sid]) if sid in p.gps_paths else None)
ids = [s for s, o in p.obs.items() if "pressure_hpa" in o.columns]
D = pd.DataFrame({s: usable_series(p.obs[s], A[s]["corr"], "pressure_hpa").dropna().resample("1D").median() for s in ids})
anom = D - D.median()
W, out = 3, {}
for s in ids:
    d = (anom[s] - anom.drop(columns=s).median(axis=1)).dropna()
    v = d.to_numpy()
    if len(v) < 4 * W: continue
    stat = np.array([abs(np.median(v[i:i + W]) - np.median(v[i - W:i])) for i in range(W, len(v) - W + 1)])
    k = int(np.argmax(stat)) + W
    mad = lambda x: 1.4826 * float(np.median(np.abs(x - np.median(x))))
    step = float(np.median(v[k:]) - np.median(v[:k])); sc = max(mad(v[:k]), mad(v[k:]), 1e-9)
    out[s] = (d, k)
    print(f"{s}: biggest level change at {d.index[k].strftime('%Y-%m-%d')}, step {step:+.2f} hPa, "
          f"scatter before/after {mad(v[:k]):.2f}/{mad(v[k:]):.2f}, step/scatter {abs(step) / sc:.1f}")
best = max(out, key=lambda s: abs(np.median(out[s][0].to_numpy()[out[s][1]:]) - np.median(out[s][0].to_numpy()[:out[s][1]])))
d, k = out[best]
print(f"\ndaily residual vs other stations for {best} around its biggest change (hPa):")
print(d.iloc[max(0, k - 5):k + 6].round(2).to_string())