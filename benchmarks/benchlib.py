"""Small, dependency-free benchmark harness shared by the blood-* projects.

Every benchmark in this series uses the same rules:

* every command runs the same number of rounds (default 10) after a warm-up round;
* rounds are interleaved (A B C, B C A, C A B, ...) so drift hits every tool alike;
* we report the median wall time, median user+system CPU time and the peak RSS
  (``ru_maxrss`` from ``wait4``) of each command;
* a command that exits non-zero, or whose output fails the project's checker, is
  reported as FAILED and is never ranked.

Only the Python standard library is used (3.9+).
"""

from __future__ import annotations

import json
import re
import os
import platform
import shlex
import shutil
import statistics
import subprocess
import sys
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Sequence

__all__ = ["Cmd", "measure_once", "run_suite", "environment", "write_results", "md_table"]


@dataclass
class Cmd:
    """One contender in a benchmark case."""

    name: str
    argv: Sequence[str]
    # Where stdout goes: None -> /dev/null, a path -> that file (truncated each run).
    stdout_path: Optional[str] = None
    stdin_path: Optional[str] = None
    cwd: Optional[str] = None
    env: Optional[Dict[str, str]] = None
    # Called after the warm-up run with the stdout path (or None); return "" when the
    # output is correct, or a short reason when it is not.
    check: Optional[Callable[[Optional[str]], str]] = None
    # Free-form notes printed beside the result (versions, flags, caveats).
    note: str = ""
    shell: bool = False
    # Exit codes that count as success (diff tools exit 1 when files differ).
    ok_codes: Sequence[int] = (0,)
    # A run longer than this is killed and the tool is reported as TIMEOUT.
    timeout_s: Optional[float] = None


def measure_once(cmd: Cmd) -> Dict[str, float]:
    out = open(cmd.stdout_path, "wb") if cmd.stdout_path else subprocess.DEVNULL
    inp = open(cmd.stdin_path, "rb") if cmd.stdin_path else subprocess.DEVNULL
    env = dict(os.environ)
    if cmd.env:
        env.update(cmd.env)
    argv = cmd.argv
    try:
        t0 = time.perf_counter()
        proc = subprocess.Popen(
            argv if not cmd.shell else " ".join(argv),
            stdout=out,
            stdin=inp,
            stderr=subprocess.PIPE,
            cwd=cmd.cwd,
            env=env,
            shell=cmd.shell,
        )
        timer = None
        timed_out = []
        if cmd.timeout_s:
            import threading

            def _kill() -> None:
                timed_out.append(True)
                proc.kill()

            timer = threading.Timer(cmd.timeout_s, _kill)
            timer.start()
        # wait4 gives the rusage of exactly this child.
        _, status, ru = os.wait4(proc.pid, 0)
        t1 = time.perf_counter()
        if timer:
            timer.cancel()
        err = proc.stderr.read().decode("utf-8", "replace") if proc.stderr else ""
        proc.returncode = os.waitstatus_to_exitcode(status) if hasattr(os, "waitstatus_to_exitcode") else (status >> 8)
    finally:
        if cmd.stdout_path:
            out.close()
        if cmd.stdin_path:
            inp.close()
    maxrss = ru.ru_maxrss
    if sys.platform != "darwin":  # Linux reports KiB, macOS bytes.
        maxrss *= 1024
    return {
        "wall_s": t1 - t0,
        "user_s": ru.ru_utime,
        "sys_s": ru.ru_stime,
        "cpu_s": ru.ru_utime + ru.ru_stime,
        "maxrss_bytes": float(maxrss),
        "exit": float(proc.returncode),
        "timeout": bool(timed_out),
        "stderr": err[:4000],
    }


def run_suite(case: str, cmds: List[Cmd], runs: int = 10, warmup: int = 1, verbose: bool = True) -> Dict:
    """Runs every command `warmup` + `runs` times, interleaved, and checks outputs."""
    results: Dict[str, Dict] = {}
    alive: List[Cmd] = []
    for c in cmds:
        r = {"name": c.name, "argv": " ".join(shlex.quote(a) for a in c.argv), "note": c.note,
             "samples": [], "status": "ok", "reason": ""}
        results[c.name] = r
        # Warm-up doubles as the correctness run.
        for _ in range(max(warmup, 1)):
            m = measure_once(c)
        if m.get("timeout"):
            r["status"] = "TIMEOUT"
            r["reason"] = f"killed after {c.timeout_s:.0f} s (one run)"
            continue
        if int(m["exit"]) not in c.ok_codes:
            r["status"] = "FAILED"
            r["reason"] = f"exit {int(m['exit'])}: {error_line(m['stderr'])}"
            continue
        if c.check:
            why = c.check(c.stdout_path)
            if why:
                r["status"] = "FAILED"
                r["reason"] = "wrong output: " + why
                continue
        alive.append(c)
    for i in range(runs):
        k = i % max(len(alive), 1)
        order = alive[k:] + alive[:k]
        for c in order:
            m = measure_once(c)
            if int(m["exit"]) not in c.ok_codes:
                results[c.name]["status"] = "FAILED"
                results[c.name]["reason"] = f"exit {int(m['exit'])} in round {i}"
            results[c.name]["samples"].append(m)
    for r in results.values():
        s = r["samples"]
        if s:
            r["median_wall_s"] = statistics.median(x["wall_s"] for x in s)
            r["min_wall_s"] = min(x["wall_s"] for x in s)
            r["max_wall_s"] = max(x["wall_s"] for x in s)
            r["median_cpu_s"] = statistics.median(x["cpu_s"] for x in s)
            r["peak_rss_mb"] = max(x["maxrss_bytes"] for x in s) / (1024 * 1024)
        for x in s:
            x.pop("stderr", None)
    out = {"case": case, "runs": runs, "warmup": warmup, "results": list(results.values())}
    if verbose:
        print(md_table(out))
        sys.stdout.flush()
    return out


