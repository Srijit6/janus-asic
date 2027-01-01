#!/usr/bin/env python3
"""Run all proofs in parallel: run.py [jobs] [task name prefixes...]. It needs yosys, sby, and yices (OSS CAD Suite)."""
import os
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
jobs, only = int((sys.argv[1:] or [os.cpu_count() // 2])[0]), tuple(sys.argv[2:])
out = Path(tempfile.mkdtemp(prefix="janus_formal_"))
names = subprocess.run(["sby", "--dumptasks", "engine.sby"], cwd=HERE, capture_output=True, text=True, check=True).stdout.split()
work = [(n, ["sby", "-f", "-d", str(out / n), "engine.sby", n], HERE) for n in names]
work += [(n, ["yosys", "-l", str(out / f"{n}.log"), "-q", f"formal/{n}.ys"], HERE.parent) for n in ("reset", "host", "core")]
work = [w for w in work if not only or w[0].startswith(only)]


def run(w):
    t = time.time()
    r = subprocess.run(w[1], cwd=w[2], capture_output=True, text=True)
    print(f"{w[0]:10} {'pass' if r.returncode == 0 else 'FAIL'}  {time.time() - t:5.0f} s", flush=True)
    return r.returncode == 0


with ThreadPoolExecutor(jobs) as pool:
    ok = list(pool.map(run, work))
if all(ok):
    shutil.rmtree(out)
print(f"{sum(ok)} of {len(ok)} proofs pass.{'' if all(ok) else f' Logs: {out}'}")
sys.exit(not all(ok))
