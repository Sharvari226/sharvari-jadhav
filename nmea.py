import re
import numpy as np, pandas as pd

LINE = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}),\s*(\$[^*]*)\*([0-9A-Fa-f]{2})")

def deg(v, hemi):
    try: x = float(v)
    except ValueError: return np.nan
    d = int(x // 100); out = d + (x - 100 * d) / 60
    return -out if hemi in ("S", "W") else out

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