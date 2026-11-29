import numpy as np, pandas as pd
from clock import analyse_station, fmt

def make(n=1440):
    rng = np.random.default_rng(0)
    ts = pd.date_range("2030-01-01", periods=n, freq="10min", tz="UTC")
    return pd.DataFrame({"ts_utc": ts, "temp_c": rng.normal(size=n).round(3), "wind_kmh": rng.normal(10, 2, n).round(2)})

def gps(true, off):
    h = pd.date_range(true.ts_utc.iloc[0], true.ts_utc.iloc[-1], freq="1h", tz="UTC")
    o = np.array([off(t) for t in h], dtype=float)
    return pd.DataFrame({"logger": h + pd.to_timedelta(o + 1, unit="s"), "kind": "RMC", "ck": True, "status": "A", "gps": h})

true = make()
# 1 clean
r = analyse_station("T", true.copy(), gps(true, lambda t: 0)); assert r["flags"] == []
# 2 backward 3 h
for sign, cut in ((-1, 700), (+1, 900)):                        # backward step, then forward step
    o = true.copy(); tc = true.ts_utc[cut]
    o.loc[cut:, "ts_utc"] = o.loc[cut:, "ts_utc"] + sign * pd.Timedelta(hours=3)
    r = analyse_station("T", o, gps(true, lambda t: sign * 10800 if t >= tc else 0))
    f = r["flags"]; assert len(f) == 1 and f[0]["action"] == "correct" and f[0]["start_utc"] == fmt(tc), f
    assert (r["corr"] == true.ts_utc).all()
# 3 same backward fault without GPS: shift is assumed, so action must be exclude
o = true.copy(); o.loc[700:, "ts_utc"] -= pd.Timedelta(hours=3)
r = analyse_station("T", o, None); assert r["flags"][0]["action"] == "exclude" and (r["corr"] == true.ts_utc).all()
# 4 gap of 20 rows
o = true.drop(index=range(500, 520)).reset_index(drop=True)
f = analyse_station("T", o, gps(true, lambda t: 0))["flags"]
assert len(f) == 1 and f[0]["start_utc"] == fmt(true.ts_utc[500]) and f[0]["end_utc"] == fmt(true.ts_utc[519])
# 5 replay of rows 100-159 appended at the end
o = pd.concat([true, true.iloc[100:160]], ignore_index=True)
f = analyse_station("T", o, gps(true, lambda t: 0))["flags"]
assert len(f) == 1 and f[0]["action"] == "correct" and f[0]["start_utc"] == fmt(true.ts_utc[100])
# 6 degenerate inputs must not crash
analyse_station("T", true[["ts_utc"]].copy(), None); analyse_station("T", true.iloc[:2].copy(), None)
print("all clock tests passed")