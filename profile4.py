import re, sys
import numpy as np, pandas as pd
from pack_io import load_pack, CHANNELS

LINE = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}),\s*(\$[^*]*)\*([0-9A-Fa-f]{2})")

def deg(v, hemi):
    try: x = float(v)
    except ValueError: return np.nan
    d = int(x // 100); out = d + (x - 100 * d) / 60
    return -out if hemi in ("S", "W") else out

def hav(lat1, lon1, lat2, lon2):
    p1, p2 = np.radians(lat1), np.radians(np.asarray(lat2, dtype=float))
    a = (np.sin((p2 - p1) / 2) ** 2
         + np.cos(p1) * np.cos(p2) * np.sin(np.radians(np.asarray(lon2, dtype=float) - lon1) / 2) ** 2)
    return 2 * 6371000.0 * np.arcsin(np.sqrt(a))

def parse_gps(path):
    rows = []
    for n, ln in enumerate(path.read_bytes().decode("ascii", "replace").splitlines()):
        m = LINE.match(ln.strip())
        if not m: continue
        body = m.group(2); f = body.split(",")
        x = 0
        for b in body[1:].encode("ascii", "replace"): x ^= b
        kind = f[0][-3:]
        r = dict(line=n, logger=pd.Timestamp(m.group(1)), kind=kind, ck=(x == int(m.group(3), 16)),
                 status="", gps=pd.NaT, lat=np.nan, lon=np.nan, alt=np.nan, nsat=np.nan)
        if kind == "RMC" and len(f) > 9:
            r["status"] = f[2]
            r["gps"] = pd.to_datetime(f[9] + f[1][:6], format="%d%m%y%H%M%S", errors="coerce")
            r["lat"], r["lon"] = deg(f[3], f[4]), deg(f[5], f[6])
        elif kind == "GGA" and len(f) > 9:
            r["lat"], r["lon"] = deg(f[2], f[3]), deg(f[4], f[5])
            r["nsat"] = pd.to_numeric(f[7], errors="coerce"); r["alt"] = pd.to_numeric(f[9], errors="coerce")
        rows.append(r)
    return pd.DataFrame(rows)

def seg_ids(ts): return (ts.diff().dt.total_seconds() < 0).cumsum().to_numpy()
def ser(o, c): return o.drop_duplicates("ts_utc").set_index("ts_utc")[c]
def run_span(s):
    s = s.reset_index(drop=True); g = s.ne(s.shift()).cumsum(); sz = g.value_counts()
    pos = np.flatnonzero((g == sz.idxmax()).to_numpy()); return int(pos[0]), int(pos[-1]), int(sz.max())

p = load_pack(sys.argv[1])
ref = [s for s, o in p.obs.items() if seg_ids(o["ts_utc"]).max() == 0]   # single-clock-regime stations
print("reference stations (no backward clock step):", len(ref), "of", len(p.obs))

print("\n== A. clock events in weather files (file order)")
for sid, o in p.obs.items():
    ts = o["ts_utc"]; st = ts.diff().dt.total_seconds().div(60)
    if st.dropna().empty: continue
    for i, v in st[st.notna() & (st != st.mode().iloc[0])].items():
        print(f" {sid} row {i}: {ts.iloc[i-1]} -> {ts.iloc[i]} (step {v:g} min)")
    seg = seg_ids(ts)
    if seg.max() > 0:
        for s in range(seg.max() + 1):
            t = ts[seg == s]; print(f"   segment {s}: rows={len(t)} {t.iloc[0]} .. {t.iloc[-1]}")

G = {sid: parse_gps(g) for sid, g in p.gps_paths.items()}
G = {k: v for k, v in G.items() if not v.empty}

print("\n== B. GPS clock events and gaps (RMC, file order)")
for sid, df in G.items():
    r = df[df.kind == "RMC"].reset_index(drop=True)
    d = r["logger"].diff().dt.total_seconds().div(60)
    for i in np.flatnonzero(((d < 0) | (d > 90)).to_numpy()):
        print(f" {sid}: logger {r.logger[i-1]} -> {r.logger[i]} | GPS UTC {r.gps[i-1]} -> {r.gps[i]}")

print("\n== C. GHI first-nonzero time vs reference-station median (minutes; per clock segment, full days only)")
def onsets(o):
    seg = seg_ids(o["ts_utc"]); t = o["ts_utc"]
    d = pd.DataFrame({"seg": seg, "day": t.dt.date, "mod": t.dt.hour * 60 + t.dt.minute, "g": o["ghi_wm2"]})
    out = {}
    for (s, day), g in d.groupby(["seg", "day"]):
        if len(g) >= 130 and (g["g"] > 0).any(): out[(s, day)] = int(g.loc[g["g"] > 0, "mod"].min())
    return out
if all("ghi_wm2" in p.obs[s].columns for s in p.obs):
    on = {s: onsets(o) for s, o in p.obs.items()}
    for sid in p.obs:
        diffs = {}
        for (s, day), v in on[sid].items():
            others = [on[r][(0, day)] for r in ref if r != sid and (0, day) in on[r]]
            if len(others) >= 2: diffs.setdefault(s, []).append(v - np.median(others))
        for s, dl in sorted(diffs.items()):
            print(f" {sid} segment {s}: median={np.median(dl):.0f} min, n_days={len(dl)}")

print("\n== D. long identical runs (display filter, not a rule)")
skip = {"rain_mm", "ghi_wm2"}
runs = {(sid, c): run_span(o[c]) for sid, o in p.obs.items() for c in CHANNELS if c in o.columns and c not in skip}
for c in sorted({k[1] for k in runs}):
    med = float(np.median([v[2] for k, v in runs.items() if k[1] == c]))
    for (sid, cc), (a, b, n) in runs.items():
        if cc != c or n < 4 * med: continue
        o = p.obs[sid]; x = o[c]
        out = x.drop(x.index[a:b + 1]).dropna()
        t0, t1 = o["ts_utc"].iloc[a], o["ts_utc"].iloc[b]
        rat = []
        for r in ref:
            if r == sid or c not in p.obs[r].columns: continue
            s = ser(p.obs[r], c)
            inw, ow = s[(s.index >= t0) & (s.index <= t1)], s[(s.index < t0) | (s.index > t1)]
            if len(inw) > 10 and ow.std() > 0: rat.append(inw.std() / ow.std())
        print(f" {sid} {c}: {t0} .. {t1} ({n} rows); stuck value at {float((out < x.iloc[a]).mean() * 100):.0f}th pct of own "
              f"other readings; reference std(window)/std(outside) median={np.median(rat) if rat else float('nan'):.2f} (n={len(rat)})")

print("\n== E. rh_pct above 100: window and offset vs reference median (difference-of-differences)")
for sid, o in p.obs.items():
    if "rh_pct" not in o.columns: continue
    idx = np.flatnonzero((o["rh_pct"] > 100).to_numpy())
    if not len(idx): continue
    t0, t1 = o["ts_utc"].iloc[idx[0]], o["ts_utc"].iloc[idx[-1]]
    s = ser(o, "rh_pct")
    refm = pd.concat([ser(p.obs[r], "rh_pct") for r in ref if r != sid and "rh_pct" in p.obs[r].columns], axis=1).median(axis=1)
    dd = (s - refm).dropna()
    parts = {"before": dd[dd.index < t0], "window": dd[(dd.index >= t0) & (dd.index <= t1)], "after": dd[dd.index > t1]}
    print(f" {sid}: window {t0} .. {t1}, rows>100 = {len(idx)} of {int(((o['ts_utc'] >= t0) & (o['ts_utc'] <= t1)).sum())}")
    print("   median(rh - reference median):", {k: (round(float(v.median()), 1) if len(v) else None) for k, v in parts.items()})

print("\n== F. GPS: offset spread (sec), position scatter and metadata agreement (metres)")
st = p.stations
for sid, df in G.items():
    r = df[df.kind == "RMC"]
    good = r[r["ck"] & (r["status"] == "A")]
    if good.empty: print(f" {sid}: no valid-A RMC"); continue
    off = (good["logger"] - good["gps"]).dt.total_seconds().dropna()
    for k, g in off.groupby((off / 60).round()):
        print(f" {sid} offset~{int(k)} min: n={len(g)} sec min/median/max = {g.min():.0f}/{g.median():.0f}/{g.max():.0f}")
    la, lo = good["lat"].median(), good["lon"].median()
    dg = hav(la, lo, good["lat"], good["lon"])
    bad = r[~r["ck"]]; db = hav(la, lo, bad["lat"], bad["lon"]) if len(bad) else np.array([])
    row = st[st["station_id"].str.strip() == sid] if "station_id" in st.columns else st.iloc[0:0]
    try:
        md = float(hav(la, lo, float(row["lat"].iloc[0]), float(row["lon"].iloc[0])))
        el = float(df.loc[df.kind == "GGA", "alt"].median() - float(row["elevation_m"].iloc[0]))
    except Exception: md = el = float("nan")
    nsat = df.loc[df.kind == "GGA", "nsat"]
    print(f"   good-fix scatter m: median={np.nanmedian(dg):.0f} p95={np.nanpercentile(dg, 95):.0f} max={np.nanmax(dg):.0f} | "
          f"bad-cksum RMC n={len(bad)} max={np.nanmax(db) if len(db) else float('nan'):.0f} | "
          f"GPS median vs stations.csv m={md:.0f} | GGA alt - elevation_m m={el:.0f} | nsat min/median={nsat.min():.0f}/{nsat.median():.0f}")