#!/usr/bin/env python3
"""A NumPy version: each file is parsed with np.fromstring after the comment and option lines
are removed, then the conversion, dB, minimum and band edges are vectorised.
`--jobs N` spreads the files over N processes (multiprocessing, results in order).
Usage: np_net.py PATH... -o OUT.csv [--jobs N]"""
import multiprocessing
import re
import sys

import numpy as np

from common import HEADER, NAME, collect, row

UNITS = {"hz": 1.0, "khz": 1e3, "mhz": 1e6, "ghz": 1e9}
COMMENT = re.compile(r"!.*")
OPTION = re.compile(r"^[ \t]*#(.*)$", re.M)


def analyze(path, thr=-10.0):
    ports = int(NAME.search(path).group(1))
    with open(path) as fh:
        text = COMMENT.sub("", fh.read())
    unit, fmt = 1e9, "ma"
    m = OPTION.search(text)
    if m:
        for t in m.group(1).lower().split():
            if t in UNITS:
                unit = UNITS[t]
            elif t in ("ri", "ma", "db"):
                fmt = t
        text = OPTION.sub("", text)
    d = np.fromstring(text, sep=" ").reshape(-1, 1 + 2 * ports * ports)
    freqs = d[:, 0] * unit
    a, b = d[:, 1], d[:, 2]
    if fmt == "ri":
        mag = np.hypot(a, b)
    elif fmt == "ma":
        mag = np.abs(a)
    else:
        mag = 10 ** (a / 20)
    v = 20 * np.log10(mag)
    r = int(np.argmin(v))
    n = len(freqs)
    if v[r] > thr:
        return row(path, ports, n, freqs[r], v[r], mag[r], None, None, 0.0, "none")
    above_lo = np.nonzero(v[:r] > thr)[0]
    above_hi = np.nonzero(v[r + 1:] > thr)[0]
    if len(above_lo):
        p = above_lo[-1]
        lo = freqs[p] + (thr - v[p]) * (freqs[p + 1] - freqs[p]) / (v[p + 1] - v[p])
    else:
        lo = freqs[0]
    if len(above_hi):
        q = r + 1 + above_hi[0]
        hi = freqs[q] + (thr - v[q]) * (freqs[q - 1] - freqs[q]) / (v[q - 1] - v[q])
    else:
        hi = freqs[-1]
    ol, oh = not len(above_lo), not len(above_hi)
    edge = "open" if ol and oh else "open-low" if ol else "open-high" if oh else "closed"
    return row(path, ports, n, freqs[r], v[r], mag[r], lo, hi, hi - lo, edge)


def main():
    args = sys.argv[1:]
    out = args[args.index("-o") + 1]
    jobs = int(args[args.index("--jobs") + 1]) if "--jobs" in args else 1
    skip = {i + 1 for i, a in enumerate(args) if a in ("-o", "--jobs")}
    paths = [a for i, a in enumerate(args) if i not in skip and a not in ("-o", "--jobs")]
    files = collect(paths)
    with open(out, "w") as fh:
        fh.write(HEADER)
        if jobs == 1:
            for p in files:
                fh.write(analyze(p))
        else:
            with multiprocessing.Pool(jobs) as pool:
                for line in pool.imap(analyze, files, chunksize=64):
                    fh.write(line)


if __name__ == "__main__":
    main()
