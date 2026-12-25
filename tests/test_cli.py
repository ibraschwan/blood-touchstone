#!/usr/bin/env python3
"""Black-box tests for blood-touchstone, independent of the Blood code (Python standard library only).

* A separate Touchstone reader and analysis, written from the Touchstone 1.1/2.0 specs, runs on
  random files: 1-4 ports, RI/MA/DB, Hz/kHz/MHz/GHz, comments, tabs, CRLF, continuation lines,
  option lines in any order and case, two-port noise data, version 2.0 keywords and data orders.
  Every CSV row must match it (numbers to a relative 1e-9).
* Circuit models with a known answer: a series RLC resonator's minimum |S11| must be at the grid
  point nearest f0 = 1/(2 pi sqrt(LC)), with S11 = (R - 50)/(R + 50) and VSWR = 50/R there.
* Bands, thresholds and open band edges; JSON and text output; malformed files and exit codes.

Usage: python3 tests/test_cli.py [./blood-touchstone]
"""
import cmath
import csv
import io
import json
import math
import os
import random
import shutil
import subprocess
import sys
import tempfile

BIN = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "..", "blood-touchstone"))
failures = 0
checks = 0


def check(cond, what):
    global failures, checks
    checks += 1
    if not cond:
        failures += 1
        print("FAIL:", what)


# ---- the reference implementation ----

class Bad(Exception):
    pass


UNITS = {"hz": 1.0, "khz": 1e3, "mhz": 1e6, "ghz": 1e9}


def ref_parse(text, name_ports):
    unit, fmt, z0, seen = 1e9, "ma", 50.0, False
    ports, v2, order12, in_data, want, ended, first = name_ports, False, False, True, 0, False, True
    freqs, data, cur = [], [], []
    for raw in text.splitlines():
        if ended:
            break
        line = raw.split("!", 1)[0].strip()
        if not line:
            continue
        if line.startswith("["):
            kw, _, rest = line[1:].partition("]")
            kw = kw.lower()
            arg = rest.split()[0] if rest.split() else ""
            if first:
                if kw != "version" or not arg.startswith("2."):
                    raise Bad("version")
                v2, in_data = True, False
            elif not v2:
                raise Bad("keyword in v1")
            elif kw == "number of ports":
                ports = int(arg)
            elif kw == "two-port data order":
                if arg not in ("12_21", "21_12"):
                    raise Bad("order")
                order12 = arg == "12_21"
            elif kw == "number of frequencies":
                want = int(arg)
            elif kw == "matrix format":
                if arg.lower() != "full":
                    raise Bad("matrix")
            elif kw == "mixed-mode order":
                raise Bad("mixed")
            elif kw == "network data":
                in_data = True
            elif kw in ("noise data", "end"):
                ended = True
            first = False
            continue
        first = False
        if line.startswith("#"):
            if seen:
                continue
            seen = True
            toks = line[1:].split()
            i = 0
            while i < len(toks):
                t = toks[i].lower()
                if t in UNITS:
                    unit = UNITS[t]
                elif t in ("ri", "ma", "db"):
                    fmt = t
                elif t == "s":
                    pass
                elif t == "r":
                    z0 = float(toks[i + 1])
                    i += 1
                else:
                    raise Bad("option " + t)
                i += 1
            continue
        if not in_data:
            continue
        if not ports:
            raise Bad("ports")
        per = 1 + 2 * ports * ports
        for tok in line.split():
            v = float(tok)
            if not cur and not v2 and ports == 2 and freqs and v * unit <= freqs[-1]:
                ended = True
                break
            cur.append(v)
            if len(cur) == per:
                f = cur[0] * unit
                if freqs and f <= freqs[-1]:
                    raise Bad("order of frequencies")
                freqs.append(f)
                m = {}
                for i in range(ports):
                    for j in range(ports):
                        fi, fj = (j, i) if ports == 2 and not order12 else (i, j)
                        a, b = cur[1 + 2 * (fi * ports + fj)], cur[2 + 2 * (fi * ports + fj)]
                        if fmt == "ri":
                            m[i, j] = complex(a, b)
                        else:
                            mag = a if fmt == "ma" else 10 ** (a / 20)
                            m[i, j] = cmath.rect(mag, math.radians(b))
                data.append(m)
                cur = []
    if cur or not freqs:
        raise Bad("incomplete or empty")
    if v2 and want and want != len(freqs):
        raise Bad("count")
    return ports, freqs, data


