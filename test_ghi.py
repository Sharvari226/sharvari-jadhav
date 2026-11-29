import numpy as np, pandas as pd
import ghi, policy

utc = lambda *a: pd.DatetimeIndex(list(a), tz="UTC")
e = ghi.solar_elevation(utc("2030-03-20 12:00", "2030-03-20 00:00"), 0.0, 0.0); assert e[0] > 85 and e[1] < -85, e
e = ghi.solar_elevation(utc("2030-03-20 06:00"), 0.0, 90.0); assert e[0] > 85, e          # east longitude: noon earlier in UTC

def make(shift_h=0.0, days=6):
    true = pd.date_range("2030-03-20", periods=days * 144, freq="10min", tz="UTC")
    el = ghi.solar_elevation(true, 20.0, 30.0)
    return pd.DataFrame({"ts_utc": true + pd.Timedelta(hours=shift_h),
                         "ghi_wm2": np.round(900 * np.clip(np.sin(np.radians(el)), 0, None), 1)})

pos = (20.0, 30.0, "test")
chk = lambda o, p=pos: ghi.check_ghi_night("T", o, o["ts_utc"], 600.0, p)
assert chk(make()) == [], "clean"
c = chk(make(3.0)); assert len(c) == 1 and c[0]["action"] == "?", c                       # clock 3 h ahead: one chained incident
o = make(); o.loc[288:300, "ghi_wm2"] = 2.0                                                # one night of +2 W/m2
c = chk(o); assert len(c) == 1 and "up to 2" in c[0]["note"], c
assert chk(make(), None) == [] and chk(make()[["ts_utc"]].copy()) == []                   # no position / no channel
policy.ACTIONS["ghi:night"] = "correct"
refused = False
try: chk(make(3.0))
except ValueError: refused = True
assert refused; policy.ACTIONS["ghi:night"] = None
print("all ghi tests passed")