import re, sys
from collections import Counter
import numpy as np, pandas as pd
from pack_io import load_pack, CHANNELS

LINE = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}),\s*(\$[^*]*)\*([0-9A-Fa-f]{2})")

def _ts(s):
    try: return pd.Timestamp(s)
    except ValueError: return pd.NaT

def spans(mask):
    m = np.asarray(mask, dtype=np.int8)
    d = np.diff(np.concatenate(([0], m, [0])))
    return list(zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1) - 1))

def longest_run(s):
    s = s.reset_index(drop=True)
    grp = s.ne(s.shift()).cumsum()
    sizes = grp.value_counts()
    pos = np.flatnonzero((grp == sizes.idxmax()).to_numpy())
    return int(pos[0]), int(pos[-1]), int(sizes.max())

def parse_gps(path):
    rows = []
    for n, ln in enumerate(path.read_bytes().decode("ascii", "replace").splitlines()):
        m = LINE.match(ln.strip())
        if not m:
            rows.append((n, pd.NaT, "", False, "", pd.NaT)); continue
        body = m.group(2); f = body.split(",")
        x = 0
        for b in body[1:].encode("ascii", "replace"): x ^= b
        kind = f[0][-3:]
        status = f[2] if kind == "RMC" and len(f) > 2 else ""
        gps = (pd.to_datetime(f[9] + f[1][:6], format="%d%m%y%H%M%S", errors="coerce")
               if kind == "RMC" and len(f) > 9 else pd.NaT)
        rows.append((n, _ts(m.group(1)), kind, x == int(m.group(3), 16), status, gps))
    df = pd.DataFrame(rows, columns=["line", "logger", "kind", "ck_ok", "status", "gps"])
    df["logger"] = pd.to_datetime(df["logger"]); df["gps"] = pd.to_datetime(df["gps"])
    return df

p = load_pack(sys.argv[1])

print("== A. clock events in file order: (row, jump in min beyond one normal step)")
for sid, o in p.obs.items():
    step = o["ts_utc"].diff().dt.total_seconds().div(60)
    if step.dropna().empty: continue
    modal = step.mode().iloc[0]
    ev = step[step.notna() & (step != modal)]
    if len(ev):
        print(f" {sid}: modal={modal:g}", [(int(i), float(v - modal)) for i, v in ev.items()], "rows:", len(o))

print("\n== B. later duplicate-timestamp copies vs first copies")
for sid, o in p.obs.items():
    later = o[o["ts_utc"].duplicated(keep="first")]
    if later.empty: continue
    first = o.drop_duplicates("ts_utc", keep="first").set_index("ts_utc")
    later = later.set_index("ts_utc")
    cols = [c for c in CHANNELS if c in o.columns]
    a = first.loc[later.index, cols]
    eq = {c: round(float((a[c].to_numpy() == later[c].to_numpy()).mean()), 3) for c in cols}
    cr = {c: round(float(pd.Series(a[c].to_numpy()).corr(pd.Series(later[c].to_numpy()))), 3) for c in cols}
    print(f" {sid}: pairs={len(later)}\n   share_identical={eq}\n   correlation={cr}")

print("\n== C. identical-value runs >= 4x network median of per-station longest run (display filter only)")
skip = {"rain_mm", "ghi_wm2"}          # long constant stretches are normal there
runs = {(sid, c): longest_run(o[c]) for sid, o in p.obs.items()
        for c in CHANNELS if c in o.columns and c not in skip}
for c in sorted({k[1] for k in runs}):
    med = float(np.median([v[2] for k, v in runs.items() if k[1] == c]))
    for (sid, cc), (a, b, n) in runs.items():
        if cc == c and n >= 4 * med:
            o = p.obs[sid]
            oth = {k: int(o[k].iloc[a:b + 1].nunique()) for k in CHANNELS if k in o.columns and k != c}
            print(f" {sid} {c}: rows {a}-{b} len={n} (median {med:g}); distinct values in other channels: {oth}")

print("\n== D. rh_pct above 100")
for sid, o in p.obs.items():
    if "rh_pct" not in o.columns: continue
    ex = o["rh_pct"] - 100
    sp = spans((ex > 0).to_numpy())
    if not sp: continue
    bins = pd.cut(ex[ex > 0], [0, 0.5, 2, 5, np.inf]).value_counts().sort_index().tolist()
    print(f" {sid}: n={int((ex > 0).sum())} episodes={len(sp)} "
          f"longest5={sorted([b - a + 1 for a, b in sp], reverse=True)[:5]} "
          f"starts={[int(a) for a, _ in sp][:8]} last_row={int(sp[-1][1])} excess_bins(<=.5,<=2,<=5,>5)={bins}")

print("\n== F. rain: nonzero count, share that are integer multiples of the smallest nonzero, smallest vs network median")
small = {}
for sid, o in p.obs.items():
    if "rain_mm" in o.columns and (o["rain_mm"] > 0).any():
        small[sid] = float(o["rain_mm"][o["rain_mm"] > 0].min())
med_small = float(np.median(list(small.values()))) if small else np.nan
for sid, q in small.items():
    nz = p.obs[sid]["rain_mm"]; nz = nz[nz > 0]
    r = nz / q
    print(f" {sid}: nonzero={len(nz)} multiples={round(float(np.isclose(r, np.round(r), atol=1e-6).mean()), 3)} "
          f"smallest/median_smallest={round(q / med_small, 3)}")

print("\n== E. GPS vs logger clock (offset = logger - GPS, minutes)")
for sid, g in p.gps_paths.items():
    df = parse_gps(g)
    bad = df[~df["ck_ok"]]
    print(f" [{sid}] bad checksum by type={dict(Counter(bad['kind']))} lines={bad['line'].tolist()[:12]}")
    r = df[df["kind"] == "RMC"].copy()
    sp = r["logger"].diff().dt.total_seconds().div(60).round().dropna().astype(int)
    print(f"   RMC logger spacing={Counter(sp.tolist()).most_common(4)} backward={int((sp < 0).sum())}")
    r["off"] = (r["logger"] - r["gps"]).dt.total_seconds().div(60).round()
    for (ck, st), grp in r.groupby(["ck_ok", "status"]):
        print(f"   cksum_ok={ck} status={st or '-'}: n={len(grp)} unparsed={int(grp['off'].isna().sum())} "
              f"offsets={Counter(grp['off'].dropna().astype(int).tolist()).most_common(3)}")
    u = r[r["ck_ok"] & (r["status"] == "A")]["off"].dropna().reset_index(drop=True)
    print(f"   offset changes >1 min at valid-A ordinals: {np.flatnonzero(u.diff().abs().to_numpy() > 1).tolist()[:10]} of {len(u)}")