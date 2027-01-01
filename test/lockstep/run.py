#!/usr/bin/env python3
"""Build once, then run shards of the lockstep test in parallel: run.py [shards] [programs per shard] [first seed]"""
import copy
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from xml.etree import ElementTree

from cocotb_tools.runner import get_runner

HERE = Path(__file__).resolve().parent
SRC = HERE.parents[1] / "src"
shards, count, first = [int(x) for x in sys.argv[1:] + ["6", "60", "0"][len(sys.argv) - 1:]]
build = HERE / "sim_build"
runner = get_runner("icarus")
runner.build(sources=[SRC / f for f in ("janus_core.sv", "janus_engine.sv", "janus_fifo.v", "janus_store.sv")], hdl_toplevel="janus_core",
             build_dir=build, build_args=["-g2012", "-DJANUS_SIM"], parameters={"NENG": 2}, timescale=("1ns", "1ps"), always=True)


def shard(i):
    d = build / f"shard{i}"
    d.mkdir(exist_ok=True)
    r, log = copy.deepcopy(runner), d / "log.txt"
    tests = None if i == 0 else ["random_contracts", "random_instructions", "random_loopback", "random_data_lines"]     # the protocols do not use the seed
    xml = r.test(hdl_toplevel="janus_core", test_module="test_lockstep", test_dir=HERE, build_dir=build,
                 results_xml=str(d / "results.xml"), testcase=tests, log_file=log,
                 extra_env={"SEED": str(first + i * count), "COUNT": str(count)})
    cases = ElementTree.parse(xml).findall(".//testcase")
    bad = [c.get("name") for c in cases if c.find("failure") is not None or c.find("error") is not None]
    return i, len(cases), bad, log


with ThreadPoolExecutor(shards) as pool:
    res = list(pool.map(shard, range(shards)))
for i, n, bad, log in res:
    print(f"shard {i}: seeds {first + i * count} to {first + (i + 1) * count - 1}: {n} tests, failed: {bad or 'none'}")
    if bad:
        print("  ", [x.strip()[-400:] for x in log.read_text().splitlines() if "AssertionError" in x or "Error:" in x][:3])
sys.exit(any(b for _, _, b, _ in res))
