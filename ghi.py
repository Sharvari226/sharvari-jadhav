from __future__ import annotations
import numpy as np, pandas as pd
from stuck import usable_series
from plaus import cand, spans, slots_of

NIGHT_ELEV = -6.0        # convention: civil-twilight limit; below it no meaningful daylight reaches the sensor
GHI_MERGE_HOURS = 26.0   # policy: violations on consecutive nights are one incident

def solar_elevation(t, lat, lon):
    """NOAA low-order solar position. t: tz-aware UTC DatetimeIndex; lon east-positive; returns degrees."""
    hrs = (t.hour + t.minute / 60 + t.second / 3600).to_numpy(float)
    g = 2 * np.pi / 365 * (t.dayofyear.to_numpy(float) - 1 + (hrs - 12) / 24)
    eqt = 229.18 * (0.000075 + 0.001868 * np.cos(g) - 0.032077 * np.sin(g)
                    - 0.014615 * np.cos(2 * g) - 0.040849 * np.sin(2 * g))          # minutes
    dec = (0.006918 - 0.399912 * np.cos(g) + 0.070257 * np.sin(g) - 0.006758 * np.cos(2 * g)
           + 0.000907 * np.sin(2 * g) - 0.002697 * np.cos(3 * g) + 0.00148 * np.sin(3 * g))
    ha = np.radians((hrs * 60 + eqt + 4 * lon) / 4 - 180)                           # solar hour angle
    la = np.radians(lat)
    return np.degrees(np.arcsin(np.clip(np.sin(la) * np.sin(dec) + np.cos(la) * np.cos(dec) * np.cos(ha), -1, 1)))

def station_position(sid, g, stations):
    """GPS median of checksum-valid status-A fixes if present, else stations.csv; None if neither."""
    if g is not None and len(g):
        r = g[(g["kind"] == "RMC") & g["ck"] & (g["status"] == "A")].dropna(subset=["lat", "lon"])
        if len(r) >= 3: return float(r["lat"].median()), float(r["lon"].median()), "GPS median"
    try:
        row = stations[stations["station_id"].str.strip() == sid]
        if len(row): return float(row["lat"].iloc[0]), float(row["lon"].iloc[0]), "stations.csv"
    except (KeyError, ValueError, AttributeError):
        pass
    return None

def check_ghi_night(sid, o, corr, step, pos):
    out = []
    if pos is None or "ghi_wm2" not in o.columns or not np.isfinite(step): return out
    lat, lon, src = pos
    s = usable_series(o, corr, "ghi_wm2").dropna()
    if s.empty: return out
    v = s.to_numpy(float)
    bad = np.flatnonzero((solar_elevation(s.index, lat, lon) < NIGHT_ELEV) & (v > 0))
    gap = max(1, int(round(GHI_MERGE_HOURS * 3600 / step)))
    for i0, i1 in spans(slots_of(s.index, step)[bad], gap):
        rows = bad[i0:i1 + 1]
        out.append(cand("ghi:night", sid, "ghi_wm2", s.index[rows[0]], s.index[rows[-1]],
                        "ghi_wm2 positive while the sun is below the horizon",
                        f"ghi_wm2 was above zero in {len(rows)} readings (up to {float(v[rows].max()):.3g} W/m2) while the sun "
                        f"was more than {abs(NIGHT_ELEV):g} degrees below the horizon at the station position from {src}.",
                        ["solar geometry"]))
    return out