def error_line(stderr: str) -> str:
    """One line for a results table: the first line that names an error, else the last line."""
    lines = [l.strip() for l in stderr.splitlines() if l.strip()]
    if not lines:
        return "(no message)"
    named = re.compile(r"Error|error|^E[A-Z]{2,}\b")  # an exception, or an errno name like ENOMEM
    pick = next((l for l in lines if named.search(l)), lines[-1])
    return pick.replace("|", "/")[:200]


def md_table(case_result: Dict) -> str:
    rows = case_result["results"]
    ok = [r for r in rows if r["status"] == "ok" and r.get("samples")]
    best = min((r["median_wall_s"] for r in ok), default=None)
    lines = [f"\n#### {case_result['case']}\n",
             "| tool | median wall | min–max wall | median CPU | peak RSS | vs fastest | status |",
             "|---|---:|---:|---:|---:|---:|---|"]
    for r in rows:
        if r["status"] == "ok" and r.get("samples"):
            rel = r["median_wall_s"] / best if best else 0
            lines.append(
                f"| {r['name']} | {fmt_s(r['median_wall_s'])} | {fmt_s(r['min_wall_s'])}–{fmt_s(r['max_wall_s'])} | "
                f"{fmt_s(r['median_cpu_s'])} | {r['peak_rss_mb']:.1f} MB | {rel:.2f}× | ok |")
        else:
            lines.append(f"| {r['name']} | – | – | – | – | – | {r['status']}: {r['reason']} |")
    return "\n".join(lines)


def fmt_s(x: float) -> str:
    if x < 1e-3:
        return f"{x * 1e6:.0f} µs"
    if x < 1:
        return f"{x * 1e3:.1f} ms"
    return f"{x:.2f} s"


def _version(argv: Sequence[str]) -> str:
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=20)
        return (p.stdout or p.stderr).strip().splitlines()[0]
    except Exception as e:  # noqa: BLE001
        return f"unavailable ({e.__class__.__name__})"


def environment(extra: Optional[Dict[str, Sequence[str]]] = None) -> Dict[str, str]:
    env = {
        "date_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "load_average_1_5_15min": " ".join(f"{x:.2f}" for x in os.getloadavg()),
        "os": f"{platform.system()} {platform.release()} {platform.machine()}",
        "python": sys.version.split()[0],
        "blood": _version([shutil.which("blood") or os.path.expanduser("~/.blood/bin/blood"), "--version"]),
    }
    if sys.platform == "darwin":
        env["cpu"] = _version(["sysctl", "-n", "machdep.cpu.brand_string"])
        env["cores"] = _version(["sysctl", "-n", "hw.ncpu"])
        env["ram_bytes"] = _version(["sysctl", "-n", "hw.memsize"])
    for k, argv in (extra or {}).items():
        env[k] = _version(argv)
    return env


def _scrub(text: str) -> str:
    """Replaces machine-specific paths: the project folder by `.`, temp folders by `$TMP`, the
    home folder by `~`."""
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    text = text.replace(here + "/", "./")
    text = re.sub(r"/(?:private/)?var/folders/[^ \"]*?/T/", "$TMP/", text)
    home = os.path.expanduser("~")
    return text.replace(home, "~") if home not in ("", "/") else text


def write_results(results_dir: str, name: str, env: Dict[str, str], cases: List[Dict], preamble: str = "") -> str:
    os.makedirs(results_dir, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    with open(os.path.join(results_dir, f"{name}-{stamp}.json"), "w") as f:
        f.write(_scrub(json.dumps({"environment": env, "cases": cases}, indent=1)))
    md = [f"# {name} benchmark results\n", preamble, "\n## Environment\n"]
    md += [f"- **{k}**: {v}" for k, v in env.items()]
    md.append("\n## Results\n")
    md += [md_table(c) for c in cases]
    text = "\n".join(md) + "\n"
    text = _scrub(text)
    with open(os.path.join(results_dir, "latest.md"), "w") as f:
        f.write(text)
    return text
