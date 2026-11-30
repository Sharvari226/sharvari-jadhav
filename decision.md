# DECISIONS

## 1. Technician visit
**Pick:** S02 (runner-up S06)
**Evidence:** S02's pressure jumped by about 6.7 hPa within a day around 22 March and stayed there to the end of the record [verify]. The first three weeks sat within about 0.8 hPa of the network, so the sensor was fine before. The GPS shows the station did not move, so the jump is a sensor or logger change, not a new position. The log says the pressure board was swapped on 21 March around 11 am without calibration. I can't correct it, because three weeks of data can't show whether the new offset stays constant. So I excluded it from 22 March on.
**Why not S06:** S06's clock is 6 hours behind GPS from 24 March to the end [verify]. That is a constant shift, confirmed three ways (GPS time, the restored 10-minute grid, and the sunlight peak timing), so I corrected it in software. A visit there would only protect future weeks. It's a close call.
**What would flip the pick to S06:** if its clock offset turned out to drift instead of staying constant, or if S06's slightly low pressure in every week (including before the clock fault) was a real barometer problem.
**First task and what to check next:** read S02's barometer against a reference barometer. Then check how the replacement board is wired and configured, and whether the spare was ever calibrated. If time is left, check S02's clock and nothing else on the mast changed.

## 2. Least certain flag
**Flag:** S08 `rh_pct` stuck for about 1.8 hours, `exclude` [verify].
**Why I'm least sure:** eleven readings in a row were identical while S08's other channels kept varying and 6 of 7 neighbours varied. But humidity can sit at its limit in fog or dew, and one neighbour was also flat. Out of 8 stations and 7 channels, a short run like this is not very unusual.
**What evidence would change my mind:** S08's own history of long flat humidity stretches at that time of day, or a temperature close to the dew point at that time, which would make real saturation likely. If either showed up I'd change it to `keep`.

## 3. Mistakes the AI made
| What went wrong | How I caught it | What it would have cost |
|---|---|---|
| An AI had me run head/tail on every data file and the station table, which printed real pack rows into a chat that goes into my public ai_logs | I reread the brief's "don't share the data" rule and the commands didn't fit | Sharing the pack, which the brief forbids |
| A "stuck sensor" idea said a flat value is suspicious if it equals the last live reading before the run. That's true of every run, since the run's value is its first reading | A second AI pointed it out and I checked the logic | A check that looks like evidence but discriminates nothing |
| A GPS parsing skeleton assumed every line starts with `$`. The real lines start with a logger timestamp | I ran a script that printed only the masked shape of the lines | Every GPS line would have counted as a bad checksum |

## 4. Scaling to 500 stations
**Stays automated:** gaps and replayed blocks, hard physical limits, stuck values away from a limit, a constant clock offset confirmed by GPS, and level shifts and steps against neighbours.
**Needs a human:** any `correct` action, whether a flat run at a limit (calm wind, humidity 100) is real, anything that removes a whole station or channel for weeks, and every flag the checker could not classify (it writes those as `unreviewed` with `exclude`).
**What breaks first:** the neighbour comparisons. Eight stations can be compared with each other, but 500 need peer groups by region and elevation, or a valley and a ridge look like faults. Thresholds I tuned on this pack also won't transfer. The flag count would grow past what anyone reads, so flags need ranking by data lost.
**Refuse to automate:** corrections to published climate data, and any rule that decides "real weather" for rare events without a person looking at it.

## 5. Solar noon at S04, 2025-03-20 (UTC)
**Inputs:** longitude … , day number …
**Steps:** …
**Result:** … UTC
**Cross-check against data:** …