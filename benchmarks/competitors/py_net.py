#!/usr/bin/env python3
"""The usual pure-Python way: read each Touchstone 1.x file line by line, convert to complex,
then find the S11 minimum and the -10 dB band. One process, standard library only.
Usage: py_net.py PATH... -o OUT.csv"""
import cmath
import math
import sys

from common import HEADER, NAME, collect, edges, row

UNITS = {"hz": 1.0, "khz": 1e3, "mhz": 1e6, "ghz": 1e9}


def analyze(path, thr=-10.0):
    ports = int(NAME.search(path).group(1))
    unit, fmt, seen, nums = 1e9, "ma", False, []
    with open(path) as fh:
        for line in fh:
            line = line.split("!", 1)[0].strip()
            if not line:
                continue
            if line[0] == "#":
                if not seen:
                    seen = True
                    for t in line[1:].lower().split():
                        if t in UNITS:
                            unit = UNITS[t]
                        elif t in ("ri", "ma", "db"):
                            fmt = t
                continue
            nums.extend(float(x) for x in line.split())
    per = 1 + 2 * ports * ports
    freqs, v, mags = [], [], []
    for k in range(0, len(nums), per):
        a, b = nums[k + 1], nums[k + 2]
        if fmt == "ri":
            s = complex(a, b)
        else:
            s = cmath.rect(a if fmt == "ma" else 10 ** (a / 20), math.radians(b))
        freqs.append(nums[k] * unit)
        mags.append(abs(s))
        v.append(20 * math.log10(abs(s)))
    r = min(range(len(v)), key=v.__getitem__)
    lo, hi, bw, edge = edges(freqs, v, r, thr)
    return row(path, ports, len(freqs), freqs[r], v[r], mags[r], lo, hi, bw, edge)


def main():
    args = sys.argv[1:]
    out = args[args.index("-o") + 1]
    paths = [a for i, a in enumerate(args) if a != "-o" and (i == 0 or args[i - 1] != "-o")]
    with open(out, "w") as fh:
        fh.write(HEADER)
        for p in collect(paths):
            fh.write(analyze(p))


if __name__ == "__main__":
    main()
