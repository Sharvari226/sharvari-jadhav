# Allowed values: "exclude", "correct", "keep", or None (undecided: candidates print action "?").
ACTIONS = {
    "bound:rh_pct:high": None,
    "bound:rh_pct:low": None,
    "bound:wind_kmh:low": None,
    "bound:wind_dir_deg:low": None,
    "bound:wind_dir_deg:high": None,
    "bound:rain_mm:low": None,
    "bound:ghi_wm2:low": None,
    "shift:temp_c": None,
    "shift:rh_pct": None,
    "shift:pressure_hpa": None,
}
ACTIONS["meta:position"] = None
ACTIONS.update({"step:temp_c": None, "step:rh_pct": None, "step:pressure_hpa": None})
ACTIONS.update({
    "step:pressure_hpa": "exclude",
    "bound:rh_pct:high": "exclude",
    "meta:position": "correct",
})