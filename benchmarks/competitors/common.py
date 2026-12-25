"""Shared by the Python competitors: file collection, the analysis rules and the CSV row."""
import math
import os
import re

HEADER = "file,ports,points,band_points,resonance_hz,min_db,vswr,f_low_hz,f_high_hz,bandwidth_hz,edge,error\n"
NAME = re.compile(r"\.s(\d+)p$", re.I)


def collect(paths):
    out = []
    for p in paths:
        if os.path.isdir(p):
            for dp, dn, fn in os.walk(p):
                dn.sort()
                out.extend(os.path.join(dp, f) for f in fn if NAME.search(f))
        else:
            out.append(p)
    return sorted(out, key=lambda s: s.encode())


def edges(freqs, v, r, thr):
    """Bandwidth edges around index r, as blood-touchstone defines them (lists or arrays)."""
    n = len(freqs)
    if v[r] > thr:
        return None, None, 0.0, "none"
    a = r
    while a > 0 and v[a - 1] <= thr:
        a -= 1
    z = r
    while z + 1 < n and v[z + 1] <= thr:
        z += 1
    lo = freqs[0] if a == 0 else freqs[a - 1] + (thr - v[a - 1]) * (freqs[a] - freqs[a - 1]) / (v[a] - v[a - 1])
    hi = freqs[n - 1] if z + 1 == n else freqs[z + 1] + (thr - v[z + 1]) * (freqs[z] - freqs[z + 1]) / (v[z] - v[z + 1])
    edge = "open" if a == 0 and z + 1 == n else "open-low" if a == 0 else "open-high" if z + 1 == n else "closed"
    return float(lo), float(hi), float(hi - lo), edge


def row(path, ports, n, f_res, min_db, mag, lo, hi, bw, edge):
    vswr = (1 + mag) / (1 - mag) if mag < 1 else math.inf
    e = lambda x: "" if x is None else repr(float(x))  # noqa: E731
    return f"{path},{ports},{n},{n},{float(f_res)!r},{float(min_db)!r},{float(vswr)!r},{e(lo)},{e(hi)},{float(bw)!r},{edge},\n"
