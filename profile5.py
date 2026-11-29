import re, sys
from collections import Counter
import numpy as np, pandas as pd
from pack_io import load_pack

def seg_ids(ts): return (ts.diff().dt.total_seconds() < 0).cumsum().to_numpy()
p = load_pack(sys.argv[1])
ref = [s for s, o in p.obs.items() if seg_ids(o["ts_utc"]).max() == 0]

print("== 1. value continuity across each clock event: percentile of |change| among all |changes| for that channel")
for sid, o in p.obs.items():
    for i in np.flatnonzero(np.diff(seg_ids(o["ts_utc"])) > 0) + 1:
        for c in o.columns[1:]:
            d = o[c].diff().abs().dropna()
            if d.max() > 0: print(f" {sid} row {i} {c}: {float((d < d.loc[i]).mean() * 100):.0f}th pct")

print("\n== 2. GHI dawn (zero->nonzero) time vs reference median, minutes, per segment")
def dawns(o):
    t, g = o["ts_utc"], o["ghi_wm2"]
    step = t.diff().dt.total_seconds().mode().iloc[0]
    ok = (g > 0) & (g.shift() == 0) & (t.diff().dt.total_seconds() == step)
    d = pd.DataFrame({"seg": seg_ids(t)[ok.to_numpy()], "day": t[ok].dt.date.to_numpy(),
                      "m": (t[ok].dt.hour * 60 + t[ok].dt.minute).to_numpy()})
    return {k: int(v) for k, v in d.groupby(["seg", "day"])["m"].first().items()}
dw = {s: dawns(o) for s, o in p.obs.items() if "ghi_wm2" in o.columns}
for sid, dd in dw.items():
    diffs = {}
    for (s, day), v in dd.items():
        oth = [dw[r][(0, day)] for r in ref if r != sid and r in dw and (0, day) in dw[r]]
        if len(oth) >= 2: diffs.setdefault(s, []).append(v - np.median(oth))
    for s, dl in sorted(diffs.items()):
        print(f" {sid} segment {s}: median={np.median(dl):.0f} min, n_days={len(dl)}")

print("\n== 3. pressure vs elevation (single-clock stations): slope hPa per 100 m and residuals")
try:
    st = p.stations.set_index(p.stations["station_id"].str.strip())
    pts = [(float(st.loc[s, "elevation_m"]), float(p.obs[s]["pressure_hpa"].median()), s) for s in ref if s in st.index]
    el, pr = np.array([a for a, _, _ in pts]), np.array([b for _, b, _ in pts])
    k, b0 = np.polyfit(el, pr, 1)
    print(f" elevation range m: {el.min():.0f}..{el.max():.0f} | slope={k * 100:.2f} hPa/100 m")
    print(" residuals hPa:", {s: round(float(y - (k * x + b0)), 2) for x, y, s in pts})
except Exception as e:
    print(" skipped:", type(e).__name__)

print("\n== 4. maintenance_log.md line shapes")
if p.log_path:
    shp = Counter(re.sub(r"\d", "9", re.sub(r"[A-Za-z]+", "a", ln.strip()))[:60]
                  for ln in p.log_path.read_text(errors="replace").splitlines())
    print(len(shp), "distinct;", shp.most_common(8))