def ref_analyze(ports, freqs, data, pi=0, pj=0, lo=0.0, hi=math.inf, thr=-10.0):
    if pi >= ports or pj >= ports:
        raise Bad("param")
    idx = [k for k, f in enumerate(freqs) if lo <= f <= hi]
    if not idx:
        raise Bad("band")
    b0, b1 = idx[0], idx[-1] + 1
    v = {k: 20 * math.log10(abs(data[k][pi, pj])) for k in idx}
    r = min(idx, key=lambda k: (v[k], k))
    mag = abs(data[r][pi, pj])
    vswr = ((1 + mag) / (1 - mag) if mag < 1 else math.inf) if pi == pj else None
    out = dict(ports=ports, points=len(freqs), band_points=b1 - b0, resonance_hz=freqs[r], min_db=v[r], vswr=vswr,
               f_low_hz=None, f_high_hz=None, bandwidth_hz=0.0, edge="none")
    if v[r] > thr:
        return out
    a = r
    while a > b0 and v[a - 1] <= thr:
        a -= 1
    z = r
    while z + 1 < b1 and v[z + 1] <= thr:
        z += 1
    cross = lambda p, q: freqs[p] + (thr - v[p]) * (freqs[q] - freqs[p]) / (v[q] - v[p])  # noqa: E731
    open_lo, open_hi = a == b0, z + 1 == b1
    out["f_low_hz"] = freqs[b0] if open_lo else cross(a - 1, a)
    out["f_high_hz"] = freqs[b1 - 1] if open_hi else cross(z + 1, z)
    out["bandwidth_hz"] = out["f_high_hz"] - out["f_low_hz"]
    out["edge"] = "open" if open_lo and open_hi else "open-low" if open_lo else "open-high" if open_hi else "closed"
    return out


# ---- random files ----

def rand_value(r, fmt, mag):
    ang = r.uniform(-180, 180)
    if fmt == "ri":
        c = cmath.rect(mag, math.radians(ang))
        return f"{c.real!r} {c.imag!r}"
    if fmt == "ma":
        return f"{mag!r} {ang!r}"
    return f"{20 * math.log10(mag)!r} {ang!r}"


def rand_file(r):
    ports = r.choice([1, 1, 1, 2, 2, 2, 3, 4])
    fmt = r.choice(["ri", "ma", "db"])
    unit = r.choice(["hz", "khz", "mhz", "ghz"])
    scale = UNITS[unit]
    v2 = r.random() < 0.25
    order12 = r.random() < 0.5
    n = r.randrange(1, 120)
    f0 = r.uniform(1e8, 4e10) / scale
    step = r.uniform(1e5, 5e7) / scale
    # a resonance-like dip in every parameter, plus noise
    dip = r.randrange(n)
    depth = r.uniform(0.001, 0.9)
    width = r.uniform(1, 30)
    nl = r.choice(["\n", "\r\n"])
    sp = lambda: r.choice([" ", "  ", "\t", " \t "])  # noqa: E731
    opts = [unit.upper() if r.random() < 0.5 else unit, "S", fmt.upper() if r.random() < 0.5 else fmt]
    if r.random() < 0.7:
        opts.append(f"R {r.choice([50, 75, 50.0])}")
    r.shuffle(opts)
    out = []
    if v2:
        out.append("[Version] 2.0")
    if r.random() < 0.6:
        out.append("! " + r.choice(["simulated", "measured by VNA", "çalışma ölçümü"]))
    if r.random() < 0.9 or v2:
        out.append("# " + sp().join(opts) + r.choice(["", "  ! trailing comment"]))
        if r.random() < 0.2:
            out.append("# Hz S RI R 1")  # a second option line is ignored
    if v2:
        out.append(f"[Number of Ports] {ports}")
        if ports == 2:
            out.append(f"[Two-Port Data Order] {'12_21' if order12 else '21_12'}")
        out.append(f"[Number of Frequencies] {n}")
        if r.random() < 0.3:
            out.append("[Reference] " + " ".join(["50"] * ports))
        if r.random() < 0.3:
            out.append("[Matrix Format] Full")
        out.append("[Network Data]")
    for k in range(n):
        f = f0 + k * step
        vals = []
        for i in range(ports * ports):
            mag = max(1e-4, min(1.5, 1 - depth / (1 + ((k - dip) / width) ** 2) + r.uniform(-0.01, 0.01)))
            vals.append(rand_value(r, fmt, mag))
        ftxt = repr(f) if r.random() < 0.8 else f"{f:.17e}"
        if ports <= 2:
            out.append(ftxt + sp() + sp().join(vals) + r.choice(["", " ! c"]))
        else:
            # version 1 style: at most four pairs per line, continuation lines after that
            rows = [vals[i:i + 4] for i in range(0, len(vals), 4)]
            out.append(ftxt + sp() + sp().join(rows[0]))
            out.extend(sp() + sp().join(row) for row in rows[1:])
    if ports == 2 and not v2 and r.random() < 0.3:
        out.append("! noise parameters")
        out.append(f"{f0!r} 1.5 0.3 45 0.2")
        out.append(f"{f0 + step!r} 1.6 0.3 46 0.2")
    if v2:
        if ports == 2 and r.random() < 0.3:
            out.append("[Noise Data]")
            out.append(f"{f0!r} 1.5 0.3 45 0.2")
        out.append("[End]")
    text = nl.join(out) + r.choice([nl, ""])
    return ports, text


