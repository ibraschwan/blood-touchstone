# blood-net

Batch analysis of Touchstone (`.sNp`) files for RF and antenna work, written in
[Blood](https://github.com/anomalyco/blood). For each file it finds the resonance (the deepest
point of |Sij| in dB), the bandwidth below a threshold such as -10 dB, and the VSWR. It reads
whole folders of simulation or VNA results on every core and writes a CSV or JSON table.

```console
$ blood-net antenna.s1p
file              antenna.s1p
ports, points     1, 1001 (1001 in band)
resonance         28.416 GHz
minimum S11       -30.19 dB
return loss       30.19 dB
VSWR              1.064
bandwidth         4.268 GHz  (26.366 GHz to 30.634 GHz at -10.0 dB)
fractional bw     15.02 %

$ blood-net results/ --band 23GHz:33GHz -o summary.csv
```

Status: **MVP, pre-alpha** (like Blood itself). Built and tested with Blood 0.0.22 on macOS arm64.
The name needs to change before this is published: another public Blood project (an HTTP and MCP
library) is already called blood-net. See [../AWESOME-BLOOD-ENTRIES.md](../AWESOME-BLOOD-ENTRIES.md).

## Build

```sh
blood test                               # unit tests (Blood)
blood build bnet.main -o blood-net       # release binary
python3 tests/test_cli.py ./blood-net    # black-box tests (Python standard library only)
```

`BLOOD_THREADS=N` sets the number of worker threads (default: all cores).

## Usage

```
blood-net PATH... [--param Sij] [--band LO:HI] [--threshold T] [--csv | --json] [-o OUT]
  PATH        a .sNp file or a folder (searched recursively for .sNp files)
  --param     the parameter to analyze, default S11
  --band      frequency band, e.g. 23GHz:33GHz, 900MHz:, :2.4e9 (Hz without a unit)
  --threshold bandwidth level in dB, default -10dB
  --csv/--json  one row per file (the default for several files); text for a single file
  -o OUT      write to a file; .csv or .json picks the format
```

The CSV columns are `file,ports,points,band_points,resonance_hz,min_db,vswr,f_low_hz,f_high_hz,bandwidth_hz,edge,error`.
`edge` says whether the region below the threshold is `closed` (both crossings found),
`open-low`, `open-high` or `open` (it runs into the band's edge, so the bandwidth is a lower
bound), or `none` (the minimum stays above the threshold). A file that can't be read gets a row
with an `error` and the exit code becomes 1; usage and I/O errors exit with 2.

[examples/](examples/) has a resonator and a band-stop filter generated from circuit formulas,
and `run-examples.sh`, whose output is in `output.txt`.

### What is computed

* dB is `20 log10 |Sij|`, from any of the RI, MA and DB formats.
* The resonance is the data point with the lowest dB inside the band. It isn't interpolated
  between points, so it is as fine as the frequency grid.
* The bandwidth is the run of points at or below the threshold that contains the resonance.
  Each end is the threshold crossing, interpolated linearly in dB against frequency.
* VSWR is `(1 + |Sii|) / (1 - |Sii|)` at the resonance, and is only given for reflection
  parameters (`S11`, `S22`, …).

### Touchstone support

* Version 1.x files with 1 to 99 ports, named `.sNp`, and version 2.x files with
  `[Number of Ports]`. Other keywords, such as `[Reference]` or the 2.1 additions, are
  ignored.
* The option line (`# GHz S MA R 50`, any order and case; the defaults are GHz, MA and 50 Ω),
  comments, continuation lines, tabs and CRLF.
* Version 1 two-port files use the order S11 S21 S12 S22; their noise data (the block where the
  frequency goes down) is skipped. Version 2.0 supports `[Two-Port Data Order]`, checks
  `[Number of Frequencies]` and only accepts `[Matrix Format] Full`.
* Only S-parameters are read: Y, Z, H and G files, mixed-mode data and `Lower`/`Upper` matrices
  are rejected with a message. Frequencies must increase.

## Tests

* `src/net_tests.blood` (5 tests): port counts from file names, the three formats and their
  defaults, two-port order, continuation lines, noise data and version 2.0, the analysis on a
  hand-computed curve (crossings, open edges, VSWR), and number formatting and argument
  parsing.
