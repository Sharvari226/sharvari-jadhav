from __future__ import annotations
import numpy as np, pandas as pd
from clock import F
from stuck import usable_series
import policy

MERGE_HOURS = 1.0        # policy: violations closer than this belong to one incident
ROLL_HOURS = 6.0         # policy: smoothing window for the station-minus-reference residual
K_SIGMA = 5.0            # policy: robust sigmas the smoothed residual must leave its baseline by
MIN_SHIFT_HOURS = 12.0   # policy: shorter offsets are not reported (inversions, local weather)
SHIFT_CHANNELS = ("temp_c", "rh_pct", "pressure_hpa")
BOUNDS = {"rh_pct": (0, 100), "wind_kmh": (0, None), "wind_dir_deg": (0, 360),
          "rain_mm": (0, None), "ghi_wm2": (0, None)}

def cand(key, sid, ch, t0, t1, issue, note, legs, correct_how=None):
    act = policy.ACTIONS.get(key)
    if act not in (None, "exclude", "correct", "keep"):
        raise ValueError(f"policy.ACTIONS[{key!r}] must be exclude, correct, keep or None")
    if act == "correct":
        if not correct_how:
            raise ValueError(f"policy chooses 'correct' for {key!r} but no defensible correction is defined")
        note = note.rstrip(".") + f"; correction: {correct_how}."
    f = F(sid, ch, t0, t1, issue, act or "?", note, legs)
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