from __future__ import annotations
import numpy as np, pandas as pd
from clock import F, fmt
from stuck import usable_series
import policy

MERGE_HOURS = 6.0        # policy: raised from 1.0 AFTER seeing S05's RH readings 80 min apart; chosen equal to ROLL_HOURS so the module has one time scale; any value above ~1.4 h gives the same result on this pack       # policy: violations closer than this belong to one incident
ROLL_HOURS = 6.0         # policy: smoothing window for the station-minus-reference residual
K_SIGMA = 5.0            # policy: robust sigmas the smoothed residual must leave its baseline by
MIN_SHIFT_HOURS = 12.0   # policy: shorter offsets are not reported (inversions, local weather)
SHIFT_CHANNELS = ("temp_c", "rh_pct", "pressure_hpa")
BOUNDS = {"rh_pct": (0, 100), "wind_kmh": (0, None), "wind_dir_deg": (0, 360),
          "rain_mm": (0, None), "ghi_wm2": (0, None)}

def cand(key, sid, ch, t0, t1, issue, note, legs, correct_how=None):
    act, reviewed = policy.resolve(key)
    if act == "correct":
        if not correct_how:
            raise ValueError(f"policy chooses 'correct' for {key!r} but no defensible correction is defined")
        note = note.rstrip(".") + f"; correction: {correct_how}."
    if not reviewed:
        issue = policy.UNREVIEWED_PREFIX + issue
        note = note.rstrip(".") + "; auto-flagged by default policy, not reviewed."
    f = F(sid, ch, t0, t1, issue, act, note, legs)
    f["key"] = key
    return f

def spans(slot, max_gap):
    """Group sorted slot numbers into (first, last) positions; entries <= max_gap slots apart share an incident."""
    if len(slot) == 0: return []
    cut = np.flatnonzero(np.diff(slot) > max_gap)
    return list(zip(np.r_[0, cut + 1], np.r_[cut, len(slot) - 1]))

def slots_of(idx, step):
    return np.round(np.asarray((idx - idx[0]).total_seconds()) / step).astype(int)

def check_bounds(sid, o, corr, step):
    out = []
    if not np.isfinite(step): return out
    gap = max(1, int(round(MERGE_HOURS * 3600 / step)))
    for c, (lo, hi) in BOUNDS.items():
        if c not in o.columns: continue
        s = usable_series(o, corr, c).dropna()
        if s.empty: continue
        v, slot = s.to_numpy(float), slots_of(s.index, step)
        high = (v > hi) if hi is not None else np.zeros(len(v), bool)
        for side, m, lim in (("low", v < lo, lo), ("high", high, hi)):
            idx = np.flatnonzero(m)
            for i0, i1 in spans(slot[idx], gap):
                rows = idx[i0:i1 + 1]
                exc = float(np.max(np.abs(v[rows] - lim)))
                how = ("values above 100 are replaced by 100 in a separate corrected series and the raw readings are left unchanged"
                       if (c, side) == ("rh_pct", "high") else None)
                out.append(cand(f"bound:{c}:{side}", sid, c, s.index[rows[0]], s.index[rows[-1]],
                                f"{c} outside physical limits",
                                f"{c} was {'above' if side == 'high' else 'below'} its physical limit of {lim:g} "
                                f"in {len(rows)} readings, by up to {exc:.3g}, which a working sensor cannot report.",
                                ["definitional limit"], how))
    return out

