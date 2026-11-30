from __future__ import annotations
import numpy as np, pandas as pd

MIN_REGIME = 3       # policy: consecutive valid GPS sentences needed to call a clock regime
MIN_GAP_SLOTS = 6    # policy: missing slots before a gap is reported (1 h at 10 min)

def fmt(t):
    return "" if pd.isna(t) else pd.Timestamp(t).strftime("%Y-%m-%d %H:%M")

def F(sid, ch, s, e, issue, action, note, legs=()):
    return dict(station_id=sid, channel=ch, start_utc=fmt(s), end_utc=fmt(e),
                issue=issue, action=action, note=note, legs=list(legs))

def resolution(ts):
    t = ts.dropna()
    return 60.0 if len(t) and (t.dt.second == 0).all() else 1.0

def grid_step(ts, meta_min=None):
    d = ts.diff().dt.total_seconds(); pos = d[d > 0]
    if len(pos) >= 10: return float(pos.mode().iloc[0])
    return float(meta_min) * 60 if meta_min else np.nan

def gps_regimes(g, res):
    empty = pd.DataFrame(columns=["lvl", "n", "t0", "t1", "k0", "k1"])
    if g is None or len(g) == 0: return empty, np.nan
    r = g[g["kind"] == "RMC"].reset_index(drop=True).copy()
    if r.empty: return empty, np.nan
    r["logger"] = pd.to_datetime(r["logger"], utc=True); r["gps"] = pd.to_datetime(r["gps"], utc=True)
    period = r["logger"].diff().dt.total_seconds().pipe(lambda x: x[x > 0]).median()
    ok = r[r["ck"] & (r["status"] == "A") & r["gps"].notna()].copy()
    if ok.empty: return empty, period
    ok["k"] = ok.index
    ok["lvl"] = np.round((ok["logger"] - ok["gps"]).dt.total_seconds() / res) * res
    ok["reg"] = (ok["lvl"].diff() != 0).cumsum()
    reg = ok.groupby("reg").agg(lvl=("lvl", "first"), n=("lvl", "size"), t0=("logger", "first"),
                                t1=("logger", "last"), k0=("k", "first"), k1=("k", "last"))
    reg = reg[reg["n"] >= MIN_REGIME].reset_index(drop=True)
    if reg.empty: return empty, period
    reg["reg"] = (reg["lvl"].diff() != 0).cumsum()      # re-merge neighbours split by dropped glitches    # re-merge neighbours split by dropped glitches
    reg = reg.groupby("reg").agg(lvl=("lvl", "first"), n=("n", "sum"), t0=("t0", "first"),
                                 t1=("t1", "last"), k0=("k0", "first"), k1=("k1", "last"))
    return reg.reset_index(drop=True), period

def regime_levels(ts, d, step, res, reg, period):
    """Per-row GPS offset level (s, logger - GPS); NaN where the regime cannot be placed."""
    n = len(ts); idx = np.arange(n); last = 0; lost = []
    lvl = np.full(n, float(reg["lvl"].iloc[0]))
    off_grid = np.abs(np.nan_to_num(d, nan=step) - step) > res
    prev = ts.shift(1)
    for j in range(1, len(reg)):
        t1 = reg["t1"].iloc[j - 1]; m = int(reg["k0"].iloc[j] - reg["k1"].iloc[j - 1] - 1)
        lo, hi = t1 - pd.Timedelta(seconds=res), t1 + pd.Timedelta(seconds=(m + 1) * period)
        cand = np.flatnonzero(off_grid & ((prev >= lo) & (prev < hi)).to_numpy() & (idx > last))
        if len(cand):
            lvl[cand[0]:] = reg["lvl"].iloc[j]; last = cand[0]
        else:
            inside = np.flatnonzero(((ts >= lo) & (ts < hi)).to_numpy() & (idx > last))
            if len(inside):
                lvl[inside[0]:] = reg["lvl"].iloc[j]; lvl[inside] = np.nan; last = inside[-1]
            else:
                lost.append((t1, hi))
    return lvl, lost

