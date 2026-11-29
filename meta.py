import numpy as np
from plaus import cand

POS_FLOOR_M = 100.0   # policy: single-receiver GPS error is metres; hundreds of metres cannot be receiver noise
POS_FACTOR = 10.0     # policy: and the gap must dwarf what the rest of the network shows

def hav(lat1, lon1, lat2, lon2):
    p1, p2 = np.radians(lat1), np.radians(lat2)
    a = np.sin((p2 - p1) / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(np.radians(lon2 - lon1) / 2) ** 2
    return float(2 * 6371000.0 * np.arcsin(np.sqrt(a)))

def gps_median(g):
    r = g[(g["kind"] == "RMC") & g["ck"] & (g["status"] == "A")].dropna(subset=["lat", "lon"])
    return (float(r["lat"].median()), float(r["lon"].median())) if len(r) >= 3 else None

def meta_position(stations, sid):
    try:
        row = stations[stations["station_id"].str.strip() == sid]
        return float(row["lat"].iloc[0]), float(row["lon"].iloc[0])
    except Exception:
        return None

def position_gaps(G, stations):
    out = {}
    for sid, g in G.items():
        if g is None or len(g) == 0: continue
        a, b = gps_median(g), meta_position(stations, sid)
        if a and b: out[sid] = hav(a[0], a[1], b[0], b[1])
    return out

def check_position(sid, gaps, t0, t1):
    if sid not in gaps or len(gaps) < 3: return []
    others = [v for k, v in gaps.items() if k != sid]
    if gaps[sid] <= max(POS_FLOOR_M, POS_FACTOR * float(np.median(others))): return []
    return [cand("meta:position", sid, "metadata", t0, t1, "station position in stations.csv disagrees with GPS",
                 f"The GPS position is {gaps[sid] / 1000:.3g} km from the stations.csv position while the other stations agree "
                 f"within {max(others):.3g} m, so one of the two is wrong and distance- or sun-based comparisons for this station are unreliable until it is resolved.",
                 ["GPS vs metadata"])]