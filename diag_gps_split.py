import argparse
import numpy as np, pandas as pd
from pack_io import load_pack
from nmea import parse_gps
from meta import hav, gps_median

parser = argparse.ArgumentParser(
    description="Compare GPS altitude and position before and after a split date.")
parser.add_argument("root", help="pack folder containing stations.csv, data, and gps")
parser.add_argument("station_id", help="station ID, for example S01")
parser.add_argument("date", help="UTC split date or timestamp")
args = parser.parse_args()

root, sid = args.root, args.station_id.strip()
try:
    date = pd.Timestamp(args.date)
except (TypeError, ValueError) as exc:
    parser.error(f"invalid split date {args.date!r}: {exc}")
if date.tzinfo is None:
    date = date.tz_localize("UTC")
else:
    date = date.tz_convert("UTC")

p = load_pack(root)
if sid not in p.gps_paths:
    parser.error(f"no GPS file found for station {sid!r}")
if "station_id" not in p.stations or "elevation_m" not in p.stations:
    parser.error("stations.csv must contain station_id and elevation_m columns")

g = parse_gps(p.gps_paths[sid])
g["logger"] = pd.to_datetime(g["logger"], utc=True)
station_rows = p.stations[p.stations["station_id"].astype(str).str.strip() == sid]
if station_rows.empty:
    parser.error(f"station {sid!r} is not present in stations.csv")
try:
    el = float(station_rows.iloc[0]["elevation_m"])
except (TypeError, ValueError):
    parser.error(f"station {sid!r} has no valid elevation_m value")
pos = {}
for label, m in (("before", g["logger"] < date), ("after", g["logger"] >= date)):
    a = g[m & (g["kind"] == "GGA") & g["ck"]].dropna(subset=["alt"])
    r = g[m & (g["kind"] == "RMC")]
    pos[label] = gps_median(r)
    if len(a):
        print(f"{label}: GGA={len(a)} median alt-meta elevation={a['alt'].median() - el:+.1f} m, p10/p90 relative="
              f"{a['alt'].quantile(.1) - a['alt'].median():+.1f}/{a['alt'].quantile(.9) - a['alt'].median():+.1f} m")
if pos["before"] and pos["after"]:
    print("horizontal shift between before/after median positions (m):", round(hav(*pos["before"], *pos["after"]), 1))