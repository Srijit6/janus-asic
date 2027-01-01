"""Margin sweeps of sw/janus/sweep.py on the RTL (simulated). One job is one part of a sweep."""
import json
import os
import sys
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "sw"), str(ROOT / "test")]
from janus import host as H, sweep          # noqa: E402
from test import SpiPort, program           # noqa: E402

JOB, OUT = os.environ["JOB"].split(","), Path(os.environ["OUT"])
SPI = dict(half="500ns", halfm="400ns", valid="200ns", dly="100ns", gap="1us")


@cocotb.test()
async def measure(dut):
    cocotb.start_soon(Clock(dut.clk, 16666, unit="ps").start())
    dut.rst_n.value, dut.uio_in.value = 0, 0xFF
    port = SpiPort(dut)
    await ClockCycles(dut.clk, 10)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 5)
    chip = H.Janus(port)

    async def wait(n):
        await ClockCycles(dut.clk, n)
    if JOB[0] == "uart":
        text = [(0, 0x00), (0, 0x55), (0, 0xFF)]
        t = sweep.SelfTest(chip, wait, program("uart", bit="100 cycles"), text, [], [[], text], 3500)
        out = await sweep.bit_rate(t, "bit", range(90, 111), [int(JOB[1])])
    else:
        p = program("spi_cpha0", **SPI)
        t = sweep.SelfTest(chip, wait, p, [(0, 0x9F), (0, 0x31), (1, 0)], [(0, 0x5C), (0, 0xE7), (0, 0xFF)],
                           [[(1, 0x5C), (1, 0xE7), (2, 1)], [(0, 0x9F), (0, 0x31), (2, 1)]], 1300)
        names = {v: k for k, v in p.lines.items()}
        pc, line, at, lo, hi = sweep.events(p)[int(JOB[1])]
        count = int(names[line] == "CS")             # the host selects CS rise at the second choice
        await t.setup()
        assert (await t.run())[0] == sweep.PASS
        out = [[pc, names[line], at, lo, hi, *await sweep.edge_margin(t, pc, at, at + 30, count)]]
    (OUT / f"{'_'.join(JOB)}.json").write_text(json.dumps(out))
