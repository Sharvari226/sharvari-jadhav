import numpy as np, pandas as pd
import policy, plaus
policy.ACTIONS.update({"bound:rh_pct:high": None, "step:pressure_hpa": None, "meta:position": None})
def frame(vals, c="rh_pct"):
    ts = pd.date_range("2030-01-01", periods=len(vals), freq="10min", tz="UTC")
    return pd.DataFrame({"ts_utc": ts, c: np.asarray(vals, float)})

def fmt(t): return t.strftime("%Y-%m-%d %H:%M")

# ---- bounds
rng = np.random.default_rng(0)
v = rng.uniform(40, 95, 500); v[10] = 100.0                      # exactly 100 is legal
o = frame(v); assert plaus.check_bounds("T", o, o["ts_utc"], 600.0) == []
d = frame(rng.uniform(0, 360, 200), "wind_dir_deg"); d.loc[5, "wind_dir_deg"] = 360.0
assert plaus.check_bounds("T", d, d["ts_utc"], 600.0) == []      # 360 allowed

v2 = v.copy(); v2[100:103] = 101.5; v2[106:108] = 103; v2[300] = 100.4
o = frame(v2); c = plaus.check_bounds("T", o, o["ts_utc"], 600.0)
assert len(c) == 2 and c[0]["action"] == "exclude" and c[0]["issue"].startswith("unreviewed: "), c  # 100-107 merged; 300 separate   # 100-107 merged (gap <= 1 h); 300 separate
assert c[0]["start_utc"] == fmt(o["ts_utc"][100]) and c[0]["end_utc"] == fmt(o["ts_utc"][107]), c

policy.ACTIONS["bound:rh_pct:high"] = "correct"
c = plaus.check_bounds("T", o, o["ts_utc"], 600.0); assert "correction:" in c[0]["note"] and c[0]["action"] == "correct"
policy.ACTIONS["bound:rh_pct:high"] = "keep"
assert plaus.check_bounds("T", o, o["ts_utc"], 600.0)[0]["action"] == "keep"
policy.ACTIONS["bound:rh_pct:high"] = None

r = frame(np.r_[np.zeros(50), [-0.2, -0.2], np.zeros(50)], "rain_mm")
policy.ACTIONS["bound:rain_mm:low"] = "correct"
refused = False
try: plaus.check_bounds("T", r, r["ts_utc"], 600.0)
except ValueError: refused = True
assert refused, "correct without a defined method must be refused"
policy.ACTIONS["bound:rain_mm:low"] = None

# ---- level shift
def station(off, seed, n=1500, shift=None):
    t = np.arange(n)
    common = 10 + 5 * np.sin(2 * np.pi * t / 144) + np.cumsum(np.random.default_rng(99).normal(0, .05, n))
    x = common + off + np.random.default_rng(seed).normal(0, .3, n)
    if shift: a, b, dlt = shift; x[a:b] += dlt
    return frame(x, "temp_c")

def run(A, others):
    return plaus.check_level_shift("A", A, A["ts_utc"], 600.0, {k: (d, d["ts_utc"]) for k, d in others.items()})

n = 4000
oth = {chr(66 + i): station(i - 2, 10 + i, n=n) for i in range(5)}
t_end = station(0, 1, n=n)["ts_utc"].max()
def tab(A, others, ch="temp_c"):
    obs = {"A": A, **others}; return plaus.step_table(obs, {k: v["ts_utc"] for k, v in obs.items()}, ch)
