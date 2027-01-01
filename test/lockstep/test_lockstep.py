"""Cycle-by-cycle comparison of janus_core with the Python model.

The device under test has one role. Model engines have the other roles on the same bus. A model twin of the
device gives the expected registers and pins. They are compared in each clock cycle.
"""
import os
import random
import sys
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, RisingEdge, Timer

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "sw"), str(ROOT / "sw" / "tests")]
from janus.asm import assemble                                    # noqa: E402
from janus.isa import *                                           # noqa: E402,F403
from janus.model import Engine, Bus, Fault, A, B, REF             # noqa: E402
from test_duality import generate                                 # noqa: E402
from directed import CASES                                        # noqa: E402

SEED = int(os.environ.get("SEED", 0))
COUNT = int(os.environ.get("COUNT", 60))
STATES = {"HALT": 0, "SETTLE": 1, "RUN": 2, "WAIT": 3}
CAUSES = {"EARLY": 1, "LATE": 2, "MISSING": 3, "STRAY": 4, "VALUE": 5, "CONTEND": 6}
KINDS = {"shift": 1, "flip": 2, "missing": 3, "glitch": 4}
ENG = 0x80


class Host:
    """Direct access to the register port of janus_core."""

    def __init__(self, dut):
        self.d = dut

    async def reset(self):
        d = self.d
        d.rst_n.value = 0
        for s in (d.we, d.re, d.addr, d.wdata, d.trig_in):
            s.value = 0
        d.pin_in.value = 0xFF
        await FallingEdge(d.clk)
        await FallingEdge(d.clk)
        d.rst_n.value = 1
        await FallingEdge(d.clk)

    async def write(self, addr, data):
        if addr < 0x80:
            # The latches of the program memory need signals from registers: they change after a rising edge only.
            await RisingEdge(self.d.clk)
            await Timer(1, "ns")
            self.d.we.value, self.d.addr.value, self.d.wdata.value = 1, addr, data
            await RisingEdge(self.d.clk)
            await Timer(1, "ns")
            self.d.we.value = 0
            await FallingEdge(self.d.clk)
            return
        self.d.we.value, self.d.addr.value, self.d.wdata.value = 1, addr, data
        await FallingEdge(self.d.clk)
        self.d.we.value = 0

    async def read(self, addr):
        self.d.re.value, self.d.addr.value = 1, addr
        await FallingEdge(self.d.clk)                # the value is read before the strobe takes effect
        return None

    async def load(self, words, times):
        for i, w in enumerate(words):
            await self.write(i, w)
        for i in range(1, 15):
            await self.write(ENG + i, times[i])


def config(e):
    return ({A: 0, B: 1, REF: 2}[e.role] | int(e.self_check) << 2 | {"continue": 0, "stop": 1, "jump": 2}[e.on_violation] << 3
            | sum(p << 5 + 3 * i for i, p in enumerate(e.pins)) | e.tol << 17)


def internal(dut, e=0):
    u = dut.g_eng[e].g_on.u_engine
    return dict(state=u.state, pc=u.pc, t=u.t, cap=u.cap, par=u.par, k=u.k, ctr=u.ctr, ptr=u.ptr, mute=u.mute,
                sb=u.sb, free=u.free, nviol=u.nviol, tx=u.tx_count, rx=u.rx_count, under=u.underflow,
                over=u.overflow, pend=u.pend, void=u.void_w)


def expected(e):
    v = lambda bits_: sum(int(b) << i for i, b in enumerate(bits_))
    return dict(state=STATES[e.state], pc=e.pc, t=sum(x << 20 * i for i, x in enumerate(e.t)),
                cap=e.cap[0] | e.cap[1] << 8, par=v(e.par), k=e.k, ctr=e.ctr[0] | e.ctr[1] << 8, ptr=e.ptr,
                mute=int(e.mute), sb=v(s.busy for s in e.slot), free=v(e.free), nviol=min(e.nviol, 255),
                tx=len(e.tx), rx=len(e.rx), under=int(e.underflow), over=int(e.overflow), pend=v(e.pend), void=int(e.void))


