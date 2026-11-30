# Allowed values: "exclude", "correct", "keep". None = not reviewed yet.
# Unreviewed or unknown keys fall back to DEFAULT_ACTION and are marked in the issue text.
DEFAULT_ACTION = "exclude"      # never "correct": an unreviewed candidate has no method to put in the note
UNREVIEWED_PREFIX = "unreviewed: "

ACTIONS = {
    "bound:rh_pct:high": "exclude",
    "bound:rh_pct:low": None,
    "bound:wind_kmh:low": None,
    "bound:wind_dir_deg:low": None,
    "bound:wind_dir_deg:high": None,
    "bound:rain_mm:low": None,
    "bound:ghi_wm2:low": None,
    "shift:temp_c": None,
    "shift:rh_pct": None,
    "shift:pressure_hpa": None,
    "step:temp_c": None,
    "step:rh_pct": None,
    "step:pressure_hpa": "exclude",
    "meta:position": "correct",   # must become conditional inside meta.check_position
}

def resolve(key):
    """Return (action, reviewed). Missing or None -> (DEFAULT_ACTION, False). Invalid value -> error."""
    a = ACTIONS.get(key)
    if a is None:
        return DEFAULT_ACTION, False
    if a not in ("exclude", "correct", "keep"):
        raise ValueError(f"policy.ACTIONS[{key!r}] must be exclude, correct, keep or None")
    return a, True