f = plaus.check_step("A", tab(station(2, 1, n=n, shift=(1800, n, 6.0)), oth), "temp_c", t_end)
assert len(f) == 1 and f[0]["key"] == "step:temp_c", f
d0 = station(0, 1, n=n)["ts_utc"][1800].normalize()
assert abs((pd.Timestamp(f[0]["start_utc"], tz="UTC") - d0).days) <= 1, f
assert plaus.check_step("A", tab(station(2, 1, n=n), oth), "temp_c", t_end) == [], "clean"
assert plaus.check_step("A", tab(station(2, 1, n=n, shift=(1500, 2100, 6.0)), oth), "temp_c", t_end) == [], "returns to baseline: not a persistent step"
assert plaus.check_step("A", tab(station(2, 1, n=n, shift=(1800, n, 6.0)), dict(list(oth.items())[:2])), "temp_c", t_end) == [], "needs >= 5 stations"
oth = {"B": station(0, 2), "C": station(-3, 3), "D": station(5, 4)}
assert run(station(2, 1), oth) == [], "clean, different fixed offsets"
A = station(2, 1, shift=(600, 900, 6.0)); c = run(A, oth)
assert len(c) == 1 and c[0]["channel"] == "temp_c" and c[0]["action"] == "exclude" and c[0]["issue"].startswith("unreviewed: "), c
ts = A["ts_utc"]; slack = pd.Timedelta(minutes=10 * 36)
assert ts[600] - slack <= pd.Timestamp(c[0]["start_utc"], tz="UTC") <= ts[600] + slack, c
assert ts[899] - slack <= pd.Timestamp(c[0]["end_utc"], tz="UTC") <= ts[899] + slack, c
assert run(station(2, 1, shift=(600, 648, 6.0)), oth) == [], "8 h shift is below the minimum duration"
assert run(station(2, 1, shift=(600, 900, 6.0)),
           {"B": station(0, 2, shift=(600, 900, 6.0)), "C": station(-3, 3, shift=(600, 900, 6.0)),
            "D": station(5, 4, shift=(600, 900, 6.0))}) == [], "shift shared by every station is weather"
assert run(station(2, 1, shift=(600, 900, 6.0)), {"B": oth["B"]}) == [], "needs >= 2 references"
assert run(station(22, 1), oth) == [], "constant offset from row 0 is invisible by design"
# ---- one incident across 4.5 h; widening to the shifted stretch; a short spike is not widened
v3 = np.random.default_rng(5).uniform(40, 95, 500); v3[100:103] = 101.5; v3[130:133] = 101.5; v3[300] = 101.5
o3 = frame(v3); c3 = plaus.check_bounds("T", o3, o3["ts_utc"], 600.0)
assert len(c3) == 2 and c3[0]["start_utc"] == fmt(o3["ts_utc"][100]) and c3[0]["end_utc"] == fmt(o3["ts_utc"][132]), c3

def rh_station(off, seed, shift=None, over=None, n=1500):
    t = np.arange(n)
    common = 40 + 10 * np.sin(2 * np.pi * t / 144) + np.cumsum(np.random.default_rng(98).normal(0, .1, n))
    x = common + off + np.random.default_rng(seed).normal(0, .5, n)
    if shift: x[shift[0]:shift[1]] += shift[2]
    if over: x[over[0]:over[1]] = np.maximum(x[over[0]:over[1]], 101.5)
    return frame(x, "rh_pct")
refs = {"B": rh_station(0, 2), "C": rh_station(-5, 3), "D": rh_station(5, 4)}
oth = {k: (d, d["ts_utc"]) for k, d in refs.items()}
tol = pd.Timedelta(minutes=80)
A = rh_station(2, 1, shift=(600, 900, 45.0), over=(650, 851)); ts = A["ts_utc"]
c = plaus.check_bounds("A", A, ts, 600.0); assert len(c) == 1, c
e = plaus.extend_bounds("A", A, ts, 600.0, oth, c)
assert abs(pd.Timestamp(e[0]["start_utc"], tz="UTC") - ts[600]) <= tol and abs(pd.Timestamp(e[0]["end_utc"], tz="UTC") - ts[899]) <= tol, e
A = rh_station(2, 1, over=(650, 653)); ts = A["ts_utc"]
c = plaus.check_bounds("A", A, ts, 600.0); before = (c[0]["start_utc"], c[0]["end_utc"])
e = plaus.extend_bounds("A", A, ts, 600.0, oth, c); assert (e[0]["start_utc"], e[0]["end_utc"]) == before, "a 3-reading spike must not be widened"
print("all plaus tests passed")