import re, sys
from collections import Counter
from pack_io import load_pack

p = load_pack(sys.argv[1])
print("stations.csv columns:", list(p.stations.columns))
print("station ids found:", len(p.station_ids), "| log file present:", p.log_path is not None)
for n in p.notes:
    print("NOTE", n)

for sid in p.station_ids:
    f = p.root / "data" / f"{sid}.csv"
    g = p.gps_paths.get(sid)
    print(f"\n[{sid}] data_bytes={f.stat().st_size if f.is_file() else None} "
          f"gps_bytes={g.stat().st_size if g else None}")
    if sid in p.raw:
        raw, o = p.raw[sid], p.obs[sid]
        print(" columns:", list(raw.columns), "| rows:", len(raw))
        shapes = Counter(re.sub(r"\d", "9", s) for s in raw.iloc[:, 0])
        print(" first-col shapes (digits masked):", shapes.most_common(3))
        print(" ts range:", o["ts_utc"].min(), "->", o["ts_utc"].max(),
              "| dup ts:", int(o["ts_utc"].duplicated().sum()),
              "| out-of-order:", int((o["ts_utc"].diff().dt.total_seconds() < 0).sum()) if False else
                                      (o["ts_utc"].diff().dt.total_seconds() < 0).sum())
        print(" nulls per channel:", {c: int(o[c].isna().sum()) for c in o.columns if c != "ts_utc"})
    if g:
        txt = g.read_bytes().decode("ascii", errors="replace")
        lines = txt.splitlines()
        types = Counter(m.group(1) for m in re.finditer(r"\$G[A-Z](RMC|GGA)", txt))
        print(" gps lines:", len(lines), "| blank:", sum(not l.strip() for l in lines),
              "| sentence counts:", dict(types), "| lines with '*' checksum:", txt.count("*"))