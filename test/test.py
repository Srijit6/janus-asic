# SPDX-FileCopyrightText: © 2027 Srijit6
# SPDX-License-Identifier: Apache-2.0
"""Chip tests through the host SPI port. They run on the RTL and on the gate-level netlist.

The other side of the bus is a device that does not use Janus code: a UART terminal, an SPI target, and an
I2C memory. The engine has the role A.
"""
import sys
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, Timer

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "sw"))
from janus import host as H                 # noqa: E402
from janus.asm import assemble              # noqa: E402

GAP0 = 171                                  # first time of the read sweep
NS = 16.6                                   # clock period; 60 MHz is 16.67 ns


class SpiPort:
    """Host SPI mode 0. SCK is clk / 8."""

    def __init__(self, dut):
        self.dut, self.pins = dut, 0b001
        dut.ui_in.value = self.pins

    def set(self, bit, v):
        self.pins = self.pins & ~(1 << bit) | v << bit
        self.dut.ui_in.value = self.pins

    async def xfer(self, data):
        out, d = [], self.dut
        self.set(0, 0)
        await ClockCycles(d.clk, 4, rising=False)
        for byte in data:
            r = 0
            for i in range(7, -1, -1):
                self.set(2, byte >> i & 1)
                await ClockCycles(d.clk, 4, rising=False)
                r = r << 1 | bit(d.uo_out, 0)
                self.set(1, 1)
                await ClockCycles(d.clk, 4, rising=False)
                self.set(1, 0)
            out.append(r)
        await ClockCycles(d.clk, 4, rising=False)
        self.set(0, 1)
        await ClockCycles(d.clk, 4, rising=False)
        return bytes(out)


def bit(sig, i):
    v = sig.value[i]
    return int(v) if str(v) in "01" else 0


class Pads:
    """Protocol pins with pull-up resistors. `pull` and `drive` are the outputs of the external device."""

    def __init__(self, dut):
        self.dut, self.drive, self.level, self.fights = dut, {}, [1] * 8, 0
        self.last = 0, 0
        dut.uio_in.value = 0xFF
        cocotb.start_soon(self.run())

    async def run(self):
        d = self.dut
        while True:
            await FallingEdge(d.clk)
            if not (d.uio_oe.value.is_resolvable and d.uio_out.value.is_resolvable):
                continue
            oe, out = int(d.uio_oe.value), int(d.uio_out.value)
            lv = []
            # A release must not change the output data from low to high: the pad could drive high for a moment.
            self.fights += bool(self.last[0] & ~oe & ~self.last[1] & out)
            self.last = oe, out
            for i in range(8):
                drv = [out >> i & 1] if oe >> i & 1 else []
                if self.drive.get(i) is not None:
                    drv.append(self.drive[i])
                self.fights += len(set(drv)) > 1
                lv.append(min(drv, default=1))
            self.level = lv
            d.uio_in.value = sum(v << i for i, v in enumerate(lv))


async def start(dut):
    cocotb.start_soon(Clock(dut.clk, NS, unit="ns").start())
    dut.ena.value, dut.rst_n.value = 1, 0
    port, pads = SpiPort(dut), Pads(dut)
    await ClockCycles(dut.clk, 10)
    assert int(dut.uio_oe.value) == 0, "all bidirectional pins must be inputs during reset"
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 5)
    chip = H.Janus(port)
    assert await chip.read(H.IDENT) == [H.ID]
    return chip, pads


def program(name, **defs):
    return assemble((ROOT / "programs" / f"{name}.jan").read_text(), **defs)


async def prepare(chip, p, role=H.A, **kw):
    await chip.control(stop=3)
    await chip.load(p)
    await chip.setup(0, p, role, **kw)
    await chip.fault(0, "none")


@cocotb.test()
async def test_uart_send(dut):
    chip, pads = await start(dut)
    p = program("uart", bit="100 cycles")
    await prepare(chip, p)
    await chip.send(0, (0, 0x4A), (0, 0x00), (0, 0xFF), (0, 0xA5))
    await chip.control(start=1)
    got = []
    for _ in range(4):
        while pads.level[0]:
            await FallingEdge(dut.clk)
        b = []
        for _ in range(10):
            await ClockCycles(dut.clk, 50)
            b.append(pads.level[0])
            await ClockCycles(dut.clk, 50 if len(b) < 10 else 20)
        assert b[0] == 0 and b[9] == 1
        got.append(sum(v << i for i, v in enumerate(b[1:9])))
    assert got == [0x4A, 0x00, 0xFF, 0xA5]
    assert await chip.log(0) == []


