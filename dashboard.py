"""Build dashboard.html: a plain-language view of flags.csv for non-technical readers.

Usage:  python dashboard.py [pack_folder] [--notes]
Reads flags.csv (current folder), report_inputs.json if present, and only the first and
last timestamp of each data/*.csv (to draw the time axis and list every station).
No pack rows are copied. Evidence notes are left out unless --notes is given, because
notes can carry maintenance-log context.
"""
import csv, html, json, sys
from datetime import datetime, timezone
from pathlib import Path

CH = {"temp_c": "Temperature", "rh_pct": "Humidity", "pressure_hpa": "Air pressure",
      "wind_kmh": "Wind speed", "wind_dir_deg": "Wind direction", "rain_mm": "Rain",
      "ghi_wm2": "Sunlight", "all": "All sensors (logger clock)", "metadata": "Station location details"}
ACT = {"exclude": ("bad", "Don't use this data"),
       "correct": ("fixed", "Fixed automatically"),
       "keep": ("note", "Unusual but real")}
RANK = {"exclude": 3, "correct": 2, "keep": 1}
VERDICT = {3: ("bad", "Some data unusable"), 2: ("fixed", "Fixed automatically"),
           1: ("note", "Unusual but real"), 0: ("ok", "No problems found")}
E = html.escape


def ts(s):
    try:
        d = datetime.fromisoformat(str(s).strip().replace("Z", "+00:00"))
        return d.astimezone(timezone.utc).replace(tzinfo=None) if d.tzinfo else d
    except ValueError:
        return None


