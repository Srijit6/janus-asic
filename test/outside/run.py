#!/usr/bin/env python3
"""Run the chip against outside bus models, and then decode the waveforms with sigrok. Needs Icarus Verilog, the packages of
test/outside/requirements.txt, and sigrok-cli."""
import copy
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from xml.etree import ElementTree

from cocotb_tools.runner import get_runner

import decode

HERE = Path(__file__).resolve().parent
SRC = HERE.parents[1] / "src"
TESTS = ["uart_sink", "uart_source", "i2c_memory", "i2c_master", "spi_slave", "spi_master", "ws2812", "ps2", "onewire", "swd"]
build, waves = HERE / "sim_build", HERE / "sim_build" / "waves"
waves.mkdir(parents=True, exist_ok=True)
for f in waves.iterdir():
    f.unlink()
runner = get_runner("icarus")
files = ["project.sv", "janus_core.sv", "janus_engine.sv", "janus_spi.v", "janus_fifo.v", "janus_store.sv"]
runner.build(sources=[SRC / f for f in files] + [HERE / "tb_outside.v"], hdl_toplevel="tb_outside", build_dir=build,
             build_args=["-g2012", "-DJANUS_SIM"], timescale=("1ns", "1ps"), always=True)


def one(name):
    d = build / name
    d.mkdir(exist_ok=True)
    xml = copy.deepcopy(runner).test(hdl_toplevel="tb_outside", test_module="test_outside", test_dir=HERE, build_dir=build,
                                     results_xml=str(d / "results.xml"), testcase=[name], log_file=d / "log.txt",
                                     extra_env={"WAVES": str(waves)})
    cases = ElementTree.parse(xml).findall(".//testcase")
    ok = len(cases) == 1 and cases[0].find("failure") is None and cases[0].find("error") is None
    print(f"{name:12} {'pass' if ok else 'FAIL: ' + str(d / 'log.txt')}", flush=True)
    return ok


with ThreadPoolExecutor(os.cpu_count() // 2) as pool:
    ok = list(pool.map(one, [t for t in TESTS if not sys.argv[1:] or t in sys.argv[1:]]))
sys.exit(not (all(ok) and decode.check(waves)))