def check_level_shift(sid, o, corr, step, others):
    out = []
    if not np.isfinite(step): return out
    w = max(3, int(round(ROLL_HOURS * 3600 / step)))
    win = f"{int(round(ROLL_HOURS * 60))}min"
    for c in SHIFT_CHANNELS:
        if c not in o.columns: continue
        s = usable_series(o, corr, c).dropna()
        refs = [usable_series(o2, c2, c).dropna() for o2, c2 in others.values() if c in o2.columns]
        refs = [x - x.median() for x in refs if len(x)]   # remove each reference's own fixed offset (elevation, exposure)
        if len(s) < 10 * w or len(refs) < 2: continue
        R = pd.concat(refs, axis=1)
        ref = R.median(axis=1).where(R.notna().sum(axis=1) >= 2)
        r = ((s - s.median()) - ref).dropna()             # station anomaly minus reference anomaly                           # station minus reference median
        if len(r) < 10 * w: continue
        base = float(r.median()); sig = 1.4826 * float((r - base).abs().median())
        if not sig > 0: continue
        dev = r.rolling(win, center=True, min_periods=max(2, w // 2)).median() - base
        idx = np.flatnonzero((dev.abs() > K_SIGMA * sig).to_numpy())
        slot = slots_of(r.index, step)
        for i0, i1 in spans(slot[idx], w):
            rows = idx[i0:i1 + 1]
            t0, t1 = r.index[rows[0]], r.index[rows[-1]]
            hours = (t1 - t0).total_seconds() / 3600 + step / 3600
            if hours < MIN_SHIFT_HOURS: continue
            inside = float(r.iloc[rows[0]:rows[-1] + 1].median()) - base
            out.append(cand(f"shift:{c}", sid, c, t0, t1, f"{c} offset from reference stations changed",
                            f"{c} sat {abs(inside):.3g} {'above' if inside > 0 else 'below'} its usual offset from the other stations "
                            f"(robust scatter {sig:.2g}) for {hours:.3g} h, a change they did not share; edges are approximate to the {ROLL_HOURS:g} h smoothing window.",
                            ["station vs reference residual"]))
    return out

STEP_WINDOW_DAYS = 3     # policy: days compared on each side of a candidate step
STEP_Z = 6.0             # policy: robust sigmas above the network's own spread of step statistics
STEP_MIN_Z = 3.0         # policy: floor, so a degenerate network cannot make small steps significant
STEP_MIN_STATIONS = 5    # policy: fewer stations cannot give a meaningful network spread
UNITS = {"temp_c": "degC", "rh_pct": "% RH", "pressure_hpa": "hPa"}

def daily_anoms(o, corr, c):
    s = usable_series(o, corr, c).dropna()
    if s.empty: return None
    d = s.resample("1D").median().dropna()
    return (d - d.median()) if len(d) else None

def best_step(d):
    v = d.to_numpy(float); W = STEP_WINDOW_DAYS
    if len(v) < 4 * W: return None
    stat = [abs(np.median(v[i:i + W]) - np.median(v[i - W:i])) for i in range(W, len(v) - W + 1)]
    k = int(np.argmax(stat)) + W
    mad = lambda x: 1.4826 * float(np.median(np.abs(x - np.median(x))))
    step = float(np.median(v[k:]) - np.median(v[:k]))
    sc = max(mad(v[:k]), mad(v[k:]), 1e-9)
    tail = float(np.median(v[-W:]) - np.median(v[k:k + W]))
    return {"start": d.index[k], "step": step, "z": abs(step) / sc, "persists": abs(tail) < 0.5 * abs(step)}

def step_table(obs, corrs, c):
    D = {}
    for sid, o in obs.items():
        if c in o.columns:
            d = daily_anoms(o, corrs[sid], c)
            if d is not None: D[sid] = d
    if len(D) < STEP_MIN_STATIONS: return {}
    M = pd.DataFrame(D).sort_index(); out = {}
    for sid in M.columns:
        r = best_step((M[sid] - M.drop(columns=sid).median(axis=1)).dropna())
        if r: out[sid] = r
    return out

def check_step(sid, tab, c, t_end):
    if sid not in tab or len(tab) < STEP_MIN_STATIONS: return []
    z = np.array([v["z"] for v in tab.values()])
    thr = max(STEP_MIN_Z, float(np.median(z) + STEP_Z * 1.4826 * np.median(np.abs(z - np.median(z)))))
    r = tab[sid]
    if r["z"] <= thr or not r["persists"]: return []
    top = max(v["z"] for k, v in tab.items() if k != sid)
    return [cand(f"step:{c}", sid, c, r["start"], t_end, f"{c} stepped relative to the other stations and stayed shifted",
                 f"{c} moved {r['step']:+.3g} {UNITS.get(c, '')} against the other stations on {r['start']:%Y-%m-%d} (dated to the day) "
                 f"and stayed there to the end of the record, {r['z']:.1f} times its own day-to-day scatter against at most {top:.1f} "
                 f"for any other station, so this is a change the rest of the network did not share.",
                 ["station vs reference step"])]

def _anomaly_residual(o, corr, others, c):
    s = usable_series(o, corr, c).dropna()
    refs = [usable_series(o2, c2, c).dropna() for o2, c2 in others.values() if c in o2.columns]
    refs = [x - x.median() for x in refs if len(x)]
    if len(s) < 10 or len(refs) < 2: return None
    R = pd.concat(refs, axis=1)
    ref = R.median(axis=1).where(R.notna().sum(axis=1) >= 2)
    return ((s - s.median()) - ref).dropna()

def extend_bounds(sid, o, corr, step, others, flags):
    """Widen each bounds flag on a shift channel to where the station's offset from the others began and ended."""
    for f in flags:
        c = f["channel"]
        if not f.get("key", "").startswith("bound:") or c not in SHIFT_CHANNELS: continue
        r = _anomaly_residual(o, corr, others, c)
        if r is None: continue
        t0, t1 = pd.Timestamp(f["start_utc"], tz="UTC"), pd.Timestamp(f["end_utc"], tz="UTC")
        if (t1 - t0).total_seconds() / 3600 + step / 3600 < MIN_SHIFT_HOURS:
            continue
        inside = r[(r.index >= t0) & (r.index <= t1)]; outside = r[(r.index < t0) | (r.index > t1)]
        if len(inside) < 3 or len(outside) < 10: continue
        base, lvl = float(outside.median()), float(inside.median())
        sig = 1.4826 * float((outside - base).abs().median())
        if not sig > 0 or abs(lvl - base) <= STEP_MIN_Z * sig: continue
        mid = (base + lvl) / 2
        on = ((lvl - base) * (r.rolling("60min", center=True, min_periods=3).median() - mid) > 0).to_numpy()
        i0 = int(r.index.searchsorted(t0)); i1 = int(r.index.searchsorted(t1, side="right")) - 1
        if i0 >= len(r) or i1 < 0: continue
        a, b = i0, i1
        while a > 0 and on[a - 1]: a -= 1
        while b < len(r) - 1 and on[b + 1]: b += 1
        n0, n1 = min(t0, r.index[a]), max(t1, r.index[b])
        if n0 == t0 and n1 == t1: continue
        before, after = (t0 - n0).total_seconds() / 3600, (n1 - t1).total_seconds() / 3600
        f["start_utc"], f["end_utc"] = fmt(n0), fmt(n1)
        f["note"] = (f["note"].rstrip().rstrip(".") + f"; the station's offset from the other stations began {before:.3g} h before the first "
                     f"and ended {after:.3g} h after the last such reading, so the interval is widened to match.")
    return flags

