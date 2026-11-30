import sys
import numpy as np, pandas as pd
from pack_io import load_pack
from nmea import parse_gps
from clock import analyse_station
from ghi import solar_elevation, station_position

BINS = [-90, -12, -6, -3, 0, 90]

def eqt(doy):
    g = 2 * np.pi / 365 * (float(doy) - 1)
    return 229.18 * (0.000075 + 0.001868 * np.cos(g) - 0.032077 * np.sin(g)
                     - 0.014615 * np.cos(2 * g) - 0.040849 * np.sin(2 * g))

def day_offsets(t, ghi, lon):
    lms = t + pd.Timedelta(hours=lon / 15.0)                 # local mean solar time
    day = lms.dt.normalize()
    mins = (lms - day).dt.total_seconds() / 60.0
    df = pd.DataFrame({"day": day.to_numpy(), "m": mins.to_numpy(), "nz": ghi.to_numpy(float) > 0})
    out = []
    for dd, g in df.groupby("day"):
        if len(g) < 130 or not g["nz"].any(): continue       # full days only
        m = g.loc[g["nz"], "m"]
        out.append((m.min() + m.max()) / 2 - (720 - eqt(pd.Timestamp(dd).dayofyear)))
    return np.array(out)

p = load_pack(sys.argv[1])
for sid, o in p.obs.items():
    g = parse_gps(p.gps_paths[sid]) if sid in p.gps_paths else None
    a = analyse_station(sid, o, g); pos = station_position(sid, g, p.stations)
    if pos is None or "ghi_wm2" not in o.columns: continue
    lat, lon, _ = pos
    b = pd.DataFrame({"corr": a["corr"], "raw": o["ts_utc"], "shift": a["shift"], "ghi": o["ghi_wm2"].to_numpy(float)})
    b = b[b["corr"].notna() & ~b["corr"].duplicated(keep="first")].reset_index(drop=True)
    el = solar_elevation(pd.DatetimeIndex(b["corr"]), lat, lon)
    nz = (b["ghi"] > 0).to_numpy()
    if not nz.any(): continue
    cnt = pd.cut(pd.Series(el[nz]), BINS).value_counts().sort_index().tolist()
    print(f"{sid} nonzero GHI by sun elevation (<-12,-12..-6,-6..-3,-3..0,>0): {cnt} | deepest {el[nz].min():.1f} deg")
    for label in ("corr", "raw"):
        for sh, grp in b.groupby("shift"):
            if label == "raw" and sh == 0: continue
            off = day_offsets(grp[label], grp["ghi"], lon)
            if len(off):
                print(f"   {label:4s} shift={sh / 3600:+g} h: days={len(off)} offset min: median={np.median(off):.0f} "
                      f"p10={np.percentile(off, 10):.0f} p90={np.percentile(off, 90):.0f}")