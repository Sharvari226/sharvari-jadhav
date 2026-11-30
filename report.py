from __future__ import annotations
import argparse, csv, html, json, re, shutil, subprocess, sys, time
from pathlib import Path
import numpy as np, pandas as pd
from pack_io import load_pack, CHANNELS
from nmea import parse_gps
from clock import analyse_station
from stuck import usable_series
from check import meta_interval

USABLE, PARTIAL = 0.90, 0.70          # reporting choice: share of the record that must be valid
COL = {"exclude": "#9b3b2f", "correct": "#3f6f8f", "keep": "#7a7f5a"}
E = html.escape
LOGTAIL = re.compile(r"\s*\(maintenance log,.*\)\.?\s*$")
STATUS = {"ok": ("\u25cf", "Usable"), "part": ("\u25d0", "Partly usable"), "bad": ("\u25cb", "Not usable")}

def clean(note): return LOGTAIL.sub(".", note or "")
def pct(x): return f"{round(100 * x):d}%"
def to_naive(t): return t.tz_convert("UTC").tz_localize(None)
def warn(m): print(m, file=sys.stderr)

def read_flags(path):
    out = []
    if not Path(path).is_file(): return out
    with open(path, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            try: r["t0"], r["t1"] = pd.Timestamp(r["start_utc"]), pd.Timestamp(r["end_utc"])
            except Exception: continue
            out.append(r)
    return out

def build(p, A, flags):
    ok = {s: a for s, a in A.items() if np.isfinite(a["step"]) and a["corr"].notna().any()}
    if not ok: return None
    step = float(np.median([a["step"] for a in ok.values()]))
    lo = min(to_naive(a["corr"].dropna().min()) for a in ok.values())
    hi = max(to_naive(a["corr"].dropna().max()) for a in ok.values())
    n = int(round((hi - lo).total_seconds() / step)) + 1
    sids = sorted(ok); chans = [c for c in CHANNELS if any(c in p.obs[s].columns for s in sids)]
    cells, ongoing = {}, {}
    for sid in sids:
        o, corr = p.obs[sid], ok[sid]["corr"]; end = to_naive(corr.dropna().max())
        mine = [f for f in flags if f["station_id"] == sid]
        for c in chans:
            if c not in o.columns: cells[(sid, c)] = None; continue
            s = usable_series(o, corr, c).dropna(); have = np.zeros(n, bool)
            if len(s):
                pos = np.round(np.asarray((s.index.tz_convert("UTC").tz_localize(None) - lo).total_seconds()) / step).astype(int)
                have[pos[(pos >= 0) & (pos < n)]] = True
            ex, ad = np.zeros(n, bool), np.zeros(n, bool)
            for f in mine:
                if f["channel"] not in (c, "all"): continue
                a = max(int(round((f["t0"] - lo).total_seconds() / step)), 0)
                b = min(int(round((f["t1"] - lo).total_seconds() / step)) + 1, n)
                if b <= a: continue
                if f["action"] == "exclude": ex[a:b] = True
                elif f["action"] == "correct": ad[a:b] = True
            valid = have & ~ex; v = float(valid.sum()) / n
            cells[(sid, c)] = dict(valid=v, adj=float((valid & ad).sum()) / n, status="ok" if v >= USABLE else "part" if v >= PARTIAL else "bad")
        ongoing[sid] = sorted({f["channel"] for f in mine if f["action"] in ("exclude", "correct") and f["channel"] != "metadata"
                               and f["t1"] >= end - pd.Timedelta(seconds=step / 2)})
    return dict(lo=lo, hi=hi, step=step, n=n, sids=sids, chans=chans, cells=cells, ongoing=ongoing)

def station_info(p, sid, col):
    try: return str(p.stations.set_index(p.stations["station_id"].str.strip()).loc[sid, col])
    except Exception: return ""

def station_stats(b, sid):
    cs = [b["cells"][(sid, c)] for c in b["chans"] if b["cells"][(sid, c)]]
    return dict(worst=min((c["valid"] for c in cs), default=float("nan")), bad=sum(c["status"] != "ok" for c in cs),
                adj=max((c["adj"] for c in cs), default=0.0), ongoing=b["ongoing"].get(sid, []))

def matrix_html(b):
    head = "".join(f"<th>{E(c)}</th>" for c in b["chans"]); rows = []
    for sid in b["sids"]:
        tds = []
        for c in b["chans"]:
            x = b["cells"][(sid, c)]
            if not x: tds.append('<td class="na">n/a</td>'); continue
            sym = STATUS[x["status"]][0]; adj = f'<br><span class="s">adjusted {pct(x["adj"])}</span>' if x["adj"] >= 0.005 else ""
            tds.append(f'<td class="{x["status"]}">{sym} {pct(x["valid"])}{adj}</td>')
        rows.append(f'<tr><th class="l">{E(sid)}</th>{"".join(tds)}</tr>')
    return f'<table class="m"><tr><th class="l"></th>{head}</tr>{"".join(rows)}</table>'

def timeline_svg(flags, b):
    W, L, R = 680, 44, 8; pw = W - L - R; lo, hi = b["lo"], b["hi"]; span = max((hi - lo).total_seconds(), 1.0)
    X = lambda t: L + pw * min(max((t - lo).total_seconds(), 0.0), span) / span
    y, body = 16, []
    for sid in b["sids"]:
        fl = sorted([f for f in flags if f["station_id"] == sid and f["channel"] != "metadata"], key=lambda f: f["t0"])
        lanes, placed = [], []
        for f in fl:
            k = next((i for i, e in enumerate(lanes) if e <= f["t0"]), None)
            if k is None: lanes.append(f["t1"]); k = len(lanes) - 1
            else: lanes[k] = f["t1"]
            placed.append((f, k))
        h = max(len(lanes), 1) * 13 + 8
        body.append(f'<text x="{L - 6}" y="{y + 10}" text-anchor="end" font-size="9">{E(sid)}</text>')
        body.append(f'<line x1="{L}" x2="{W - R}" y1="{y + h}" y2="{y + h}" stroke="#ddd" stroke-width="0.5"/>')
        for f, k in placed:
            x0 = X(f["t0"]); w = max(2.0, X(f["t1"] + pd.Timedelta(minutes=b["step"] / 60)) - x0); yy = y + 2 + k * 13
            body.append(f'<rect x="{x0:.1f}" y="{yy}" width="{w:.1f}" height="11" fill="{COL.get(f["action"], "#888")}"/>')
            if w > 52: body.append(f'<text x="{x0 + 3:.1f}" y="{yy + 8.5}" font-size="7.5" fill="#fff">{E(f["channel"])}</text>')
        y += h
    ticks, t = [], lo.normalize()
    while t <= hi:
        if t >= lo:
            ticks.append(f'<line x1="{X(t):.1f}" x2="{X(t):.1f}" y1="12" y2="{y}" stroke="#eee" stroke-width="0.5"/>'
                         f'<text x="{X(t):.1f}" y="9" font-size="7.5" text-anchor="middle" fill="#666">{t:%d %b}</text>')
        t += pd.Timedelta(days=7)
    return f'<svg viewBox="0 0 {W} {y + 4}" width="100%" role="img" aria-label="Timeline of flagged intervals by station">{"".join(ticks)}{"".join(body)}</svg>'

def impact(f, nch):
    days = (f["t1"] - f["t0"]).total_seconds() / 86400
    return days * (nch if f["channel"] == "all" else 0 if f["channel"] == "metadata" else 1) * (f["action"] != "keep")

def field(v, name):
    if v: return E(v)
    warn(f"report_inputs.json: technician.{name} is empty (a visible placeholder is printed in the report)")
    return f'<span class="todo">[Not yet written: technician.{name}]</span>'

CSS = """@page{size:A4;margin:13mm 14mm}*{box-sizing:border-box}
body{font:9.5pt/1.42 "Segoe UI",Helvetica,Arial,sans-serif;color:#1d1d1b;margin:0}
h1{font:600 19pt Georgia,serif;margin:0 0 2pt}h2{font:600 11.5pt Georgia,serif;margin:13pt 0 4pt;border-bottom:.6pt solid #888;padding-bottom:2pt}
.sub{color:#666;font-size:8.5pt}.box{border:.8pt solid #1d1d1b;padding:7pt 9pt;margin:8pt 0}p{margin:3pt 0}
table{border-collapse:collapse;width:100%}th,td{padding:3pt 5pt;font-size:8.5pt;text-align:center;vertical-align:top}
th{border-bottom:.8pt solid #1d1d1b;font-weight:600}.l{text-align:left}td.l{text-align:left}
.m td{border:.5pt solid #fff}.ok{background:#e4ecdd}.part{background:#f4e7c6}.bad{background:#ecd0ca}.na{color:#999}
.s{font-size:7pt;color:#444}.st td{border-bottom:.4pt solid #ccc}.pick td{background:#f3f0e6}
.todo{background:#ffe9a8;padding:0 3pt}.fn{font-size:7.8pt;color:#555}section{break-inside:avoid}
.lg span{display:inline-block;width:9pt;height:9pt;margin:0 3pt -1pt 8pt}.note{font-size:8pt;color:#444}
li{margin:2pt 0}ul{margin:3pt 0 3pt 14pt;padding:0}"""

def render(p, b, flags, inp):
    nch, tot = len(b["chans"]), 0; counts = {"ok": [], "part": [], "bad": []}
    for sid in b["sids"]:
        for c in b["chans"]:
            x = b["cells"][(sid, c)]
            if x: tot += 1; counts[x["status"]].append(f"{sid} {c} ({pct(x['valid'])})")
    tech = inp.get("technician", {}); pick = tech.get("station", ""); ru = tech.get("runner_up", "")
    stats = {s: station_stats(b, s) for s in b["sids"]}
    def ev(s):
        if s not in stats: return ""
        x = stats[s]; og = ", ".join(x["ongoing"]) or "none"
        return (f'<p class="note">Evidence for {E(s)}: {x["bad"]} channel(s) not fully usable; worst channel {pct(x["worst"])} valid; '
                f'still affected at the last record: {E(og)}; adjusted data in up to {pct(x["adj"])} of the record.</p>')
    lists = "".join(f"<p><b>{lab}:</b> {E('; '.join(counts[k]))}.</p>" for k, lab in (("bad", "Not usable"), ("part", "Partly usable")) if counts[k])
    answer2 = (f"Visit <b>{E(pick)}</b> next week." if pick else "No recommendation was supplied; see the evidence table.")
    rows = []
    for sid in b["sids"]:
        x = stats[sid]; nm, el = station_info(p, sid, "name"), station_info(p, sid, "elevation_m")
        meta = "; ".join(E(f["issue"] + f" ({f['action']})") for f in flags if f["station_id"] == sid and f["channel"] == "metadata")
        rows.append(f'<tr class="{"pick" if sid == pick else ""}"><td class="l"><b>{E(sid)}</b> {E(nm)}</td><td>{E(el)}</td>'
                    f'<td>{pct(x["worst"])}</td><td>{x["bad"]}</td><td>{pct(x["adj"])}</td><td class="l">{E(", ".join(x["ongoing"]) or "none")}</td><td class="l">{meta}</td></tr>')
    top = sorted([f for f in flags if impact(f, nch) > 0], key=lambda f: -impact(f, nch))[:6]
    probs = "".join(f'<li><b>{E(f["station_id"])} {E(f["channel"])}</b>, {f["t0"]:%d %b} to {f["t1"]:%d %b}: {E(f["issue"])} '
                    f'[{E(f["action"])}]<br><span class="note">{E(clean(f["note"]))}</span></li>' for f in top)
    other = "".join(f'<li><b>{E(f["station_id"])}</b> {E(f["issue"])} [{E(f["action"])}]<br><span class="note">{E(clean(f["note"]))}</span></li>'
                    for f in flags if f["channel"] == "metadata" or f["action"] == "keep")
    lim = ["Every series is checked for clock errors, gaps, duplicated blocks and repeated identical values (not rain or sunshine, where long constant stretches are normal); "
           "humidity, wind, rain and sunshine against physical limits; and temperature, humidity and pressure against the other stations.",
           "Not checked: wind spikes, slow drift, a blocked rain gauge, or a constant offset present from the start. A series with no flag means no problem was found by these checks, not that it was verified.",
           "Cross-station comparisons assume the other stations are broadly right; a fault shared by several stations would not stand out.",
           f"Usable means at least {pct(USABLE)} of the period valid, partly usable at least {pct(PARTIAL)}. These are reporting choices, not measurements."] + list(inp.get("limitations_extra", []))
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Weather network health report</title><style>{CSS}</style></head><body>
<h1>Weather network health report</h1>
<div class="sub">{len(b['sids'])} stations, {b['lo']:%d %b %Y} to {b['hi']:%d %b %Y}, readings every {b['step'] / 60:g} minutes (UTC)</div>
<div class="box"><p><b>Which data can go into a climate summary?</b> {len(counts['ok'])} of {tot} station-channel series are usable, {len(counts['part'])} partly usable, {len(counts['bad'])} not usable.</p>{lists}
<p><b>Which station gets the technician visit?</b> {answer2}</p></div>
<section><h2>1. Data suitability by station and channel</h2>{matrix_html(b)}
<p class="fn">\u25cf usable \u25d0 partly usable \u25cb not usable. Each cell is the share of the period with valid readings after faulty stretches are left out; "adjusted" is the share fixed by a documented correction with the original values kept.</p></section>
<section><h2>2. Technician visit</h2><p><b>Station:</b> {E(pick) or '<span class="todo">[not supplied]</span>'}</p>
<p><b>First task:</b> {field(tech.get('first_task'), 'first_task')}</p><p><b>Then check:</b> {field(tech.get('next_checks'), 'next_checks')}</p>
{ev(pick)}<p><b>Why {E(ru) or 'the second-ranked station'} is less urgent:</b> {field(tech.get('runner_up_reason'), 'runner_up_reason')}</p>{ev(ru)}</section>
<section><h2>3. Station status</h2><table class="st"><tr><th class="l">Station</th><th>Elev. m</th><th>Worst channel valid</th><th>Channels not fully usable</th><th>Adjusted (max)</th><th class="l">Still affected at last record</th><th class="l">Metadata</th></tr>{"".join(rows)}</table></section>
<section><h2>4. When faults happened</h2>{timeline_svg(flags, b)}<p class="fn lg"><span style="background:{COL['exclude']}"></span>left out <span style="background:{COL['correct']}"></span>corrected, original kept <span style="background:{COL['keep']}"></span>odd but real, kept. Label shows the affected channel; "all" means the whole station.</p></section>
<section><h2>5. Most consequential problems</h2><ul>{probs or '<li>None.</li>'}</ul>{('<p><b>Other findings</b></p><ul>' + other + '</ul>') if other else ''}</section>
<section><h2>6. How far to trust this report</h2><ul>{"".join(f"<li>{E(x)}</li>" for x in lim)}</ul></section></body></html>"""

def to_pdf(src, dst):
    exes = [shutil.which("msedge"), r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            shutil.which("chrome"), r"C:\Program Files\Google\Chrome\Application\chrome.exe"]
    for exe in [e for e in exes if e and Path(e).exists()]:
        if dst.exists(): dst.unlink()
        try:
            subprocess.run([exe, "--headless", "--disable-gpu", "--no-pdf-header-footer", "--print-to-pdf-no-header",
                            f"--print-to-pdf={dst.resolve()}", src.resolve().as_uri()], capture_output=True, timeout=120)
        except Exception as e:
            warn(f"{exe}: {type(e).__name__}"); continue
        for _ in range(20):
            if dst.exists() and dst.stat().st_size > 0: return True
            time.sleep(0.5)
    return False

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("pack"); ap.add_argument("--flags", default="flags.csv")
    ap.add_argument("--inputs", default="report_inputs.json"); ap.add_argument("--out", default="report"); a = ap.parse_args()
    p = load_pack(a.pack); A = {}
    for sid, o in p.obs.items():
        try: A[sid] = analyse_station(sid, o, parse_gps(p.gps_paths[sid]) if sid in p.gps_paths else None, meta_interval(p.stations, sid))
        except Exception as e: warn(f"{sid}: skipped ({type(e).__name__})")
    flags = read_flags(a.flags); b = build(p, A, flags)
    if b is None: warn("no usable station data; no report written"); return 1
    inp = {}
    if Path(a.inputs).is_file():
        try: inp = json.loads(Path(a.inputs).read_text(encoding="utf-8"))
        except Exception as e: warn(f"{a.inputs} unreadable ({type(e).__name__}); continuing without it")
    else: warn(f"{a.inputs} not found; continuing without it")
    src = Path(a.out + ".html"); src.write_text(render(p, b, flags, inp), encoding="utf-8")
    print(f"wrote {src}" + (f" and {a.out}.pdf" if to_pdf(src, Path(a.out + ".pdf")) else "; no PDF (open the HTML and print to PDF with margins set to Default and headers off)"))
    return 0

if __name__ == "__main__":
    sys.exit(main())