@cocotb.test()
async def test_uart_receive_and_violation(dut):
    """Role B receives. A sender with a bit that is too long gives a violation with the correct time error."""
    chip, pads = await start(dut)
    p = program("uart", bit="100 cycles")
    await prepare(chip, p, H.B, tol=2)
    pads.drive[0] = 1
    await chip.control(start=1)
    await ClockCycles(dut.clk, 40)

    async def sendbyte(v, stretch=0):
        for i, b in enumerate([0] + [v >> n & 1 for n in range(8)] + [1]):
            pads.drive[0] = b
            await ClockCycles(dut.clk, 100 + (stretch if i == 3 else 0))
    for v in (0x31, 0xC7):
        await sendbyte(v)
    await ClockCycles(dut.clk, 150)
    assert await chip.receive(0) == [(0, 0x31), (0, 0xC7)]
    assert await chip.log(0) == []
    # Bit 2 ends 40 cycles late. The limit is 25 + 2. The edge is then in the next cell, at cycle 40 of it,
    # and the window of that cell opens at cycle 75 (docs/ISA.md section 5).
    await sendbyte(0x04, stretch=40)
    await ClockCycles(dut.clk, 200)
    log = await chip.log(0)
    assert log and log[0][1:3] == (0, "EARLY") and abs(log[0][3] - (40 - 75)) <= 1, log
    assert (await chip.status(0))["violations"] >= 1 and bit(dut.uo_out, 2) == 1


@cocotb.test()
async def test_spi_mode0(dut):
    """An SPI target that returns the inverse of the last byte."""
    chip, pads = await start(dut)
    p = program("spi_cpha0", half="200ns", halfm="150ns", valid="120ns", dly="50ns", gap="300ns")
    await prepare(chip, p)
    seen = []

    async def target():
        while True:
            while pads.level[0]:
                pads.drive[3] = None
                await FallingEdge(dut.clk)
            reply, sh, n, clk = 0x5C, 0, 0, pads.level[1]
            pads.drive[3] = reply >> 7
            while not pads.level[0]:
                await FallingEdge(dut.clk)
                c = pads.level[1]
                if c and not clk:
                    sh, n = (sh << 1 | pads.level[2]) & 0xFF, n + 1
                    if n % 8 == 0:
                        seen.append(sh)
                if clk and not c:
                    if n % 8 == 0:
                        reply = ~sh & 0xFF
                    pads.drive[3] = reply >> (7 - n % 8) & 1
                clk = c
    t = cocotb.start_soon(target())
    await chip.control(start=1)
    await chip.send(0, (0, 0x9F), (0, 0x00), (0, 0x37), (1, 0))
    await ClockCycles(dut.clk, 900)
    t.cancel()
    assert seen == [0x9F, 0x00, 0x37]
    assert await chip.receive(0) == [(1, 0x5C), (1, 0x60), (1, 0xFF), (2, 1)]
    assert await chip.log(0) == [] and pads.fights == 0


