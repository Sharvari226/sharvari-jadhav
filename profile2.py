import re, sys
from collections import Counter
from pack_io import load_pack

def mask(s): return re.sub(r"\d", "9", s)

def cksum_ok(line):
    m = re.search(r"\$([^*]*)\*([0-9A-Fa-f]{2})", line)
    if not m: return None
    x = 0
    for b in m.group(1).encode("ascii", "replace"): x ^= b
    return x == int(m.group(2), 16)

# only channels with definitional bounds; no tuned thresholds
BOUNDS = {"rh_pct": (0, 100), "wind_kmh": (0, None), "wind_dir_deg": (0, 360),
          "rain_mm": (0, None), "ghi_wm2": (0, None)}

p = load_pack(sys.argv[1])

for sid, o in p.obs.items():
    print(f"\n[{sid}] TIMESTAMPS")
    d = o["ts_utc"].diff().dt.total_seconds().div(60).dropna().round().astype(int)
    modal = d.mode().iloc[0]
    odd = Counter(d[d != modal])
    print(" modal step (min):", modal, "| non-modal steps:", sum(odd.values()),
          "| sizes:", odd.most_common(10))
    print(" backward-step row indices:", [int(i) for i in d.index[d < 0]][:10])
    print(" CHANNELS")
    for c in o.columns[1:]:
        s = o[c].dropna()
        if s.empty: print(f"  {c}: empty"); continue
        vc = s.value_counts()
        run = int((s.ne(s.shift())).cumsum().value_counts().max())
        lo, hi = BOUNDS.get(c, (None, None))
        oob = None
        if c in BOUNDS:
            oob = int((s < lo).sum() + ((s > hi).sum() if hi is not None else 0))
        print(f"  {c}: distinct={len(vc)} top_share={vc.iloc[0]/len(s):.3f} "
              f"longest_run={run} zeros={int((s==0).sum())} out_of_bounds={oob}")

for sid, g in p.gps_paths.items():
    lines = g.read_bytes().decode("ascii", "replace").splitlines()
    pre, post, ck = Counter(), Counter(), Counter()
    rmc_status, gga_q, nfields = Counter(), Counter(), Counter()
    for ln in lines:
        i = ln.find("$")
        pre[mask(ln[:i])] += 1
        m = re.search(r"\*[0-9A-Fa-f]{2}(.*)$", ln)
        post[mask(m.group(1)) if m else "<no checksum>"] += 1
        ck[cksum_ok(ln)] += 1
        body = ln[i:].split("*")[0].split(",")
        t = body[0][3:6] if len(body) else ""
        nfields[(t, len(body))] += 1
        if t == "RMC" and len(body) > 2: rmc_status[body[2]] += 1
        if t == "GGA" and len(body) > 6: gga_q[body[6]] += 1
    print(f"\n[{sid}] GPS")
    print(" prefix shapes:", pre.most_common(3), "| suffix shapes:", post.most_common(3))
    print(" checksum valid/invalid/absent:", dict(ck))
    print(" RMC status:", dict(rmc_status), "| GGA fix quality:", dict(gga_q))
    print(" field counts by type:", dict(nfields))