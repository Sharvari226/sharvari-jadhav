"""
Compare logger timestamp prefix vs GPS time inside RMC sentences.
Run: python gps_clock.py <folder containing gps\\*.nmea>
Prints per-station summary of (logger - gps) offset in seconds, and the
runs where the offset is constant. Review locally; describe findings in
your own words rather than pasting this output anywhere.
"""
import sys, glob, os
from datetime import datetime
from statistics import median


def checksum_ok(sentence):
    if not sentence.startswith("$") or "*" not in sentence:
        return False
    body, _, given = sentence[1:].partition("*")
    c = 0
    for ch in body:
        c ^= ord(ch)
    try:
        return c == int(given[:2], 16)
    except ValueError:
        return False


def parse_line(line):
    """'YYYY-MM-DD HH:MM:SS,$GPRMC,...*CS' -> (logger_dt, sentence) or None."""
    prefix, sep, sentence = line.strip().partition(",")
    if not sep:
        return None
    try:
        logger_dt = datetime.strptime(prefix, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None
    return logger_dt, sentence


def rmc_time(sentence):
    f = sentence.split("*")[0].split(",")
    if not f[0].endswith("RMC") or len(f) < 10:
        return None
    try:
        hhmmss, date = f[1].split(".")[0], f[9]
        return datetime.strptime(date + hhmmss, "%d%m%y%H%M%S")
    except ValueError:
        return None


def main(folder):
    for path in sorted(glob.glob(os.path.join(folder, "gps", "*.nmea"))
                       or glob.glob(os.path.join(folder, "*.nmea"))):
        st = os.path.basename(path).split(".")[0]
        rows, bad_cs, unparsed = [], 0, 0
        for line in open(path, errors="replace"):
            if not line.strip():
                continue
            p = parse_line(line)
            if p is None:
                unparsed += 1
                continue
            logger_dt, sent = p
            if not checksum_ok(sent):
                bad_cs += 1
                continue
            g = rmc_time(sent)
            if g is not None:
                rows.append((logger_dt, int((logger_dt - g).total_seconds())))
        print(f"\n[{st}] rmc_used={len(rows)} bad_checksum={bad_cs} unparsed={unparsed}")
        if not rows:
            continue
        offs = [o for _, o in rows]
        print(f"  offset sec: min={min(offs)} median={median(offs)} max={max(offs)} "
              f"distinct={len(set(offs))}")
        # constant-offset runs, so you can see where the clock changed
        runs, start = [], 0
        for i in range(1, len(rows) + 1):
            if i == len(rows) or rows[i][1] != rows[start][1]:
                runs.append((rows[start][0], rows[i - 1][0], rows[start][1], i - start))
                start = i
        print(f"  constant-offset runs: {len(runs)}")
        for a, b, o, n in runs[:8]:
            print(f"    {a:%Y-%m-%d %H:%M} -> {b:%Y-%m-%d %H:%M}  offset={o}s  n={n}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python gps_clock.py <pack_folder>")
    main(sys.argv[1])