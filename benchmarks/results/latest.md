# blood-touchstone benchmark results

These runs were made on 2026-12-25, before the project was renamed: the raw JSON file next to this one still calls the same binary blood-net.

Every tool reads the same one-port Touchstone files (a third each in RI, MA and DB) from the page cache and writes one CSV row per file. Every CSV had the same rows as blood-touchstone's, numbers equal to a relative 1e-9. scikit-rf isn't installed and wasn't measured.


## Environment

- **date_utc**: 2026-12-25T11:44:56Z
- **load_average_1_5_15min**: 5.26 6.53 6.55
- **os**: Darwin 27.0.0 arm64
- **python**: 3.9.6
- **blood**: blood 0.0.22 (#609f4152, store vintage #97d9c993)
- **cpu**: Apple M5
- **cores**: 10
- **ram_bytes**: 34359738368
- **numpy**: numpy 2.3.5 python 3.12.16

## Results


#### 5000 files × 1,001 points (S11 resonance, -10 dB bandwidth, VSWR)

| tool | median wall | min–max wall | median CPU | peak RSS | vs fastest | status |
|---|---:|---:|---:|---:|---:|---|
| blood-touchstone | 101.3 ms | 94.3 ms–118.0 ms | 713.2 ms | 8.6 MB | 1.00× | ok |
| blood-touchstone (1 thread) | 356.3 ms | 332.4 ms–432.8 ms | 346.5 ms | 5.8 MB | 3.52× | ok |
| numpy, 1 process | 1.67 s | 1.58 s–1.90 s | 1.66 s | 28.7 MB | 16.44× | ok |
| numpy, 10 processes | 497.4 ms | 426.7 ms–722.1 ms | 3.34 s | 30.0 MB | 4.91× | ok |
| python stdlib | 4.22 s | 3.97 s–4.51 s | 4.17 s | 11.6 MB | 41.62× | ok |

#### 50000 files × 1,001 points (S11 resonance, -10 dB bandwidth, VSWR)

| tool | median wall | min–max wall | median CPU | peak RSS | vs fastest | status |
|---|---:|---:|---:|---:|---:|---|
| blood-touchstone | 1.02 s | 984.7 ms–1.74 s | 6.98 s | 35.8 MB | 1.00× | ok |
| blood-touchstone (1 thread) | 3.52 s | 3.46 s–3.59 s | 3.49 s | 33.5 MB | 3.46× | ok |
| numpy, 1 process | 16.11 s | 15.01 s–16.27 s | 15.95 s | 38.0 MB | 15.84× | ok |
| numpy, 10 processes | 3.07 s | 2.99 s–3.33 s | 24.47 s | 38.0 MB | 3.02× | ok |
| python stdlib | 41.22 s | 40.15 s–42.73 s | 40.99 s | 21.6 MB | 40.53× | ok |

#### 100000 files × 1,001 points (S11 resonance, -10 dB bandwidth, VSWR)

| tool | median wall | min–max wall | median CPU | peak RSS | vs fastest | status |
|---|---:|---:|---:|---:|---:|---|
| blood-touchstone | 2.01 s | 1.93 s–2.08 s | 13.93 s | 66.5 MB | 1.00× | ok |
| blood-touchstone (1 thread) | 6.89 s | 6.87 s–6.90 s | 6.79 s | 62.8 MB | 3.43× | ok |
| numpy, 1 process | 30.53 s | 30.45 s–30.62 s | 30.28 s | 49.0 MB | 15.20× | ok |
| numpy, 10 processes | 6.28 s | 6.21 s–6.35 s | 48.55 s | 49.4 MB | 3.13× | ok |
| python stdlib | 89.06 s | 80.26 s–97.85 s | 78.93 s | 32.8 MB | 44.34× | ok |
