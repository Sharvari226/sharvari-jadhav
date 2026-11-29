import re, sys
p = sys.argv[1]  # e.g. gps\S01.nmea
lines = open(p, errors="replace").read().splitlines()
mask = lambda s: re.sub(r"[A-Za-z]", "a", re.sub(r"\d", "9", s))
print("lines not starting with $:", sum(not l.startswith("$") for l in lines))
for l in lines[:3]:
    print(mask(l)[:100])
    