class I2cMemory:
    """I2C memory with 256 bytes at address 0x50. It reacts to edges only. It can stretch the clock."""

    def __init__(self, dut, pads, stretch=0):
        self.dut, self.pads, self.stretch, self.mem, self.ptr = dut, pads, stretch, {}, 0
        cocotb.start_soon(self.run())

    async def run(self):
        d, pads = self.dut, self.pads
        scl = sda = 1
        active, n, sh, mode, first, hold = False, 0, 0, "addr", True, 0
        while True:
            await FallingEdge(d.clk)
            if hold:
                hold -= 1
                if not hold:
                    pads.drive[0] = None
            c, a = pads.level[0], pads.level[1]
            if scl and c and sda != a:
                active, n, sh, mode, first = not a, 0, 0, "addr", True      # start or stop
                pads.drive[1] = None
            elif active and c and not scl:                                  # SCL rise
                if n < 8:
                    sh = (sh << 1 | a) & 0xFF
                elif mode == "read" and a:
                    mode = "ignore"                                         # NACK from the controller
                n += 1
            elif active and scl and not c and n:                            # SCL fall
                if self.stretch:
                    pads.drive[0], hold = 0, self.stretch
                if n == 8:
                    if mode == "addr":
                        mode = ("read" if sh & 1 else "write") if sh >> 1 == 0x50 else "ignore"
                        ack = mode != "ignore"
                        self.now = "addr"
                    else:
                        ack = mode == "write"
                        if ack and first:
                            self.ptr, first = sh, False
                        elif ack:
                            self.mem[self.ptr] = sh
                            self.ptr = (self.ptr + 1) % 256
                    pads.drive[1] = 0 if ack else None
                elif n == 9:
                    n, pads.drive[1] = 0, None
                if mode == "read" and n < 8:
                    if n == 0:
                        self.out = self.mem.get(self.ptr, 0xFF)
                        self.ptr = (self.ptr + 1) % 256
                    pads.drive[1] = None if self.out >> (7 - n) & 1 else 0
            scl, sda = c, a


I2C_FAST = dict(tLOW="1.3us", tHIGH="0.6us", tVD="0.9us", tSUSTA="0.6us", low="1.6us", high="0.9us", dly="300ns")


async def i2c(dut, stretch):
    chip, pads = await start(dut)
    mem = I2cMemory(dut, pads, stretch)
    p = program("i2c", **I2C_FAST)
    await prepare(chip, p, tol=3)
    await chip.control(start=1)
    await chip.send(0, (0, 0xA0), (0, 0x10), (0, 0xC3), (0, 0x5E), (2, 0xFF))
    await ClockCycles(dut.clk, 6500 + 40 * stretch)
    await chip.send(0, (0, 0xA0), (0, 0x10), (2, 0xFF), (0, 0xA1), (0, 0x00), (0, 0xFF), (1, 0x00))
    await ClockCycles(dut.clk, 8600 + 60 * stretch)
    assert mem.mem == {0x10: 0xC3, 0x11: 0x5E}
    assert await chip.receive(0) == [(2, 2), (2, 2), (1, 0xC3), (1, 0x5E), (2, 1)]
    assert await chip.log(0) == [], "violation"
    assert pads.level[:2] == [1, 1] and pads.fights == 0


@cocotb.test()
async def test_i2c_memory(dut):
    await i2c(dut, 0)


@cocotb.test()
async def test_i2c_memory_with_clock_stretch(dut):
    await i2c(dut, 150)


@cocotb.test()
async def test_registers_trigger_interrupt(dut):
    chip, pads = await start(dut)
    p = program("uart", bit="40 cycles")
    await prepare(chip, p)
    await chip.send(0, (0, 0x55))
    assert (await chip.status(0))["tx"] == 1
    await chip.control(trigger=1)
    await ClockCycles(dut.clk, 20)
    assert (await chip.status(0))["state"] == "HALT"
    chip.port.set(3, 1)                             # trigger input 0
    await ClockCycles(dut.clk, 30)
    assert bit(dut.uo_out, 4) == 1
    await ClockCycles(dut.clk, 500)
    assert (await chip.status(0))["tx"] == 0
    await chip.write(H.IRQ, 0b010000)               # interrupt when engine 0 has transmit space
    assert bit(dut.uo_out, 1) == 1
    await chip.control(stop=1)
    await ClockCycles(dut.clk, 3)
    assert int(dut.uio_oe.value) == 0 and bit(dut.uo_out, 4) == 0
    await chip.control(trigger=1)                   # the trigger input is still high: only its next rise starts the engine
    await ClockCycles(dut.clk, 30)
    assert bit(dut.uo_out, 4) == 0
    chip.port.set(3, 0)
    await ClockCycles(dut.clk, 30)
    assert bit(dut.uo_out, 4) == 0
    chip.port.set(3, 1)
    await ClockCycles(dut.clk, 30)
    assert bit(dut.uo_out, 4) == 1
    await Timer(1, "us")


