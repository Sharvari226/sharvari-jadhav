import sys
import numpy as np, pandas as pd
from pack_io import load_pack
from nmea import parse_gps
from clock import analyse_station
from stuck import usable_series

p = load_pack(sys.argv[1]); A = {}
for sid, o in p.obs.items():
    A[sid] = analyse_station(sid, o, parse_gps(p.gps_paths[sid]) if sid in p.gps_paths else None)
st = p.stations.set_index(p.stations["station_id"].str.strip())
ids = [s for s, o in p.obs.items() if "pressure_hpa" in o.columns and s in st.index]
el = {s: float(st.loc[s, "elevation_m"]) for s in ids}
W = pd.DataFrame({s: usable_series(p.obs[s], A[s]["corr"], "pressure_hpa").dropna().resample("7D").median() for s in ids})
rows, slopes = [], {}
for t, r in W.iterrows():
    r = r.dropna()
    if len(r) < 4: continue
    k, b = np.polyfit([el[s] for s in r.index], r.values, 1)
    slopes[t.strftime("%m-%d")] = round(float(k) * 100, 2)
    rows.append(pd.Series({s: float(r[s] - (k * el[s] + b)) for s in r.index}, name=t.strftime("%m-%d")))
print("weekly residual from that week's elevation fit, hPa (columns = stations):")
print(pd.DataFrame(rows).round(2).to_string())
print("fitted slope, hPa per 100 m:", slopes)