async def compare(dut, host, twin, others, cycles, ext=None, host_ops=None, note=""):
    """Load and start the device with the settings of `twin`, then compare for `cycles` cycles."""
    await host.write(0xC0, 0b1100)                  # stop: clears FIFOs and log
    await host.write(ENG, config(twin))
    await host.write(ENG + 15, twin.pc | twin.recover << 7)
    await host.write(ENG + 16, twin.match | twin.mask << 8)
    f = twin.fault
    await host.write(ENG + 17, (KINDS[f.kind] | f.pc << 3 | f.count << 10) if f else 0)
    await host.write(ENG + 18, f.arg & 0xFFFF if f else 0)
    for t, d in twin.tx:
        await host.write(ENG + 19, t << 8 | d)
    bus = Bus([twin] + others, ext)
    sig = internal(dut)
    await host.write(0xC0, 1)                       # start: the device is now in its first cycle
    for c in range(cycles):
        exp = expected(twin)
        got = {n: int(s.value) for n, s in sig.items()}
        assert got == exp, (note, "cycle", c, {n: (got[n], exp[n]) for n in exp if got[n] != exp[n]})
        low = high = 0
        for p, oe, v in twin.outputs():
            if oe and v:
                high |= 1 << p
            elif oe:
                low |= 1 << p
        oe, out = int(dut.pin_oe.value), int(dut.pin_out.value)
        assert oe == low | high and oe & ~out & 0xFF == low, (note, "cycle", c, "pins", oe, out, low, high)
        bus.step()
        dut.pin_in.value = sum(v << i for i, v in enumerate(bus.levels))
        dut.we.value = dut.re.value = 0
        op = host_ops(twin) if host_ops else None
        pop = None
        if op and op[0] == "tx" and got["tx"] < 8:
            dut.we.value, dut.addr.value, dut.wdata.value = 1, ENG + 19, op[1]
            pop = lambda: twin.send(op[1] & 0xFF, op[1] >> 8)
        elif op and op[0] in ("rx", "log"):
            dut.re.value, dut.addr.value = 1, ENG + (20 if op[0] == "rx" else 21)
            await cocotb.triggers.Timer(1, "ns")
            r = int(dut.rdata.value)
            pre = {"rx": bus_rx_before, "log": bus_log_before}[op[0]]
            check_read(op[0], r, pre[0], note)
            q = twin.rx if op[0] == "rx" else twin.log
            if pre[0]:
                pop = (lambda: q.popleft()) if op[0] == "rx" else (lambda: q.pop(0))
        elif op and op[0] == "noise":               # traffic that must not change the engine
            dut.we.value, dut.addr.value, dut.wdata.value = 1, 0xA0 | op[1] & 0x1F, op[1]
        bus_rx_before[0], bus_log_before[0] = list(twin.rx), list(twin.log)
        if pop:
            pop()
            bus_rx_before[0], bus_log_before[0] = list(twin.rx), list(twin.log)
        await FallingEdge(dut.clk)
    dut.we.value = dut.re.value = 0
    return bus


bus_rx_before, bus_log_before = [[]], [[]]          # FIFO contents of the present cycle


def check_read(kind, word, q, note):
    if not q:
        assert word >> 31 == 0, (note, kind, "must be empty")
    elif kind == "rx":
        assert word >> 31 == 1 and word & 0x3FF == q[0][0] << 8 | q[0][1], (note, kind, hex(word), q[0])
    else:
        pc, line, cause, err = q[0]
        assert word == 1 << 31 | line << 26 | CAUSES[cause] << 23 | pc << 16 | err & 0xFFFF, (note, hex(word), q[0])


async def setup(dut):
    cocotb.start_soon(Clock(dut.clk, 16, "ns").start())
    h = Host(dut)
    await h.reset()
    return h


def clear():
    bus_rx_before[0], bus_log_before[0] = [], []