def run(args):
    return subprocess.run([BIN] + args, capture_output=True)


def close(a, b, rel=1e-9, abs_=1e-9):
    if a is None or b is None:
        return a is None and b is None
    if math.isinf(a) or math.isinf(b):
        return a == b
    return abs(a - b) <= max(abs_, rel * max(abs(a), abs(b)))


def parse_csv(text):
    rows = list(csv.DictReader(io.StringIO(text)))
    for row in rows:
        for k in ("resonance_hz", "min_db", "vswr", "f_low_hz", "f_high_hz", "bandwidth_hz"):
            row[k] = float(row[k]) if row[k] else None
    return rows


def compare(row, want, what):
    ok = all(str(want[k]) == row[k] for k in ("ports", "points", "band_points")) and row["edge"] == want["edge"]
    ok = ok and all(close(row[k], want[k]) for k in ("resonance_hz", "min_db", "vswr", "f_low_hz", "f_high_hz", "bandwidth_hz"))
    check(ok, f"{what}: got {row} want {want}")


def main():
    tmp = tempfile.mkdtemp(prefix="blood-touchstone-test-")
    r = random.Random(20261225)
    # 1. random files against the reference, in one batch (parallel) and one by one
    d = os.path.join(tmp, "batch")
    os.makedirs(os.path.join(d, "sub"))
    want = {}
    for i in range(400):
        ports, text = rand_file(r)
        name = os.path.join(d, "sub" if i % 3 == 0 else "", f"f{i:03d}.{'S' if i % 7 == 0 else 's'}{ports}p")
        open(name, "w", newline="").write(text)
        want[name] = ref_parse(text, ports)
    open(os.path.join(d, "notes.txt"), "w").write("not a touchstone file\n")
    p = run([d, "--csv"])
    rows = parse_csv(p.stdout.decode())
    check(p.returncode == 0 and len(rows) == 400, f"batch: exit {p.returncode}, {len(rows)} rows, {p.stderr[:300]!r}")
    check([row["file"] for row in rows] == sorted(want, key=lambda s: s.encode()), "batch: files in sorted path order")
    for row in rows:
        compare(row, ref_analyze(*want[row["file"]]), row["file"])
    # options: band, threshold, other parameters
    names = sorted(want)
    for i in range(150):
        name = r.choice(names)
        ports, freqs, data = want[name]
        pi, pj = r.randrange(ports), r.randrange(ports)
        lo = r.choice([0.0, r.uniform(freqs[0], freqs[-1])])
        hi = r.choice([math.inf, r.uniform(lo, freqs[-1] * 1.01)])
        thr = r.choice([-10.0, -3.0, -1.0, -20.0, r.uniform(-15, -0.5)])
        args = [name, "--csv", "--param", f"S{pi + 1}{pj + 1}", "--threshold", f"{thr!r}dB",
                "--band", f"{'' if lo == 0 else repr(lo)}:{'' if hi == math.inf else repr(hi / 1e6) + 'MHz'}"]
        p = run(args)
        rows = parse_csv(p.stdout.decode())
        hi_hz = hi if hi == math.inf else float(repr(hi / 1e6)) * 1e6
        try:
            w = ref_analyze(ports, freqs, data, pi, pj, lo, hi_hz, thr)
        except Bad:
            check(p.returncode == 1 and rows and rows[0]["error"], f"options {args}: expected an error row")
            continue
        check(p.returncode == 0 and len(rows) == 1, f"options {args}: exit {p.returncode}")
        if rows:
            compare(rows[0], w, f"options {args}")
    # 2. circuit models with known answers
    for i in range(40):
        R = r.uniform(5, 45)
        L = r.uniform(0.2e-9, 20e-9)
        f0 = r.uniform(5e8, 4e10)
        C = 1 / ((2 * math.pi * f0) ** 2 * L)
        step = f0 / r.choice([20000, 50000])
        n = 801
        start = f0 - step * r.uniform(300, 500)
        lines = ["# Hz S RI R 50"]
        grid = []
        for k in range(n):
            f = start + k * step
            w_ = 2 * math.pi * f
            z = complex(R, w_ * L - 1 / (w_ * C))
            g = (z - 50) / (z + 50)
            grid.append(f)
            lines.append(f"{f!r} {g.real!r} {g.imag!r}")
        path = os.path.join(tmp, f"rlc{i}.s1p")
        open(path, "w").write("\n".join(lines) + "\n")
        rows = parse_csv(run([path, "--csv"]).stdout.decode())
        g0 = abs((R - 50) / (R + 50))
        # the minimum is at one of the two grid points around f0 (X grows fastest below f0, so
        # it isn't always the nearer one)
        check(rows and abs(rows[0]["resonance_hz"] - f0) <= step * 1.0001, f"rlc {i}: resonance {rows and rows[0]['resonance_hz']} vs {f0}")
        # the reactance there is under 0.3 ohm, so S11 is within 0.02 dB of (R-50)/(R+50)
        check(rows and abs(rows[0]["min_db"] - 20 * math.log10(g0)) < 0.02, f"rlc {i}: min dB {rows and rows[0]['min_db']} vs {20 * math.log10(g0)}")
        check(rows and abs(rows[0]["vswr"] - 50 / R) < 0.01 * 50 / R, f"rlc {i}: VSWR {rows and rows[0]['vswr']} vs {50 / R}")
    # 3. JSON and text
    name = names[5]
    p = run([name, "--json"])
    doc = json.loads(p.stdout)
    w = ref_analyze(*want[name])
    check(len(doc) == 1 and doc[0]["file"] == name and doc[0]["edge"] == w["edge"] and close(doc[0]["min_db"], w["min_db"]), "json output")
    out_json = os.path.join(tmp, "all.json")
    p = run([d, "-o", out_json])
    check(p.returncode == 0 and len(json.load(open(out_json))) == 400, "-o x.json writes JSON")
    p = run([os.path.join(os.path.dirname(BIN), "examples", "antenna.s1p")])
    t = p.stdout.decode()
    check(p.returncode == 0 and "resonance         28.416 GHz" in t and "VSWR              1.064" in t, f"text report: {t}")
    # 4. malformed files
    bad = {
        "incomplete.s1p": "# GHz S RI\n1 0.5 0.1\n2 0.5\n",
        "decreasing.s1p": "# GHz S RI\n2 0.5 0.1\n1 0.5 0.1\n",
        "yparams.s1p": "# GHz Y RI\n1 0.5 0.1\n",
        "notnumber.s1p": "# GHz S RI\n1 0.5 x\n",
        "empty.s1p": "! nothing\n",
        "unknown.s1p": "# GHz S RI Q 3\n1 0.5 0.1\n",
        "count.s2p": "[Version] 2.0\n# GHz S RI\n[Number of Ports] 2\n[Two-Port Data Order] 12_21\n[Number of Frequencies] 3\n[Network Data]\n1 1 0 0 0 0 0 1 0\n[End]\n",
        "lower.s2p": "[Version] 2.0\n# GHz S RI\n[Number of Ports] 2\n[Matrix Format] Lower\n[Network Data]\n1 1 0 0 0 1 0\n",
        "v1keyword.s1p": "# GHz S RI\n[Number of Ports] 1\n1 0.5 0.1\n",
    }
    bd = os.path.join(tmp, "bad")
    os.makedirs(bd)
    for n_, text in bad.items():
        open(os.path.join(bd, n_), "w").write(text)
        try:
            ref_parse(text, int(n_[-2]))
            check(False, f"reference accepted {n_}")
        except (Bad, ValueError, IndexError):
            pass
    p = run([bd, "--csv"])
    rows = parse_csv(p.stdout.decode())
    check(p.returncode == 1 and len(rows) == len(bad) and all(row["error"] for row in rows), f"bad files: {rows}")
    check(b"could not be analyzed" in p.stderr, "bad files: summary on stderr")
    p = run([os.path.join(bd, "decreasing.s1p")])
    check(p.returncode == 1 and b"frequencies must increase" in p.stderr, f"single bad file: {p.stderr!r}")
    for args in ([], ["--band", "5GHz:1GHz", d], ["--param", "S0", d], ["--threshold", "x", d], ["--bogus", d]):
        check(run(args).returncode == 2, f"usage error for {args}")
    check(run([os.path.join(tmp, "missing.s1p")]).returncode == 2, "missing file -> 2")
    shutil.rmtree(tmp)
    print(f"{checks - failures}/{checks} checks passed")
    if failures:
        sys.exit(1)
    print("ok: all black-box checks passed")


if __name__ == "__main__":
    main()