def analyse_station(sid, o, g=None, meta_min=None):
    chans = [c for c in o.columns if c != "ts_utc"]; ts = o["ts_utc"]
    out = {"corr": ts.copy(), "shift": np.zeros(len(o)), "flags": [], "step": np.nan}
    if ts.notna().sum() < 3: return out
    res, step = resolution(ts), grid_step(ts, meta_min)
    if not np.isfinite(step): return out
    out["step"] = step; flags = out["flags"]
    d = ts.diff().dt.total_seconds().to_numpy()
    reg, period = gps_regimes(g, res)
    if len(reg):
        lvl, lost = regime_levels(ts, d, step, res, reg, period); shift = -lvl
        for t1, hi in lost:
            flags.append(F(sid, "all", t1, hi, "clock change not located", "exclude",
                           "GPS reports a clock change here but the weather file shows no matching timestamp step, so this hour needs manual inspection."))
    else:                                    # no GPS: assume continuity across backward steps only
        shift = np.zeros(len(o)); acc = 0.0
        for i in np.flatnonzero(np.nan_to_num(d) < 0):
            acc += step - d[i]; shift[i:] = acc
    corr = ts + pd.to_timedelta(shift, unit="s")
    out["corr"], out["shift"] = corr, shift

    # ---- clock events: runs of constant, non-zero shift
    key = np.where(np.isnan(shift), 1e18, shift)
    rid = np.concatenate(([0], np.cumsum(key[1:] != key[:-1])))
    for r_ in np.unique(rid):
        rows = np.flatnonzero(rid == r_); a, b = int(rows[0]), int(rows[-1]); sh = shift[a]
        if np.isnan(sh):
            flags.append(F(sid, "all", ts.iloc[a], ts.iloc[b], "clock state unresolved", "exclude",
                           f"Rows {a}-{b} fall inside a GPS clock change that could not be placed, so their UTC time is unknown."))
            continue
        if abs(sh) < res: continue
        legs = ["GPS"] if len(reg) else ["assumed continuity"]; restored = None
        if a > 0 and np.isfinite(shift[a - 1]):
            cd = (corr.iloc[a] - corr.iloc[a - 1]).total_seconds(); k = cd / step
            restored = bool(cd > 0 and abs(k - round(k)) * step <= res)
            if restored and len(reg): legs.append("grid restored")
        act = "correct" if ("GPS" in legs and "grid restored" in legs) else "exclude"
        side = "behind" if sh > 0 else "ahead of"
        if act == "correct":
            n_s = int(reg.loc[reg["lvl"] == -sh, "n"].sum())
            note = (f"Logger clock was {abs(sh)/3600:.3g} h {side} GPS UTC on all {n_s} valid fixes in this stretch (file rows {a}-{b}) "
                    f"and adding {sh/3600:+.3g} h restores the {step/60:g}-minute grid, so timestamps are shifted by that constant and raw values stay untouched.")
        else:
            why = "the GPS offset does not restore a regular grid at the boundary" if restored is False else f"only {legs[0]} supports it"
            note = f"Timestamps look {abs(sh)/3600:.3g} h {side} UTC (rows {a}-{b}) but {why}, so these rows are excluded until a second independent check agrees."
        flags.append(F(sid, "all", corr.iloc[a], corr.iloc[b], "logger clock offset from UTC", act, note, legs))

    # ---- duplicates in corrected time (keep first copy)
    ok = corr.notna().to_numpy()
    first = pd.Series(np.flatnonzero(ok), index=pd.DatetimeIndex(corr[ok]))
    first = first[~first.index.duplicated()]
    dup = np.flatnonzero(ok & corr.duplicated(keep="first").to_numpy())
    if len(dup):
        src = first.loc[pd.DatetimeIndex(corr.iloc[dup])].to_numpy()
        A = o.iloc[dup][chans].to_numpy(float); B = o.iloc[src][chans].to_numpy(float)
        same = ((A == B) | (np.isnan(A) & np.isnan(B))).all(axis=1)
        for blk in np.split(np.arange(len(dup)), np.flatnonzero(np.diff(dup) > 1) + 1):
            rows, sh_ = dup[blk], same[blk].mean()
            span, orig = f"rows {rows[0]}-{rows[-1]}", f"rows {src[blk].min()}-{src[blk].max()}"
            if sh_ >= 0.5:
                flags.append(F(sid, "all", corr.iloc[rows[0]], corr.iloc[rows[-1]], "block replayed (exact copy of earlier rows)", "correct",
                               f"Later {span} repeat earlier {orig} on every channel in {sh_:.0%} of pairs, which independent sensors cannot do, so the later copy is dropped and the first kept with no value altered.",
                               ["identical values"]))
            else:
                flags.append(F(sid, "all", corr.iloc[rows[0]], corr.iloc[rows[-1]], "conflicting duplicate timestamps", "exclude",
                               f"{span} reuse the timestamps of {orig} with different values (identical in {sh_:.0%} of pairs), so neither copy can be trusted at those times.",
                               ["conflicting values"]))

    # ---- gaps in corrected time
    u = pd.Series(pd.DatetimeIndex(corr[ok]).unique().sort_values())
    miss = np.round(u.diff().dt.total_seconds() / step) - 1
    gr = (pd.to_datetime(g.loc[g["kind"] == "RMC", "gps"], utc=True).dropna()
          if g is not None and len(g) else pd.Series(dtype="datetime64[ns, UTC]"))
    for i in np.flatnonzero((miss >= MIN_GAP_SLOTS).to_numpy()):
        s_, e_ = u.iloc[i - 1] + pd.Timedelta(seconds=step), u.iloc[i] - pd.Timedelta(seconds=step)
        ng = int(((gr >= s_) & (gr <= e_)).sum()) if len(gr) else None
        tail = ("" if ng is None else "; the GPS sentences stopped too, so the loss was at the whole station or in its data path, not in one sensor" if ng == 0
                else f"; the GPS receiver kept reporting ({ng} sentences), so only the logger or file lost data")
        flags.append(F(sid, "all", s_, e_, "no observations (gap)", "exclude",
                       f"No records for {int(miss.iloc[i])} consecutive {step/60:g}-minute slots ({(e_ - s_).total_seconds()/3600 + step/3600:.3g} h){tail}.",
                       ["grid"]))
    flags.sort(key=lambda f: f["start_utc"])
    return out