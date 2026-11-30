# Weather-station data-quality checker

Sharvari Jadhav 

Email: sharvarijadhav2206@gmail.com

Video: https://drive.google.com/file/d/1IdxZITlaUCDdPayM4gskhV-jVUNRkMKW/view?usp=sharing

Run: python check.py <pack_folder>

Overview

A Python-based data-quality checker for identifying potential faults in weather-station datasets. It analyses timestamped sensor readings and GPS records across multiple stations, generates quality flags, and recommends whether affected data should be excluded, corrected, or retained.

Raw input data is never modified.

`python check.py <pack_folder>` reads a pack and writes `flags.csv` in the current folder.

## Pack format
`stations.csv`; `data/Sxx.csv` (timestamp plus 7 channels at 10 min); `gps/Sxx.nmea`; optional `maintenance_log.md`. The pack is not in this repo.

## Output
`flags.csv` columns: `station_id, channel, start_utc, end_utc, issue, action, note`. Flags are merged intervals in UTC. `action` is `exclude`, `correct` or `keep`. Raw data is never modified.

## What it checks
Clock offsets (logger vs GPS), gaps, replayed blocks, stuck values, physical bounds, level shifts and persistent steps against the other stations, and GPS vs listed position. Thresholds are relative to each channel or the network, with no hardcoded station ids or dates. The maintenance log is never used to detect or decide; the nearest entry within ±3 days is only appended to a note.

## Actions
`policy.py` maps each candidate type to an action. A candidate without a decided action is still written, as `exclude` with the issue prefixed `unreviewed:`, never as `correct`. Hiding a possible fault costs more than losing some data.

## Tuned after seeing the pack
The bounds merge window, the stuck-run limit-value rule, the level-shift reference-offset removal, and the position floor. The persistent-step check was designed after seeing one station's weekly table, so its hit on this pack is not independent validation. See DECISIONS.md.

## Not done
Wind spikes, slow drift, a blocked rain gauge, a constant offset present from the start, clock checking without GPS (the GHI clock fit exists only as a diagnostic, and the night-GHI check is not integrated because nonzero night readings appear at every station). Cross-station checks assume most stations are right, so a fault shared by several stations will not stand out. Several candidate types have no reviewed action yet. The unseen-pack behaviour has only been tested on synthetic packs.

## Tests
Synthetic data only; each file runs as a script: `python test_clock.py`, `test_stuck.py`, `test_plaus.py`, `test_check.py`. `test_ghi.py` covers a module that is not integrated.

## Report
`python report.py .` builds `report.html` and `report.pdf` from the pack, `flags.csv` and `report_inputs.json`. It needs Edge or Chrome installed for the PDF.