@cocotb.test()
async def test_poll_does_not_lose_a_word(dut):
    """A word arrives in the receive FIFO at each phase of a host read. If the host reads "empty", the word must
    stay in the FIFO for the next read."""
    chip, pads = await start(dut)
    p = assemble("""
    time gap = 200 cycles
    line C idle A high opendrain
    A: C fall at T0 min T0 max inf of t0 set t0
    quiet at gap of t0
    mark 90
    halt""")
    await prepare(chip, p)
    early = late = 0
    for gap in range(GAP0, GAP0 + 48, 3):           # the critical time is 4 cycles long
        await chip.set_time(0, p.names["gap"], gap)
        await chip.control(start=1)
        first = (await chip.read(0x94))[0]
        second = (await chip.read(0x94))[0]
        assert [first >> 31, second >> 31] in ([1, 0], [0, 1]), (gap, hex(first), hex(second))
        early, late = early + (first >> 31), late + (second >> 31)
    assert early > 2 and late > 2, "the sweep must include the time of the read"


# ---------------------------------------------------------------- loopback self-test: engine 0 is A, engine 1 is B

async def self_test(dut, name, defs, a, b, wait, match=0, mask=0, fault=None, tol=0):
    """Run one program as A and as B in the chip. Nothing is connected to the pins, and the pins must stay released."""
    chip, pads = await start(dut)
    p = program(name, **defs)
    await chip.control(stop=3, loopback=True)
    await chip.load(p)
    await chip.setup(0, p, H.A, tol=tol)
    await chip.setup(1, p, H.B, tol=tol, match=match, mask=mask)
    await chip.fault(0, *(fault or ("none",)))
    await chip.fault(1, "none")
    for e, words in ((0, a), (1, b)):
        if words:
            await chip.send(e, *words)
    driven = []

    async def watch():
        while True:
            await FallingEdge(dut.clk)
            driven.append(int(dut.uio_oe.value))
    t = cocotb.start_soon(watch())
    await chip.control(start=3)                     # both engines start in the same cycle
    await ClockCycles(dut.clk, wait)
    t.cancel()
    assert not any(driven), "a pin was driven in loopback"
    return p, chip, [await chip.receive(e) for e in (0, 1)], [await chip.log(e) for e in (0, 1)]


@cocotb.test()
async def test_loopback_uart(dut):
    _, _, rx, log = await self_test(dut, "uart", dict(bit="40 cycles"), [(0, 0x4A), (0, 0), (0, 0xFF)], [], 1400)
    assert rx == [[], [(0, 0x4A), (0, 0), (0, 0xFF)]] and log == [[], []]


@cocotb.test()
async def test_loopback_spi(dut):
    defs = dict(half="200ns", halfm="150ns", valid="120ns", dly="50ns", gap="300ns")
    for cpha in (0, 1):
        for lead in ("rise", "fall"):
            _, _, rx, log = await self_test(dut, f"spi_cpha{cpha}", dict(defs, lead=lead), [(0, 0x9F), (0, 0x31), (1, 0)],
                                            [(0, 0x5C), (0, 0xE7), (0, 0xFF)], 700)
            assert rx == [[(1, 0x5C), (1, 0xE7), (2, 1)], [(0, 0x9F), (0, 0x31), (2, 1)]], (cpha, lead, rx)
            assert log == [[], []], (cpha, lead, log)


@cocotb.test()
async def test_loopback_i2c(dut):
    """Write, repeated start, read, NACK, and stop. B stretches the clock while it waits for its host."""
    a = [(0, 0xA0), (0, 0x10), (2, 0xFF), (0, 0xA1), (0, 0x00), (0, 0xFF), (1, 0x00)]
    _, _, rx, log = await self_test(dut, "i2c", I2C_FAST, a, [(0, 0xC3), (0, 0x5E)], 11000, match=0xA0, mask=0xFE)
    assert rx == [[(2, 2), (1, 0xC3), (1, 0x5E), (2, 1)], [(0, 0xA0), (0, 0x10), (2, 2), (0, 0xA1), (2, 1)]], rx
    assert log == [[], []], log


@cocotb.test()
async def test_loopback_finds_a_fault(dut):
    """The self-test must also fail when it must: A sends data bit 3 early by 15 cycles, and B gives the exact error."""
    p, _, rx, log = await self_test(dut, "uart", dict(bit="40 cycles"), [(0, 0x55)], [], 600, fault=("shift", 2, 3, -15))
    assert rx[1] == [(0, 0x55)] and log == [[], [(2, 0, "EARLY", 25 - 30)]], log


