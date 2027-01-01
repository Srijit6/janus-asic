#!/usr/bin/env python3
"""Measure the margins on the RTL with the loopback self-test, and write docs/data/margin_*.csv. tools/plots.py makes the plots."""
import copy
import csv
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from cocotb_tools.runner import get_runner

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT / "sw")]
from janus.asm import assemble      # noqa: E402
from janus.sweep import events      # noqa: E402

build, out = HERE / "sim_build", HERE / "sim_build" / "out"
out.mkdir(parents=True, exist_ok=True)
for f in out.iterdir():
    f.unlink()
runner = get_runner("icarus")
files = ["project.sv", "janus_core.sv", "janus_engine.sv", "janus_spi.v", "janus_fifo.v", "janus_store.sv"]
runner.build(sources=[ROOT / "src" / f for f in files] + [HERE / "tb_sweep.v"], hdl_toplevel="tb_sweep", build_dir=build,
             build_args=["-g2012", "-DJANUS_SIM"], timescale=("1ns", "1ps"), always=True)
n = len(events(assemble((ROOT / "programs" / "spi_cpha0.jan").read_text())))
jobs = [("uart", tol) for tol in range(0, 45, 5)] + [("spi", i) for i in range(n)]


def one(job):
    name = f"{job[0]}_{job[1]}"
    (build / name).mkdir(exist_ok=True)
    copy.deepcopy(runner).test(hdl_toplevel="tb_sweep", test_module="test_sweep", test_dir=HERE, build_dir=build,
                               results_xml=str(build / name / "results.xml"), log_file=build / name / "log.txt",
                               extra_env={"JOB": f"{job[0]},{job[1]}", "OUT": str(out)})
    return json.loads((out / f"{name}.json").read_text())


with ThreadPoolExecutor(int(sys.argv[1]) if sys.argv[1:] else os.cpu_count() // 2) as pool:
    res = list(pool.map(one, jobs))
data = ROOT / "docs" / "data"
data.mkdir(exist_ok=True)
for kind, head in (("uart", ["tolerance_cycles", "sender_bit_cycles", "result"]),
                   ("spi", ["address", "line", "at", "min", "max", "first_pass", "last_pass"])):
    with open(data / f"margin_{kind}.csv", "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(head)
        for (k, _), rows in zip(jobs, res):
            if k == kind:
                w.writerows(rows)
print("wrote docs/data/margin_uart.csv and docs/data/margin_spi.csv")
