import numpy as np, pandas as pd
from stuck import find_stuck

def make(seed, n=3000):
    rng = np.random.default_rng(seed)
    ts = pd.date_range("2030-01-01", periods=n, freq="10min", tz="UTC")
    return pd.DataFrame({"ts_utc": ts, "temp_c": rng.normal(10, 2, n).round(1),
                         "rh_pct": rng.normal(70, 10, n).round(0),
                         "pressure_hpa": (850 + np.cumsum(rng.normal(0, .1, n))).round(1),
                         "wind_kmh": rng.gamma(2, 3, n).round(1),
                         "wind_dir_deg": rng.integers(0, 360, n).astype(float)})

def run(A, B, C):
    return find_stuck("A", A, A["ts_utc"], 600.0, {"B": (B, B["ts_utc"]), "C": (C, C["ts_utc"])})

def freeze(d, c, v=None, a=1000, b=1299):
    d.loc[a:b, c] = d.loc[a, c] if v is None else v

def fresh(k): return [make(s) for s in (k, k + 1, k + 2)]

A, B, C = fresh(1)
assert run(A, B, C) == [], "clean"

A, B, C = fresh(1); freeze(A, "temp_c")                                   # 1. interior value, neighbours vary
f = run(A, B, C)
assert len(f) == 1 and f[0]["channel"] == "temp_c" and f[0]["action"] == "exclude", f
assert f[0]["start_utc"] == A["ts_utc"][1000].strftime("%Y-%m-%d %H:%M") and \
       f[0]["end_utc"] == A["ts_utc"][1299].strftime("%Y-%m-%d %H:%M"), f

A, B, C = fresh(1)                                                         # 2. interior value, neighbours flat too
for d in (A, B, C): freeze(d, "temp_c")
f = run(A, B, C)
assert len(f) == 1 and f[0]["action"] == "exclude" and "network-wide" in f[0]["issue"], f

A, B, C = fresh(1)                                                         # 3. whole logger frozen
for c in ("temp_c", "rh_pct", "pressure_hpa", "wind_kmh", "wind_dir_deg"): freeze(A, c)
f = run(A, B, C); assert f and all(x["channel"] == "all" and x["action"] == "exclude" for x in f), f

A, B, C = fresh(1); freeze(A, "temp_c", b=1004)                            # 4. under one hour
assert run(A, B, C) == []

A, B, C = fresh(1); rng = np.random.default_rng(7)                         # 5. natural calm blocks of zeros
for d in (A, B, C):
    w = rng.gamma(2, 3, len(d)).round(1); i = 0
    while i < len(w):
        if rng.random() < .02:
            k = rng.geometric(1 / 30); w[i:i + k] = 0; i += k
        i += 1
    d["wind_kmh"] = w
assert run(A, B, C) == [], run(A, B, C)

A, B, C = fresh(11)                                                        # 6. calm at A and neighbours -> keep
for d in (A, B, C): freeze(d, "wind_kmh", 0.0)
f = run(A, B, C); assert len(f) == 1 and f[0]["channel"] == "wind_kmh" and f[0]["action"] == "keep", f

A, B, C = fresh(11); freeze(A, "wind_kmh", 0.0)                            # 7. calm at A only -> exclude
f = run(A, B, C)
assert len(f) == 1 and f[0]["action"] == "exclude" and "limit" in f[0]["issue"], f

A, B, C = fresh(21)                                                        # 8. direction flat while calm, shared -> keep
for d in (A, B, C): freeze(d, "wind_kmh", 0.0); freeze(d, "wind_dir_deg")
f = run(A, B, C); assert len(f) == 2 and all(x["action"] == "keep" for x in f), f

A, B, C = fresh(21)                                                        # 9. direction flat, wind blowing, shared -> exclude
for d in (A, B, C): freeze(d, "wind_dir_deg")
f = run(A, B, C)
assert len(f) == 1 and f[0]["channel"] == "wind_dir_deg" and f[0]["action"] == "exclude" and "network-wide" in f[0]["issue"], f

A, B, C = fresh(31); A.loc[1000:1010, "rh_pct"] = 100.0               # 10. limit value no longer than another station's
B.loc[2000:2014, "rh_pct"] = 100.0
assert run(A, B, C) == [], run(A, B, C)
A, B, C = fresh(31); A.loc[1000:1010, "rh_pct"] = 100.0               # 11. nobody else holds it -> still excluded
f = run(A, B, C); assert len(f) == 1 and f[0]["action"] == "exclude" and "limit" in f[0]["issue"], f
print("all stuck tests passed")