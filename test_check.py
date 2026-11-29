import csv, pathlib, subprocess, sys, tempfile
import numpy as np, pandas as pd
import meta

HERE = pathlib.Path(__file__).parent.resolve()
COLS = ["temp_c", "rh_pct", "pressure_hpa", "wind_kmh", "wind_dir_deg", "rain_mm", "ghi_wm2"]

def station_file(path, seed, n=1000, drop=None, stuck=False):
    rng = np.random.default_rng(seed)
    d = pd.DataFrame({"timestamp_utc": pd.date_range("2030-01-01", periods=n, freq="10min").strftime("%Y-%m-%d %H:%M"),
                      "temp_c": rng.normal(10, 2, n).round(1), "rh_pct": rng.uniform(40, 95, n).round(0),
                      "pressure_hpa": (850 + np.cumsum(rng.normal(0, .1, n))).round(1),
                      "wind_kmh": rng.gamma(2, 3, n).round(1), "wind_dir_deg": rng.integers(0, 360, n),
                      "rain_mm": np.zeros(n), "ghi_wm2": np.zeros(n)})
    if stuck: d.loc[400:700, "temp_c"] = d.loc[400, "temp_c"]
    if drop: d = d.drop(columns=drop)
    d.to_csv(path, index=False)

def run(root):
    out = pathlib.Path(tempfile.mkdtemp())
    r = subprocess.run([sys.executable, str(HERE / "check.py"), str(root)], cwd=out, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    with open(out / "flags.csv", newline="", encoding="utf-8") as fh:
        rd = csv.DictReader(fh); rows = list(rd)
        assert rd.fieldnames == ["station_id", "channel", "start_utc", "end_utc", "issue", "action", "note"]
    return rows

# 1. three stations with non-S## ids, no GPS, no log; one has an injected stuck run and a missing channel
root = pathlib.Path(tempfile.mkdtemp()); (root / "data").mkdir()
for i, sid in enumerate(("N1", "N2", "N3")):
    station_file(root / "data" / f"{sid}.csv", i, stuck=(sid == "N2"), drop=("rain_mm" if sid == "N3" else None))
rows = run(root)
assert any(r["station_id"] == "N2" and r["channel"] == "temp_c" and r["action"] == "exclude" for r in rows), rows

# 2. everything awkward: no stations.csv, an empty data file, a header-only file, a junk log
(root / "data" / "N4.csv").write_text("")
(root / "data" / "N5.csv").write_text("timestamp_utc,temp_c\n")
(root / "maintenance_log.md").write_text("not a date\n2030-01-03  N2  swapped the sensor, hopefully\n\x00\x01 garbage\n")
rows = run(root)
assert any("maintenance log" in r["note"] for r in rows if r["station_id"] == "N2"), rows

# 3. nothing at all
empty = pathlib.Path(tempfile.mkdtemp()); assert run(empty) == []

# 4. position check
t = pd.Timestamp("2030-01-01", tz="UTC")
g = {"S": 20000.0, "A": 5.0, "B": 6.0, "C": 7.0}
assert len(meta.check_position("S", g, t, t)) == 1 and meta.check_position("A", g, t, t) == []
assert meta.check_position("S", {"S": 90.0, "A": 5.0, "B": 6.0, "C": 7.0}, t, t) == []
assert meta.check_position("S", {"S": 20000.0, "A": 5.0}, t, t) == [], "needs at least 3 stations"
print("all check tests passed")