@cocotb.test()
async def protocols(dut):
    """Each protocol with the device in each role."""
    h = await setup(dut)
    fast_i2c = dict(tLOW="1.3us", tHIGH="0.6us", tVD="0.9us", tSUSTA="0.6us", low="1.6us", high="0.9us", dly="300ns")
    spi = dict(half="200ns", halfm="150ns", valid="120ns", dly="50ns", gap="300ns")
    cases = [("uart_parity", dict(bit="60 cycles"), [(0, 0x35), (0, 0xC1)], [], 2200),
             ("spi_cpha0", spi, [(0, 0x9F), (0, 0x3A), (1, 0)], [(0, 0x12), (0, 0xEF)], 900),
             ("spi_cpha1", dict(spi, lead="fall"), [(0, 0x9F), (0, 0x3A), (1, 0)], [(0, 0x12), (0, 0xEF)], 900),
             ("i2c", fast_i2c, [(0, 0xA0), (0, 0x55), (2, 0xFF), (0, 0xA1), (0, 0), (0, 0xFF), (1, 0)],
              [(0, 0xDE), (0, 0xAD)], 9500)]
    for name, defs, da, db, cycles in cases:
        p = assemble((ROOT / "programs" / f"{name}.jan").read_text(), **defs)
        await h.load(p.words, p.times)
        for role in (A, B, REF):
            clear()
            es = {r: Engine(p.words, p.times, role=r, name=r, match=0xA0, mask=0xFE, fifo=8) for r in (A, B, REF)}
            for t, d in da:
                es[A].send(d, t)
            for t, d in db:
                es[B].send(d, t)
            ops = (lambda tw: ("rx",)) if role != REF else (lambda tw: ("rx",) if len(tw.rx) > 3 else None)
            await compare(dut, h, es[role], [es[r] for r in es if r != role], cycles, host_ops=ops,
                          note=f"{name} {role}")
            assert all(e.log == [] and e.state != "HALT" for e in es.values()), name
            dut._log.info("%s role %s: %d cycles are equal", name, role, cycles)


@cocotb.test()
async def directed(dut):
    """The cases of the second review (sw/tests/directed.py)."""
    h, bad = await setup(dut), []
    for c in CASES:
        await h.load(c.p.words, c.p.times)
        clear()
        try:
            await compare(dut, h, c.engine(), [], c.cycles, ext=c.ext, note=c.name)
        except AssertionError as e:
            bad.append((c.name, str(e)[:200]))
    assert not bad, bad


@cocotb.test()
async def random_data_lines(dut):
    """Programs with data on two lines, and external devices that change these lines near the limits of the windows. Changes
    before the slot, in its first cycle, and after it all occur. An edge often closes two data bits at the same time."""
    h = await setup(dut)
    for seed in range(SEED, SEED + COUNT):
        rng = random.Random(seed ^ 0xDA7A)
        own = ["A", rng.choice("AAB")]
        src = ["line L0 idle %s low pushpull" % rng.choice(["A", "none"]), "line L1 idle %s high pushpull" % rng.choice([own[1], "none"]),
               "line L2 idle A high pushpull", "start: A: L2 fall at T0 min T0 max inf of t0 set t0"]
        times, up = {}, 1

        def tm(lo, hi):
            n = rng.randint(lo, hi)
            times[f"x{n}"] = n
            return f"x{n}"
        pool = [tm(1, 60) for _ in range(10)]
        cyc = lambda n: times[n]
        for _ in range(rng.randint(4, 9)):
            for l in rng.sample([0, 1], rng.randint(1, 2)):
                lo, at, hi = sorted(rng.sample(pool, 3), key=cyc)
                v = rng.choice(["data", "data", "data", "~data", "high", "low"])
                src.append(f"{own[l]}: L{l} = {v} at {at} min {rng.choice([lo, 'T0'])} max {rng.choice([hi, 'next', 'next'])} of t0")
            if rng.random() < 0.3:
                src.append(f"quiet at {rng.choice(pool)} of t0")
            src.append(f"A: L2 {['fall', 'rise'][up]} at {rng.choice(pool)} min T0 max inf of t0 set t0")
            up ^= 1
            src.append(rng.choice(["end A", "end B", f"br A.{rng.randint(0, 2)} == 1 -> start", f"A: L0 = par at {pool[0]} min T0 max {pool[0]} of t0", "mark 3"]))
        src = [f"time {n} = {c} cycles" for n, c in times.items()] + src + ["jmp start"]
        p = assemble("\n".join(src), grace="20 cycles")
        ext = {}
        for l in range(3):
            c, v, seq = rng.randint(8, 30), rng.getrandbits(1) if l < 2 else 1, {}
            while c < 1000:
                v ^= 1
                seq[c] = v
                c += rng.choice([rng.randint(1, 8), rng.randint(5, 60)]) if l < 2 else rng.randint(6, 70)
            ext[l] = (lambda seq, s: lambda c: s.__setitem__(0, seq.get(c, s[0])) or s[0])(seq, [1])
        await h.load(p.words, p.times)
        clear()
        twin = Engine(p.words, p.times, role=REF, name=REF, tol=rng.choice([0, 0, 2]), fifo=8)
        ops = lambda tw: ("rx",) if len(tw.rx) > 3 else ("log",) if tw.log else None
        await compare(dut, h, twin, [], 900, ext=ext, host_ops=ops, note=f"data lines seed {seed}")


