import sys
from pack_io import load_pack
from nmea import parse_gps
from clock import analyse_station
from plaus import check_bounds, check_level_shift
p = load_pack(sys.argv[1]); A = {}
for sid, o in p.obs.items():
    g = parse_gps(p.gps_paths[sid]) if sid in p.gps_paths else None
    A[sid] = analyse_station(sid, o, g)
for sid, o in p.obs.items():
    oth = {k: (p.obs[k], A[k]["corr"]) for k in p.obs if k != sid}
    fl = check_bounds(sid, o, A[sid]["corr"], A[sid]["step"]) + check_level_shift(sid, o, A[sid]["corr"], A[sid]["step"], oth)
    for f in fl: print({k: v for k, v in f.items() if k != "legs"})
    print(sid, "plausibility candidates:", len(fl))

# a reference with a very different fixed offset drops out mid-series
base = {"B": station(0, 2), "C": station(-10, 3), "D": station(20, 4), "E": station(10, 5)}
gapD = base["D"].drop(index=range(600, 900)).reset_index(drop=True)
assert run(station(2, 1), {**base, "D": gapD}) == [], "a reference dropping out must not look like a station fault"