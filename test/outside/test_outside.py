"""The chip against bus models that other people wrote (cocotbext-uart, cocotbext-i2c, cocotbext-spi), in both directions.

Each test writes the waveform of its lines to a VCD file. decode.py then decodes these files with sigrok.
"""
import json
import os
import sys
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, Edge, FallingEdge, Timer
from cocotb.utils import get_sim_time
from cocotbext.i2c import I2cMaster, I2cMemory
from cocotbext.spi import SpiBus, SpiConfig, SpiMaster
from cocotbext.spi.devices.generic import SpiSlaveLoopback
from cocotbext.uart import UartSink, UartSource

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "sw"), str(ROOT / "test")]
from janus import host as H                     # noqa: E402
from test import SpiPort, program, I2C_FAST     # noqa: E402

OUT = Path(os.environ["WAVES"])
SPI = dict(half="200ns", halfm="150ns", valid="120ns", dly="50ns", gap="300ns")


class Wave:
    """Write the four lines to a VCD file with a time step of 1 ns. `expect` is the result that sigrok must give."""

    def __init__(self, dut, name, lines, expect):
        self.dut, self.f = dut, open(OUT / f"{name}.vcd", "w")
        (OUT / f"{name}.json").write_text(json.dumps(expect))
        self.f.write("$timescale 1 ns $end\n$scope module bus $end\n")
        self.lines = lines
        for i, n in enumerate(lines):
            self.f.write(f"$var wire 1 {chr(33 + i)} {n} $end\n")
        self.f.write("$upscope $end\n$enddefinitions $end\n")
        self.old = None
        self.task = cocotb.start_soon(self.run())

    async def run(self):
        while True:
            v = str(self.dut.bus.value)[::-1]
            if v != self.old:
                self.f.write(f"#{int(get_sim_time('ns'))}\n" + "".join(f"{v[i]}{chr(33 + i)}\n" for i in range(len(self.lines))))
                self.old = v
            await Edge(self.dut.bus)

    def close(self):
        self.task.cancel()
        self.f.write(f"#{int(get_sim_time('ns')) + 20000}\n")
        self.f.close()


async def start(dut, name, role, defs, tol=3, **kw):
    cocotb.start_soon(Clock(dut.clk, 16666, unit="ps").start())
    for s in (dut.ext0, dut.ext1, dut.ext2, dut.ext3):
        s.value = 1
    dut.rst_n.value = 0
    port = SpiPort(dut)
    await ClockCycles(dut.clk, 10)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 5)
    chip, p = H.Janus(port), program(name, **defs)
    await chip.control(stop=3)
    await chip.load(p)
    await chip.setup(0, p, role, tol=tol, **kw)
    await chip.fault(0, "none")
    return chip


TEXT = b"Janus 1.0 \x00\xff"


@cocotb.test()
async def uart_sink(dut):
    chip = await start(dut, "uart", H.A, dict(bit="1us"))
    sink = UartSink(dut.l0, baud=1_000_000)
    w = Wave(dut, "uart_a", ["tx"], list(TEXT))
    await chip.control(start=1)
    for c in TEXT:
        await chip.send(0, (0, c))
        await ClockCycles(dut.clk, 400)
    await ClockCycles(dut.clk, 60 * 10 * len(TEXT) - 400 * len(TEXT) + 2000)
    w.close()
    assert bytes(sink.read_nowait()) == TEXT and await chip.log(0) == []


@cocotb.test()
async def uart_source(dut):
    chip = await start(dut, "uart", H.B, dict(bit="1us"))
    src = UartSource(dut.ext0, baud=1_000_000)
    w = Wave(dut, "uart_b", ["tx"], list(TEXT))
    await chip.control(start=1)
    await ClockCycles(dut.clk, 60)
    await src.write(TEXT)
    got = []
    for _ in range(40):
        await ClockCycles(dut.clk, 200)
        got += await chip.receive(0)
    w.close()
    assert got == [(0, c) for c in TEXT] and await chip.log(0) == []


