from __future__ import annotations
from dataclasses import dataclass, field
from pathlib import Path
import re
import pandas as pd

CHANNELS = ["temp_c", "rh_pct", "pressure_hpa", "wind_kmh",
            "wind_dir_deg", "rain_mm", "ghi_wm2"]  # canonical names; any may be absent


@dataclass
class Pack:
    root: Path
    stations: pd.DataFrame                              # all strings, may be empty
    station_ids: list[str]                              # union of all sources
    raw: dict[str, pd.DataFrame] = field(default_factory=dict)  # untouched strings
    obs: dict[str, pd.DataFrame] = field(default_factory=dict)  # ts_utc + numeric channels
    gps_paths: dict[str, Path] = field(default_factory=dict)
    log_path: Path | None = None
    notes: list[str] = field(default_factory=list)      # counts only, never values


def _read_str_csv(path: Path) -> pd.DataFrame:
    try:
        df = pd.read_csv(path, dtype=str, keep_default_na=False,
                         encoding="utf-8-sig", encoding_errors="replace",
                         skip_blank_lines=True)
    except (pd.errors.EmptyDataError, OSError):
        return pd.DataFrame()
    df.columns = [c.strip() for c in df.columns]
    return df


def _time_column(df: pd.DataFrame) -> str | None:
    for c in df.columns:
        if re.search(r"time|date|stamp|^ts", c, re.I):
            return c
    return df.columns[0] if len(df.columns) else None


def load_pack(root: str | Path) -> Pack:
    root = Path(root)
    notes: list[str] = []

    st_path = root / "stations.csv"
    stations = _read_str_csv(st_path) if st_path.is_file() else pd.DataFrame()
    if stations.empty:
        notes.append("stations.csv missing or empty")

    data_files = {p.stem.strip(): p for p in sorted((root / "data").glob("*.csv"))}
    gps_files = {p.stem.strip(): p for p in sorted((root / "gps").glob("*.nmea"))}

    meta_ids = []
    if "station_id" in stations.columns:
        meta_ids = [s.strip() for s in stations["station_id"] if s.strip()]
    ids = sorted(set(meta_ids) | set(data_files) | set(gps_files))

    pack = Pack(root, stations, ids, gps_paths=gps_files, notes=notes)
    log = root / "maintenance_log.md"
    pack.log_path = log if log.is_file() else None

    for sid in ids:
        if sid not in data_files:
            notes.append(f"{sid}: no data file")
            continue
        raw = _read_str_csv(data_files[sid])
        if raw.empty:
            notes.append(f"{sid}: data file empty")
            continue
        pack.raw[sid] = raw

        tcol = _time_column(raw)
        ts_raw = raw[tcol]
        n_offset = int(ts_raw.str.contains(r"Z$|[+-]\d{2}:?\d{2}$", regex=True).sum())
        ts = pd.to_datetime(ts_raw, errors="coerce", utc=True)
        n_bad = int((ts.isna() & ts_raw.str.strip().ne("")).sum())
        notes.append(f"{sid}: time_col='{tcol}', unparsed_ts={n_bad}, with_tz_suffix={n_offset}")

        o = pd.DataFrame({"ts_utc": ts})
        for ch in CHANNELS:
            if ch not in raw.columns:
                notes.append(f"{sid}: channel absent: {ch}")
                continue
            num = pd.to_numeric(raw[ch], errors="coerce")
            n_tok = int((num.isna() & raw[ch].str.strip().ne("")).sum())  # non-empty, non-numeric
            if n_tok:
                notes.append(f"{sid}: {ch}: {n_tok} non-numeric tokens")
            o[ch] = num
        pack.obs[sid] = o  # row order and index preserved (index = file row)
    return pack