async def self_test(dut, h, p, twins, cycles, note):
    """Loopback: both engines of the device run one copy of the program, and both are compared with the model."""
    await h.write(0xC0, 0b11100)
    for i, tw in enumerate(twins):
        b, f = ENG + 32 * i, tw.fault
        for n in range(1, 15):
            await h.write(b + n, p.times[n])
        await h.write(b, config(tw))
        await h.write(b + 15, tw.pc | tw.recover << 7)
        await h.write(b + 16, tw.match | tw.mask << 8)
        await h.write(b + 17, (KINDS[f.kind] | f.pc << 3 | f.count << 10) if f else 0)
        await h.write(b + 18, f.arg & 0xFFFF if f else 0)
        for t, d in tw.tx:
            await h.write(b + 19, t << 8 | d)
    bus, sig = Bus(twins), [internal(dut, i) for i in (0, 1)]
    await h.write(0xC0, 0b10011)                    # both engines start in the same cycle
    for c in range(cycles):
        for i, tw in enumerate(twins):
            exp = expected(tw)
            got = {n: int(s.value) for n, s in sig[i].items()}
            assert got == exp, (note, "engine", i, "cycle", c, {n: (got[n], exp[n]) for n in exp if got[n] != exp[n]})
        assert int(dut.pin_oe.value) == 0, (note, "cycle", c, "a pin is driven in loopback")
        dut.pin_in.value = random.getrandbits(8)    # the pins must have no effect
        bus.step()
        await FallingEdge(dut.clk)
    return bus


@cocotb.test()
async def random_loopback(dut):
    """The same random programs on both engines of the device. Without a fault, both logs must stay empty."""
    h = await setup(dut)
    for seed in range(SEED, SEED + COUNT):
        rng = random.Random(seed ^ 0x10095)
        src, faults = generate(rng)
        p = assemble(src, grace="200 cycles")
        for i, w in enumerate(p.words):
            await h.write(i, w)
        f = rng.choice(faults)
        fault = Fault(rng.choice(list(KINDS)), f[0], 0, rng.randint(0, 120)) if rng.random() < 0.5 else None
        who = rng.choice([A, B])
        twins = [Engine(p.words, p.times, role=r, name=r, fault=fault if r == who else None, fifo=8) for r in (A, B)]
        for tw in twins:
            for _ in range(8):
                tw.send(rng.randrange(256))
        await self_test(dut, h, p, twins, 1000, f"loopback seed {seed}")
        assert fault or not any(tw.log for tw in twins), seed


@cocotb.test()
async def random_contracts(dut):
    """Random valid programs, with one random fault in the device or in the other side."""
    h = await setup(dut)
    for seed in range(SEED, SEED + COUNT):
        rng = random.Random(seed)
        src, faults = generate(rng)
        p = assemble(src, grace="200 cycles")
        await h.load(p.words, p.times)
        role = rng.choice([A, B, REF])
        f = rng.choice(faults)
        fault = Fault(rng.choice(list(KINDS)), rng.choice([f[0], rng.randrange(1, len(p.words))]), 0, rng.randint(0, 120))
        if fault.kind == "shift" and rng.random() < 0.5:
            fault.arg = -fault.arg
        who = rng.choice([A, B, None])
        es = {r: Engine(p.words, p.times, role=r, name=r, fault=fault if r == who else None, fifo=8,
                        tol=rng.choice([0, 0, 3])) for r in (A, B, REF)}
        for r in "AB":
            for _ in range(8):
                es[r].send(rng.randrange(256))
        clear()
        await compare(dut, h, es[role], [es[r] for r in es if r != role], 1200, note=f"seed {seed} role {role}",
                      host_ops=lambda tw: rng.choice([("rx",), ("log",), ("noise", rng.getrandbits(32)), None, None]))