@cocotb.test()
async def i2c_memory(dut):
    """Janus is the controller. It writes two bytes and reads them after a repeated start."""
    chip = await start(dut, "i2c", H.A, I2C_FAST)
    mem = I2cMemory(sda=dut.l1, sda_o=dut.ext1, scl=dut.l0, scl_o=dut.ext0, addr=0x50, size=256)
    w = Wave(dut, "i2c_a", ["scl", "sda"], [["w", 0x50, [0x10, 0xC3, 0x5E]], ["w", 0x50, [0x10]], ["r", 0x50, [0xC3, 0x5E]]])
    await chip.control(start=1)
    await chip.send(0, (0, 0xA0), (0, 0x10), (0, 0xC3), (0, 0x5E), (1, 0))
    await ClockCycles(dut.clk, 7000)
    assert mem.read_mem(0x10, 2) == b"\xC3\x5E"
    await chip.send(0, (0, 0xA0), (0, 0x10), (2, 0xFF), (0, 0xA1), (0, 0), (0, 0xFF), (1, 0))
    await ClockCycles(dut.clk, 10000)
    w.close()
    assert await chip.receive(0) == [(2, 1), (2, 2), (1, 0xC3), (1, 0x5E), (2, 1)]
    assert await chip.log(0) == []


@cocotb.test()
async def i2c_master(dut):
    """Janus is the target. The outside controller writes two bytes, and then reads two bytes."""
    # This controller changes SDA in the middle of the low time of SCL (2.5 us)
    times = dict(I2C_FAST, tVD="2.7us")
    chip = await start(dut, "i2c", H.B, times, match=0x42 << 1, mask=0xFE)
    bus = I2cMaster(sda=dut.l1, sda_o=dut.ext1, scl=dut.l0, scl_o=dut.ext0, speed=200e3)
    w = Wave(dut, "i2c_b", ["scl", "sda"], [["w", 0x42, [0x12, 0x9A]], ["r", 0x42, [0x77, 0x08]]])
    await chip.control(start=1)
    await ClockCycles(dut.clk, 100)
    await bus.write(0x42, b"\x12\x9A")
    await bus.send_stop()
    await ClockCycles(dut.clk, 600)
    first = await chip.receive(0)
    await chip.send(0, (0, 0x77), (0, 0x08))
    data = await bus.read(0x42, 2)
    await bus.send_stop()
    await ClockCycles(dut.clk, 600)
    w.close()
    log = await chip.log(0)
    assert first == [(0, 0x84), (0, 0x12), (0, 0x9A), (2, 1)], (first, log)
    assert bytes(data) == b"\x77\x08", (data, log)
    assert log == []


@cocotb.test()
async def spi_slave(dut):
    """Janus is the controller in modes 0 to 3. The outside device returns the word of the last transfer."""
    for mode in range(4):
        cpol, cpha = mode >> 1, mode & 1
        chip = await start(dut, f"spi_cpha{cpha}", H.A, dict(SPI, lead="fall" if cpol else "rise"))
        bus = SpiBus(dut, sclk_name="l1", mosi_name="l2", miso_name="ext3", cs_name="l0")
        dev = SpiSlaveLoopback(bus, SpiConfig(word_width=8, sclk_freq=2.5e6, cpol=bool(cpol), cpha=bool(cpha), msb_first=True))
        w = Wave(dut, f"spi_a{mode}", ["cs", "clk", "mosi", "miso"], dict(mode=mode, mosi=[0x9F, 0x35, 0xC1], miso=[0x00, 0x9F, 0x35]))
        await chip.control(start=1)
        await ClockCycles(dut.clk, 30)
        await chip.send(0, (0, 0x9F), (1, 0), (0, 0x35), (1, 0), (0, 0xC1), (1, 0))
        await ClockCycles(dut.clk, 1500)
        w.close()
        assert await dev.get_contents() == 0xC1
        rx = await chip.receive(0)
        assert rx == [(1, 0x00), (2, 1), (1, 0x9F), (2, 1), (1, 0x35), (2, 1)], (mode, rx)
        assert await chip.log(0) == [], mode
        await chip.control(stop=3)
        dev._run_coroutine_obj.cancel()             # the device of the next mode uses the same pins