def span(path):
    first = last = None
    try:
        with open(path, newline="", encoding="utf-8-sig") as fh:
            r = csv.reader(fh); next(r, None)
            for row in r:
                if row and ts(row[0]):
                    last = ts(row[0]); first = first or last
    except OSError:
        pass
    return first, last


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    notes_on = "--notes" in sys.argv
    pack = Path(args[0]) if args else Path(".")
    flags = []
    with open("flags.csv", newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            r["s"], r["e"] = ts(r["start_utc"]), ts(r["end_utc"])
            if r["s"] and r["e"]:
                flags.append(r)
    stations = {f["station_id"] for f in flags}
    t0 = t1 = None
    for p in sorted((pack / "data").glob("*.csv")):
        stations.add(p.stem)
        a, b = span(p)
        if a: t0 = min(t0, a) if t0 else a
        if b: t1 = max(t1, b) if b and t1 else b or t1
    for f in flags:
        t0 = min(t0, f["s"]) if t0 else f["s"]; t1 = max(t1, f["e"]) if t1 else f["e"]
    if not t0 or t1 <= t0:
        sys.exit("dashboard: no usable time range")
    total = (t1 - t0).total_seconds()
    pct = lambda d: max(0.0, min(100.0, (d - t0).total_seconds() / total * 100))
    fmt = lambda d: d.strftime("%d %b %H:%M")

    def hours(f): return (f["e"] - f["s"]).total_seconds() / 3600 + 1 / 6

    rows, worst = [], {}
    for sid in sorted(stations):
        fl = sorted((f for f in flags if f["station_id"] == sid), key=lambda f: f["s"])
        w = max((RANK.get(f["action"], 3) for f in fl), default=0)
        worst[sid] = w
        bars = "".join(
            f'<i class="seg {ACT.get(f["action"], ACT["exclude"])[0]}" style="left:{pct(f["s"]):.2f}%;'
            f'width:{max(0.8, pct(f["e"]) - pct(f["s"])):.2f}%"></i>' for f in fl)
        items = ""
        for f in fl:
            cls, label = ACT.get(f["action"], ACT["exclude"])
            issue = f["issue"]
            if issue.startswith("unreviewed: "):
                issue = "Not reviewed yet: " + issue[len("unreviewed: "):]
            ev = f'<details><summary>Evidence</summary><p>{E(f.get("note", ""))}</p></details>' if notes_on else ""
            items += (f'<li class="{cls}"><b>{E(CH.get(f["channel"], f["channel"]))}</b>: {E(issue)}'
                      f'<span class="when">{fmt(f["s"])} to {fmt(f["e"])} ({hours(f):.0f} h)</span>'
                      f'<span class="tag {cls}">{label}</span>{ev}</li>')
        vcls, vtxt = VERDICT[w]
        rows.append(f'<section class="st {vcls}"><header><h2>{E(sid)}</h2><span class="tag {vcls}">{vtxt}</span></header>'
                    f'<div class="track">{bars}</div>'
                    f'{"<ul>" + items + "</ul>" if items else "<p class=quiet>Nothing unusual in this period.</p>"}</section>')

    n = len(stations); bad = sum(1 for v in worst.values() if v == 3)
    clean = sum(1 for v in worst.values() if v == 0)
    headline = (f"{bad} of {n} stations have data you should not use." if bad else
                f"No station has unusable data. {clean} of {n} are clean.")
    try:
        tech = json.load(open(pack / "report_inputs.json", encoding="utf-8")).get("technician", {})
    except (OSError, ValueError, AttributeError):
        tech = {}
    checks = [c if isinstance(c, str) else json.dumps(c) for c in (tech.get("next_checks") or [])]
    visit = (f'<section class="visit"><h2>Next technician visit</h2>'
             + (f'<p>Send the technician to <b>{E(str(tech.get("station") or tech.get("pick")))}</b>.</p>'
                if tech.get("station") or tech.get("pick") else "")
             + (f'<ol>{"".join(f"<li>{E(c)}</li>" for c in checks)}</ol>' if checks else "") + "</section>"
             if tech.get("station") or tech.get("pick") or checks else "")

    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Weather network status</title>
<style>
:root{{--ink:#1d2b36;--mute:#5d6b76;--bg:#f6f7f4;--line:#d9ded8;--ok:#2f7d5b;--fixed:#2b6fa3;--note:#8a6d1a;--bad:#b23a48}}
@media(prefers-color-scheme:dark){{:root{{--ink:#e8ecef;--mute:#9aa7b1;--bg:#161c21;--line:#2c353c;--ok:#5cc39a;--fixed:#6fb0e6;--note:#d9b95a;--bad:#f0768a}}}}
body{{margin:0;background:var(--bg);color:var(--ink);font:17px/1.5 "Segoe UI",system-ui,sans-serif}}
main{{max-width:760px;margin:0 auto;padding:28px 18px 60px}}
h1{{font:700 30px/1.25 Georgia,serif;margin:0 0 6px}}h2{{font:700 20px Georgia,serif;margin:0}}
.sub{{color:var(--mute);margin:0 0 26px}}
.st{{border-left:6px solid var(--line);padding:4px 0 4px 16px;margin:0 0 30px}}
.st.bad{{border-color:var(--bad)}}.st.fixed{{border-color:var(--fixed)}}.st.note{{border-color:var(--note)}}.st.ok{{border-color:var(--ok)}}
.st header{{display:flex;gap:12px;align-items:baseline;flex-wrap:wrap}}
.tag{{font-size:14px;font-weight:600;color:var(--c,var(--ink))}}
.tag.bad,.seg.bad{{--c:var(--bad)}}.tag.fixed,.seg.fixed{{--c:var(--fixed)}}.tag.note,.seg.note{{--c:var(--note)}}.tag.ok{{--c:var(--ok)}}
.track{{position:relative;height:12px;border-radius:6px;background:var(--line);margin:10px 0 12px}}
.seg{{position:absolute;top:0;bottom:0;border-radius:6px;background:var(--c)}}
ul,ol{{padding-left:20px;margin:6px 0}}li{{margin:0 0 10px}}
.when{{display:block;color:var(--mute);font-size:15px}}.quiet{{color:var(--mute);margin:4px 0}}
.axis{{display:flex;justify-content:space-between;color:var(--mute);font-size:14px;margin:-18px 0 26px}}
.visit{{border-top:1px solid var(--line);padding-top:22px}}
details{{font-size:15px;color:var(--mute)}}
</style></head><body><main>
<h1>{E(headline)}</h1>
<p class="sub">Weather network check, {fmt(t0)} to {fmt(t1)} (UTC). Each bar is the full period; colored parts show where something was found.</p>
<div class="axis"><span>{fmt(t0)}</span><span>{fmt(t1)}</span></div>
{"".join(rows)}
{visit}
<p class="sub">Red: don't use this data. Blue: the problem was fixed automatically and the data is usable after the fix. Gold: unusual but real weather or behavior.</p>
</main></body></html>"""
    Path("dashboard.html").write_text(page, encoding="utf-8")
    print(f"wrote dashboard.html: {n} stations, {len(flags)} flags")


if __name__ == "__main__":
    main()