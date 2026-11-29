import sys
import numpy as np, pandas as pd
from pack_io import load_pack
from nmea import parse_gps
from clock import analyse_station
from ghi import solar_elevation, station_position

SHIFTS = np.arange(-720, 721, 10)            # candidate corrections, minutes
BINS = [-90, -12, -6, -3, 0, 90]

def best_shift(t, g, lat, lon):
    g = np.asarray(g, float)
    if len(g) < 144 or g.std() == 0: return None
    cs = []
    for tau in SHIFTS:
        m = np.clip(np.sin(np.radians(solar_elevation(t + pd.Timedelta(minutes=int(tau)), lat, lon))), 0, None)
        cs.append(np.nan if m.std() == 0 else np.corrcoef(g, m)[0, 1])
    cs = np.array(cs)
    if np.isnan(cs).all(): return None
    k = int(np.nanargmax(cs)); return int(SHIFTS[k]), float(cs[k])

p = load_pack(sys.argv[1])
for sid, o in p.obs.items():
    g = parse_gps(p.gps_paths[sid]) if sid in p.gps_paths else None
    a = analyse_station(sid, o, g); pos = station_position(sid, g, p.stations)
    if pos is None or "ghi_wm2" not in o.columns: continue
    lat, lon, _ = pos
    b = pd.DataFrame({"corr": a["corr"], "raw": o["ts_utc"], "shift": a["shift"], "ghi": o["ghi_wm2"].to_numpy(float)})
    b = b[b["corr"].notna() & ~b["corr"].duplicated(keep="first")]
    el = solar_elevation(pd.DatetimeIndex(b["corr"]), lat, lon)
    bins = pd.cut(pd.Series(el), BINS)
    tot = bins.value_counts().sort_index().to_numpy()
    nz = bins[(b["ghi"] > 0).to_numpy()].value_counts().sort_index().to_numpy()
    print(f"{sid} share nonzero by band (<-12,-12..-6,-6..-3,-3..0,>0): {np.round(nz / np.maximum(tot, 1), 2).tolist()}")
    for sh, grp in b.groupby("shift"):
        for label in ("corr", "raw"):
            if label == "raw" and sh == 0: continue
            r = best_shift(pd.DatetimeIndex(grp[label]), grp["ghi"], lat, lon)
            if r: print(f"   {label:4s} regime shift={sh / 3600:+g} h: rows={len(grp)} best correction={r[0]:+d} min (corr {r[1]:.3f})")