@cocotb.test()
async def test_two_contracts_at_the_same_time(dut):
    """Loopback is off. Engine 0 sends on pin 0 and engine 1 sends on pin 5, and each one keeps its time."""
    chip, pads = await start(dut)
    p = program("uart", bit="40 cycles")
    await prepare(chip, p)
    await chip.setup(1, p, H.A, pins=(5, 6, 7, 4))
    await chip.fault(1, "none")
    await chip.send(0, (0, 0x4A), (0, 0x81))
    await chip.send(1, (0, 0xB5))
    wave = []

    async def watch():
        while True:
            await FallingEdge(dut.clk)
            wave.append((pads.level[0], pads.level[5]))
    t = cocotb.start_soon(watch())
    await chip.control(start=1)
    await chip.control(start=2)
    await ClockCycles(dut.clk, 900)
    t.cancel()

    def decode(w):
        out, i = [], 1
        while i < len(w):
            if w[i - 1] and not w[i]:
                b = [w[i + 20 + 40 * n] for n in range(10)]
                assert b[9] == 1
                out.append(sum(v << n for n, v in enumerate(b[1:9])))
                i += 380
            i += 1
        return out
    assert [decode([x[n] for x in wave]) for n in (0, 1)] == [[0x4A, 0x81], [0xB5]]
    assert await chip.log(0) == [] and await chip.log(1) == [] and pads.fights == 0


# ---------------------------------------------------------------- programs that were written after the RTL freeze

def faster(name, n):
    """All times of the program divided by n. The same binary runs, and the test is short enough for the gate-level netlist."""
    return {k: f"{c // n} cycles" for k, c in program(name).cycles.items() if k != "T0"}


@cocotb.test()
async def test_new_ws2812(dut):
    data = [(0, d) for d in (0x00, 0xFF, 0xA5)]
    _, _, rx, log = await self_test(dut, "ws2812", dict(rst="6us"), data, [], 2900, tol=2)
    assert rx == [[(2, 1)], data + [(2, 1)]] and log == [[], []], (rx, log)


@cocotb.test()
async def test_new_manchester(dut):
    data = [(0, d) for d in (0x00, 0xFF, 0x96, 0x35)]
    _, _, rx, log = await self_test(dut, "manchester", {}, data, [], 3200, tol=2)
    assert rx == [[], data] and log == [[], []], (rx, log)


@cocotb.test()
async def test_new_ps2(dut):
    data = [(0, d) for d in (0x1C, 0xF0, 0x1C)]
    _, _, rx, log = await self_test(dut, "ps2", faster("ps2", 30), data, [], 6500, tol=2)
    assert rx == [[], data] and log == [[], []], (rx, log)


@cocotb.test()
async def test_new_onewire(dut):
    """Reset, presence, skip ROM, read the scratchpad, and two bytes from the device."""
    a = [(0, 0xCC), (0, 0xBE), (0, 0), (0, 0), (1, 0)]
    _, _, rx, log = await self_test(dut, "onewire", faster("onewire", 8), a, [(0, 0x50), (0, 0x05)], 36000, tol=2)
    assert rx == [[(1, 0x50), (1, 0x05), (2, 1)], [(0, 0xCC), (0, 0xBE), (2, 1)]] and log == [[], []], (rx, log)


@cocotb.test()
async def test_new_swd(dut):
    """Read IDCODE, and then write CTRL/STAT. Bit 7 of the last word of each transfer is the parity."""
    a = [(0, 0xA5), (0, 0xA9), (0, 0x12), (0, 0x34), (0, 0x56), (0, 0xF0), (0, 1)]
    b = [(0, 1), (0, 0x77), (0, 0x24), (0, 0xC1), (0, 0x0B), (0, 0), (0, 1)]
    _, _, rx, log = await self_test(dut, "swd", dict(half="200ns", halfm="150ns"), a, b, 2700, tol=2)
    assert [d for _, d in rx[0][:4]] == [0x77, 0x24, 0xC1, 0x0B] and rx[0][4][1] >> 7 == 0, rx
    assert rx[1][:6] == [(0, 0xA5), (0, 0xA9), (0, 0x12), (0, 0x34), (0, 0x56), (0, 0xF0)] and rx[1][6][1] >> 7 == 1, rx
    assert log == [[], []], log
