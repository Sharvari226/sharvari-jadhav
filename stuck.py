from __future__ import annotations
import numpy as np, pandas as pd
from clock import F, resolution

ALPHA = 1e-3        # policy: expected false runs per station-channel
MIN_HOURS = 1.0     # policy: shorter repeats are not reported
K_SMOOTH = 10       # pseudo-observations pulling a value's repeat rate toward the channel's
SKIP = {"rain_mm", "ghi_wm2"}   # long constant stretches are normal (dry spells, night)
# definitional resting values: a flat run AT one of these can be real (wind_dir is handled in find_stuck)
BOUNDARY = {"wind_kmh": (0.0,), "rh_pct": (100.0,)}
def usable_series(o, corr, c):
    ok = (corr.notna() & ~corr.duplicated(keep="first")).to_numpy()
    return pd.Series(o[c].to_numpy(float)[ok], index=pd.DatetimeIndex(corr[ok])).sort_index()

def runs(s, step, res):
    v = s.to_numpy(float); n = len(v)
    new = np.ones(n, bool)
    dt = pd.Series(s.index).diff().dt.total_seconds().to_numpy()
    new[1:] = (v[1:] != v[:-1]) | (np.abs(dt[1:] - step) > res)     # value change or grid break
    starts = np.flatnonzero(new); ends = np.append(starts[1:] - 1, n - 1)
    return starts, ends, ends - starts + 1, v[starts]

def window(s, t0, t1): return s[(s.index >= t0) & (s.index <= t1)].dropna()

def varied(s, t0, t1, step):
    need = max(3, int(0.5 * ((t1 - t0).total_seconds() / step + 1)))
    w = window(s, t0, t1)
    return None if len(w) < need else bool(w.nunique() > 1)

def longest_at(s, step, res, v):
    s = s.dropna()
    if len(s) < 2: return 0
    _, _, L, V = runs(s, step, res)
    m = V == v
    return int(L[m].max()) if m.any() else 0

def find_stuck(sid, o, corr, step, others=None):
    flags, seen = [], set()
    if not np.isfinite(step): return flags
    res = resolution(o["ts_utc"]); others = others or {}
    chans = [c for c in o.columns if c != "ts_utc" and c not in SKIP]
    series = {c: usable_series(o, corr, c) for c in chans}
    min_len = int(np.ceil(MIN_HOURS * 3600 / step))
    for c in chans:
        s = series[c].dropna()
        if len(s) < 50: continue
        starts, ends, L, V = runs(s, step, res)
        dall = np.abs(np.diff(s.to_numpy(float)))
        R = len(L)
        m = L[L <= np.quantile(L, 0.99)].mean()
        p_ch = 1 - 1 / m if m > 1 else 0.0
        u, inv = np.unique(V, return_inverse=True)
        pairs = np.bincount(inv, weights=L - 1.0); opps = np.bincount(inv, weights=L * 1.0)
        for i in np.flatnonzero(L >= min_len):
            po, oo = pairs[inv[i]] - (L[i] - 1), opps[inv[i]] - L[i]
            pv = (po + K_SMOOTH * p_ch) / (oo + K_SMOOTH)
            logexp = np.log(R) + (L[i] - 1) * np.log(max(pv, 1e-12))
            if logexp >= np.log(ALPHA): continue
            t0, t1 = s.index[starts[i]], s.index[ends[i]]
            slots = (t1 - t0).total_seconds() / step + 1
            alive = [a for a in (varied(series[k], t0, t1, step) for k in chans if k != c) if a is not None]
            frozen = bool(alive) and not any(alive)
            refs = []
            for o2, c2 in others.values():
                if c in o2.columns:
                    r = varied(usable_series(o2, c2, c), t0, t1, step)
                    if r is not None: refs.append(r)
            share = float(np.mean(refs)) if refs else None
            flat_nb = share is not None and share < 0.5
            at_limit = float(V[i]) in BOUNDARY.get(c, ())
            if c == "wind_dir_deg" and "wind_kmh" in series:
                w = window(series["wind_kmh"], t0, t1)
                at_limit = len(w) >= 0.5 * slots and bool((w == 0).all())
            ch = "all" if frozen else c
            if (ch, t0, t1) in seen: continue
            seen.add((ch, t0, t1))
            nxt, sharp = ends[i] + 1, False
            if nxt < len(s) and (s.index[nxt] - s.index[ends[i]]).total_seconds() <= step + res:
                sharp = bool((dall < abs(s.iloc[nxt] - s.iloc[ends[i]])).mean() >= 0.99)   # informational leg only
            if at_limit and flat_nb and not frozen:
                issue, action = "long identical readings at a physical limit (also flat at neighbours)", "keep"
                tail = "so this looks like a real shared condition and is kept."
            
            elif at_limit and not frozen:
                net = max([longest_at(usable_series(o2, c2, c), step, res, float(V[i]))
                           for o2, c2 in others.values() if c in o2.columns and c in BOUNDARY] + [0])
                if L[i] <= net: continue     # another station holds this limit value at least as long: normal here
                issue, action = "limit value held unusually long (not confirmed by neighbours)", "exclude"
                tail = "so this physical-limit value is unusually persistent at this station and is excluded."
            elif flat_nb and not frozen:
                issue, action = "flat readings shared with neighbours (possible network-wide fault)", "exclude"
                tail = "so flat values away from any physical limit at several stations point to a shared cause and are excluded."
            else:
                issue, action = ("all channels frozen" if frozen else "sensor stuck (identical readings)"), "exclude"
                tail = "so the readings are treated as a stuck sensor and excluded."
            logger_txt = ("every other channel was flat too, so the logger itself froze" if frozen
                          else "the station's other channels kept varying" if alive else "no other channel could be compared")
            ref_txt = ("no reference station was available" if share is None
                       else f"{int(round(share * len(refs)))} of {len(refs)} reference stations varied")
            note = (f"{c} repeated one value for {int(L[i])} consecutive slots ({L[i] * step / 3600:.3g} h; expected count about "
                    f"10^{logexp / np.log(10):.0f} at this station's own repeat rate), {logger_txt}, and {ref_txt}"
                    f"{', and the series jumped sharply when the run ended' if sharp else ''}, {tail}")
            f = F(sid, ch, t0, t1, issue, action, note,
                  ["repeat rate", "neighbours" if refs else "no neighbours"] + (["sharp restart"] if sharp else []))
            f["key"] = "stuck"
            flags.append(f)
    flags.sort(key=lambda f: f["start_utc"])
    return flags