@cocotb.test()
async def spi_master(dut):
    """Janus is the target in modes 0 to 3. This model drives MOSI low after the last clock edge, while CS is still low. That is
    a change out of its window, and Janus records it. Thus each byte here ends with a 0 bit."""
    for mode in range(4):
        cpol, cpha = mode >> 1, mode & 1
        defs = dict(half="100ns", halfm="100ns", valid="200ns", dly="50ns", gap="300ns", lead="fall" if cpol else "rise")
        chip = await start(dut, f"spi_cpha{cpha}", H.B, defs)
        bus = SpiBus(dut, sclk_name="ext1", mosi_name="ext2", miso_name="l3", cs_name="ext0")
        dev = SpiMaster(bus, SpiConfig(word_width=8, sclk_freq=1e6, cpol=bool(cpol), cpha=bool(cpha), msb_first=True,
                                       data_output_idle=0, frame_spacing_ns=3000))
        await ClockCycles(dut.clk, 20)
        w = Wave(dut, f"spi_b{mode}", ["cs", "clk", "mosi", "miso"], dict(mode=mode, mosi=[0x3C, 0x82], miso=[0xA5, 0x0F]))
        await chip.send(0, (0, 0xA5), (0, 0x0F), (0, 0xFF))
        await chip.control(start=1)
        await ClockCycles(dut.clk, 60)
        await dev.write([0x3C, 0x82])
        await ClockCycles(dut.clk, 300)
        w.close()
        rx, log = await chip.receive(0), await chip.log(0)
        assert list(dev.read_nowait()) == [0xA5, 0x0F], (mode, rx, log)
        assert rx == [(0, 0x3C), (2, 1), (0, 0x82), (2, 1)], (mode, rx, log)
        assert log == [], (mode, log)
        await chip.control(stop=3)
        dev._run_coroutine_obj.cancel()


# ---------------------------------------------------------------- programs that were written after the RTL freeze

SCRATCH = [0x50, 0x05, 0x4B, 0x46, 0x7F]


async def both(dut, program_name, wave, lines, expect, a, b, wait, **defs):
    """Engine 0 is A and engine 1 is B. Both use the same pins of the chip, without loopback. sigrok decodes the pins."""
    chip = await start(dut, program_name, H.A, defs)
    await chip.setup(1, program(program_name, **defs), H.B, tol=3)
    await chip.fault(1, "none")
    w = Wave(dut, wave, lines, expect)
    for e, words in ((0, a), (1, b)):
        if words:
            await chip.send(e, *words)
    await chip.control(start=3)
    await ClockCycles(dut.clk, wait)
    w.close()
    rx, log = [await chip.receive(e) for e in (0, 1)], [await chip.log(e) for e in (0, 1)]
    assert log == [[], []], log
    return rx


@cocotb.test()
async def ws2812(dut):
    data = [0x00, 0xFF, 0xA5, 0x3C, 0x80, 0x01]
    rx = await both(dut, "ws2812", "ws2812", ["din"], data, [(0, d) for d in data], [], 12000)
    assert rx[1] == [(0, d) for d in data] + [(2, 1)]


@cocotb.test()
async def ps2(dut):
    """One file for each word: the sigrok decoder gives a word only at the next fall of CLK, and then ignores this fall.
    Thus each file ends after the first fall of the next word."""
    data = [0x1C, 0xF0, 0x1D, 0x00]
    chip = await start(dut, "ps2", H.A, {})
    await chip.setup(1, program("ps2"), H.B, tol=3)
    await chip.fault(1, "none")
    await chip.control(start=3)
    old = None
    for i, d in enumerate(data):
        new = Wave(dut, f"ps2_{i}", ["clk", "data"], [d]) if i + 1 < len(data) else None
        await chip.send(0, (0, d))
        await ClockCycles(dut.clk, 2500)
        if old:
            old.close()
        old = new
        await ClockCycles(dut.clk, 57500)
    assert await chip.receive(1) == [(0, d) for d in data]
    assert await chip.log(0) == [] and await chip.log(1) == []


@cocotb.test()
async def onewire(dut):
    a = [(0, 0xCC), (0, 0xBE)] + [(0, 0)] * 5 + [(1, 0)]
    rx = await both(dut, "onewire", "onewire", ["owr"], ["Reset", "Presence: true", 0xCC, 0xBE] + SCRATCH, a, [(0, d) for d in SCRATCH], 380000)
    assert rx[0] == [(1, d) for d in SCRATCH] + [(2, 1)]


@cocotb.test()
async def swd(dut):
    """Read IDCODE, and then write CTRL/STAT."""
    a = [(0, 0xA5), (0, 0xA9), (0, 0), (0, 0), (0, 0), (0, 0x70), (0, 1)]
    b = [(0, 1), (0, 0x77), (0, 0x24), (0, 0xC1), (0, 0x0B), (0, 0), (0, 1)]
    rx = await both(dut, "swd", "swd", ["swclk", "swdio"],
                    ["IDCODE", "OK", "0x0bc12477", "W CTRL/STAT", "OK", "0x70000000"], a, b, 6500)
    assert [d for _, d in rx[0][:4]] == [0x77, 0x24, 0xC1, 0x0B]
