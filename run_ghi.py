import sys
from pack_io import load_pack
from nmea import parse_gps
from clock import analyse_station
from ghi import check_ghi_night, station_position
p = load_pack(sys.argv[1])
for sid, o in p.obs.items():
    g = parse_gps(p.gps_paths[sid]) if sid in p.gps_paths else None
    a = analyse_station(sid, o, g); pos = station_position(sid, g, p.stations)
    if pos is None: print(sid, "no position available"); continue
    fc = check_ghi_night(sid, o, a["corr"], a["step"], pos)
    fr = check_ghi_night(sid, o, o["ts_utc"], a["step"], pos)
    print(sid, "| position source:", pos[2], "| night violations: corrected-time", len(fc), "raw-time", len(fr))
    for f in fc: print({k: v for k, v in f.items() if k != "legs"})