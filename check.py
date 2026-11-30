from __future__ import annotations
import csv, re, sys
from datetime import datetime
from pack_io import load_pack
from nmea import parse_gps
from clock import analyse_station
from stuck import find_stuck
from plaus import check_bounds, check_level_shift, step_table, check_step, extend_bounds, SHIFT_CHANNELS
from meta import position_gaps, check_position

COLUMNS = ["station_id", "channel", "start_utc", "end_utc", "issue", "action", "note"]
ALLOWED = {"exclude", "correct", "keep"}
LOG_NEAR_DAYS = 3
LOG = re.compile(r"^\W*(\d{4}-\d{2}-\d{2})\W+([A-Za-z]+\d+)\W+(.+?)\s*$")

def warn(msg): print(msg, file=sys.stderr)

def meta_interval(st, sid):
    try:
        row = st[st["station_id"].str.strip() == sid]
        return float(row["logger_interval_min"].iloc[0]) if len(row) else None
    except Exception:
        return None

def read_log(path):
    out = []
    if path is None: return out
    try: lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError: return out
    for ln in lines:
        m = LOG.match(ln)
        if not m: continue
        try: d = datetime.strptime(m.group(1), "%Y-%m-%d").date()
        except ValueError: continue
        out.append((d, m.group(2).upper(), m.group(3)))
    return out

def add_log_notes(flags, entries):                       # context only: never changes action, severity or detection
    for f in flags:
        try:
            s = datetime.strptime(f["start_utc"], "%Y-%m-%d %H:%M").date()
            e = datetime.strptime(f["end_utc"], "%Y-%m-%d %H:%M").date()
        except ValueError:
            continue
        best = None
        for d, sid, text in entries:
            if sid != f["station_id"].upper(): continue
            gap = 0 if s <= d <= e else min(abs((d - s).days), abs((d - e).days))
            if gap <= LOG_NEAR_DAYS and (best is None or gap < best[0]): best = (gap, d, text)
        if best:
            f["note"] = f["note"].rstrip().rstrip(".") + f" (maintenance log, local date {best[1]}, context only: {best[2][:160]})."

def suppress_contained(flags):
    def inside(f, g):
        return (g is not f and g["station_id"] == f["station_id"] and g["channel"] in (f["channel"], "all")
                and g["start_utc"] <= f["start_utc"] and f["end_utc"] <= g["end_utc"])
    out = []
    for f in flags:
        k = f.get("key", "")
        if k.startswith("shift:") and any(inside(f, g) and not g.get("key", "").startswith("shift:") for g in flags): continue
        if k == "stuck" and any(inside(f, g) and g.get("key", "").startswith("bound:") for g in flags): continue
        out.append(f)
    return out

def main():
    if len(sys.argv) != 2:
        print("usage: python check.py <pack_folder>", file=sys.stderr); return 2
    p = load_pack(sys.argv[1])
    for n in p.notes: warn("pack: " + n)
    A, G = {}, {}
    for sid, o in p.obs.items():
        try:
            G[sid] = parse_gps(p.gps_paths[sid]) if sid in p.gps_paths else None
            A[sid] = analyse_station(sid, o, G[sid], meta_interval(p.stations, sid))
        except Exception as e:
            warn(f"{sid}: clock analysis failed ({type(e).__name__}); station skipped")
    gaps = position_gaps(G, p.stations)
    corrs = {s: a["corr"] for s, a in A.items()}
    tabs = {}
    for c in SHIFT_CHANNELS:
        try: tabs[c] = step_table({s: p.obs[s] for s in A}, corrs, c)
        except Exception as e:
            tabs[c] = {}; warn(f"step table for {c} failed ({type(e).__name__})")
    flags = []
    for sid, a in A.items():
        o = p.obs[sid]; corr, step = a["corr"], a["step"]
        oth = {k: (p.obs[k], A[k]["corr"]) for k in A if k != sid}
        steps = [("clock", lambda: a["flags"]),
                 ("stuck", lambda: find_stuck(sid, o, corr, step, oth)),
                 ("bounds", lambda: extend_bounds(sid, o, corr, step, oth, check_bounds(sid, o, corr, step))),
                 ("shift", lambda: check_level_shift(sid, o, corr, step, oth)),
                 ("step", lambda: [f for c in SHIFT_CHANNELS for f in check_step(sid, tabs[c], c, corr.dropna().max())]),
                 ("position", lambda: check_position(sid, gaps, corr.dropna().min(), corr.dropna().max()))]
        for name, fn in steps:
            try: flags += fn()
            except Exception as e: warn(f"{sid}: {name} check failed ({type(e).__name__})")
    flags = suppress_contained(flags)
    add_log_notes(flags, read_log(p.log_path))
    decided = [f for f in flags if f["action"] in ALLOWED]
    for f in flags:
        if f["action"] not in ALLOWED:
            warn(f"UNDECIDED (not written): {f['station_id']} {f['channel']} {f['start_utc']}..{f['end_utc']} key={f.get('key')}")
    decided.sort(key=lambda f: (f["station_id"], f["start_utc"], f["channel"]))
    with open("flags.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS, extrasaction="ignore"); w.writeheader(); w.writerows(decided)
    print(f"wrote flags.csv: {len(decided)} flags, {len(flags) - len(decided)} undecided candidates not written")
    return 0

if __name__ == "__main__":
    sys.exit(main())