def soup(rng):
    """Random instructions: each one is legal, but the program as a whole is usually not a valid contract."""
    n = rng.randint(6, 30)
    tgt = lambda: rng.randint(1, n - 1)
    words = [encode(CFG, lines=[dict(owner=rng.randint(0, 2), level=rng.randint(0, 1), od=rng.randint(0, 1))
                                for _ in range(4)], lsb=rng.randint(0, 1), odd=rng.randint(0, 1))]
    while len(words) < n:
        op = rng.choices([EDGE, LEVEL, ALT, LOOP, BR, WORD], [5, 6, 3, 1, 1, 2])[0]
        ev = lambda: dict(ref=rng.randint(0, 2), set=rng.randint(0, 3), at=rng.randint(0, 13), min=rng.randint(0, 13),
                          max=rng.choice([15] + list(range(14))))
        if op in (EDGE, LEVEL):
            words.append(encode(op, owner=rng.randint(0, 3), line=rng.randint(0, 3),
                                value=rng.choice([0, 1, 0, 1, 2]) if op == EDGE else rng.randint(0, 7),
                                wrx=int(op == EDGE and rng.random() < .15), wtx=int(op == EDGE and rng.random() < .15),
                                **ev()))
        elif op == ALT:
            k = rng.randint(2, 4)
            for i in range(k):
                words.append(encode(ALT, owner=rng.randint(0, 1), line=rng.randint(0, 3), value=rng.randint(0, 1),
                                    quiet=int(rng.random() < .2), last=int(i == k - 1), target=tgt(), **ev()))
        elif op == LOOP:
            words.append(encode(LOOP, ctr=rng.randint(0, 1), n=rng.randint(1, 4), target=tgt()))
        elif op == BR:
            words.append(encode(BR, always=int(rng.random() < .2), src=rng.randint(0, 2), bit=rng.randint(0, 7),
                                val=rng.randint(0, 1), target=tgt()))
        else:
            fn = rng.randint(0, 3)
            words.append(encode(WORD, fn=fn, side=0 if fn == 3 else rng.randint(0, 1),
                                mark=rng.randrange(256) if fn == 3 else 0))
    words.append(encode(BR, always=1, src=0, bit=0, val=0, target=1) if rng.random() < .8 else 0)
    times = [0] + [rng.choice([rng.randint(0, 12), rng.randint(0, 60)]) for _ in range(13)] + [rng.randint(0, 40), 0]
    return words, times


@cocotb.test()
async def random_instructions(dut):
    """Random instructions and random line activity. All violation causes and actions occur."""
    h = await setup(dut)
    causes = set()
    for seed in range(SEED, SEED + COUNT):
        rng = random.Random(seed ^ 0x5A5A5A)
        words, times = soup(rng)
        await h.load(words, times)
        fault = Fault(rng.choice(list(KINDS)), rng.randrange(1, len(words)), rng.randint(0, 2), rng.randint(0, 30)) \
            if rng.random() < .5 else None
        if fault and fault.kind == "shift" and rng.random() < .5:
            fault.arg = -fault.arg
        pins = rng.choice([(0, 1, 2, 3), (4, 5, 6, 7), tuple(rng.sample(range(8), 4))])
        tw = Engine(words, times, role=rng.choice([A, B, A, B, REF]), name="T", tol=rng.choice([0, 1, 5]), pins=pins,
                    match=rng.randrange(256), mask=rng.choice([0, 1, 0x80]), self_check=rng.random() < .3, fault=fault,
                    on_violation=rng.choice(["continue"] * 3 + ["stop", "jump", "jump"]), recover=rng.randrange(len(words)))
        for _ in range(rng.randint(0, 8)):
            tw.send(rng.randrange(256), rng.randint(0, 3))
        rate = rng.choice([0.01, 0.03, 0.1])
        state = {}

        def wiggle(pin):
            def f(cycle):
                if rng.random() < rate:
                    state[pin] = rng.choice([0, 0, None])
                return state.get(pin)
            return f
        clear()
        seen = tw.violation
        def spy(pc, line, cause, err, seen=seen):
            causes.add(cause)
            seen(pc, line, cause, err)
        tw.violation = spy
        await compare(dut, h, tw, [], 700, ext={p: wiggle(p) for p in pins}, note=f"soup {seed}",
                      host_ops=lambda e: rng.choice([("rx",), ("log",), ("tx", rng.getrandbits(10)), None, None, None,
                                                     None, ("noise", rng.getrandbits(32))]))
    dut._log.info("violation causes that occurred: %s", sorted(causes))
    if COUNT >= 40:
        assert causes == set(CAUSES)