* `tests/test_cli.py` (811 checks) is independent of the Blood code. It holds its own Touchstone
  reader and analysis, written from the Touchstone 1.1 and 2.0 specs, and runs both on random
  files: 1–4 ports, all formats and units, comments, tabs, CRLF, continuation lines, option
  lines in any order and case, noise data, and version 2.0 keywords and data orders. Every CSV
  row must match the reference, with numbers equal to a relative 1e-9.
* It also checks circuit models with known answers. For a series RLC resonator, the lowest
  |S11| must be at the grid point nearest `f0 = 1/(2π√(LC))`, with `S11 = (R − 50)/(R + 50)`
  and `VSWR = 50/R` there.
* Last, it checks bands, thresholds, open edges, JSON and text output, malformed files and
  exit codes.
* Mutation check: three deliberate bugs were planted one at a time. Swapping the v1 two-port
  order failed 29 checks, and moving the bandwidth edge by one point failed 61. Mis-scaling MA
  angles failed only 1, because the outputs depend on |S| alone; the unit tests cover angle
  conversion.

## Benchmark

`benchmarks/run` writes 100,000 one-port files (1,001 points each, a dip at a random frequency
between 20 and 40 GHz, a third each in RI, MA and DB; 3.3 GB) and times every tool on the
first 5,000, 50,000 and all 100,000. Each tool writes the same CSV, and the CSVs were compared
row by row with blood-net's: all equal, numbers to a relative 1e-9.

The contenders:

* `python stdlib`: a plain Python 3.9 reader and analysis (`competitors/py_net.py`).
* `numpy`: the same analysis vectorised with NumPy 2.3.5 on Python 3.12
  (`competitors/np_net.py`), in 1 process and in 10 processes (`multiprocessing`). NumPy
  isn't installed system-wide, so the copy that ships inside the Codex runtime on this machine
  was used; nothing was installed.
* scikit-rf isn't installed and wasn't measured.

Results from one run on 2026-12-25 (Apple M5, 10 cores, macOS; files in the page cache):

| files | blood-net | blood-net, 1 thread | NumPy, 1 process | NumPy, 10 processes | Python |
|---:|---:|---:|---:|---:|---:|
| 5,000 | **101 ms** | 356 ms | 1.67 s | 497 ms | 4.22 s |
| 50,000 | **1.02 s** | 3.52 s | 16.1 s | 3.07 s | 41.2 s |
| 100,000 | **2.01 s** | 6.89 s | 30.5 s | 6.28 s | 89.1 s |

* blood-net on all cores was the fastest here: 3.0–4.9× faster than NumPy on 10 processes,
  15–17× faster than NumPy on one process, and 40–44× faster than plain Python.
* On one thread, blood-net was 4.4–4.7× faster than NumPy on one process. NumPy on 10 processes
  was a little faster than single-threaded blood-net at 50,000 and 100,000 files (3.07 s vs
  3.52 s, 6.28 s vs 6.89 s).
* Peak memory was 8.6 MB at 5,000 files and 66.5 MB at 100,000, where blood-net keeps every
  result row until the end to write them in order. The NumPy multiprocess figure (49 MB) is
  the largest single process, not the sum over workers.
* The machine is shared and was busy: the load average was 5–7 during the run, and I was
  building other projects at the same time. The 50,000-file blood-net run had one 1.74 s
  outlier. Treat the numbers as indicative: run `benchmarks/run` again on a quiet machine for
  your own. Every sample and the environment are in
  [benchmarks/results/](benchmarks/results/).

```sh
benchmarks/run --data /tmp/net-data     # 3.3 GB of generated files; about 15 minutes
```

## Limits

* One parameter per run, and one resonance per file (the global minimum in the band). There's
  no multi-band or multi-dip search yet.
* No de-embedding, no impedance renormalisation (`R` is read but not used), no Smith chart or
  plots.
* Per-port reference impedances (`[Reference]`) and version 2.1 keywords are ignored, and
  mixed-mode parameters are rejected.

## License

MIT. See [LICENSE](LICENSE).
