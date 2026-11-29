import sys
from pack_io import load_pack
from nmea import parse_gps
from clock import analyse_station
p = load_pack(sys.argv[1])
for sid, o in p.obs.items():
    g = parse_gps(p.gps_paths[sid]) if sid in p.gps_paths else None
    r = analyse_station(sid, o, g)
    for f in r["flags"]: print({k: v for k, v in f.items() if k != "legs"}, f["legs"])
    print(sid, "flags:", len(r["flags"]))