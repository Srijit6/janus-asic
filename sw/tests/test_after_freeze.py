"""Five protocols that were added after the RTL freeze. The same binary runs in the roles A, B, and REFEREE. All results are
from the model. Each waveform is also decoded by code that does not use the program or the engine."""
import pytest
from util import *
from janus.model import Fault

NEW = ["ws2812", "manchester", "ps2", "onewire", "swd"]


def edges(wave, line=0):
    w = [x[line] for x in wave]
    return [(i, w[i]) for i in range(1, len(w)) if w[i] != w[i - 1]]


def pulses(wave, level, line=0):
    """Lengths of all pulses of `level`, and the time from the start of each pulse to the start of the next one."""
    e = edges(wave, line)
    return [(b[0] - a[0], (c[0] - a[0]) if c else None) for a, b, c in
            zip(e, e[1:], e[2:] + [None]) if a[1] == level]


@pytest.mark.parametrize("name", NEW)
def test_assembles_without_warnings(name):
    assert load(name).warnings == []


def test_ws2812():
    p = load("ws2812")
    es, bus = trio(p, tol=3)
    bus.wave = []
    f1, f2 = [0x00, 0xFF, 0xA5, 0x12, 0x80, 0x01], [0x3C, 0x00, 0x7E]
    got = run(bus, [(es[0], [(0, d) for d in f1])], idle=4000)
    for e, w in run(bus, [(es[0], [(0, d) for d in f2])], idle=4000).items():
        got[e] += w
    clean(bus)
    assert got[B] == got[REF] == [(0, d) for d in f1] + [(2, 1)] + [(0, d) for d in f2] + [(2, 1)]
    frames, bits = [], []
    for high, period in pulses(bus.wave, 1):
        ns = high * 1000 / 60
        assert 250 <= ns <= 550 or 650 <= ns <= 950             # the limits of the data sheet
        bits.append(int(ns > 600))
        if period is None or period > 50 * 60:
            frames.append([int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)])
            bits = []
    assert frames == [f1, f2]


def manchester_decode(wave, bit):
    """Use only the distance between edges: one bit time, or half a bit time."""
    w, out, i = [x[0] for x in wave], [], 1
    while i < len(w):
        if w[i] and not w[i - 1]:                               # the start bit
            t, v = i, 0
            for n in range(8):
                a, b = w[t + 3 * bit // 4 - 1], w[t + 5 * bit // 4]
                assert a != b, "no edge in the center of a cell"
                v |= b << n
                t = next(k for k in range(t + 3 * bit // 4, t + 5 * bit // 4) if w[k] != w[k - 1])
            out.append(v)
            i = t + bit
        i += 1
    return out


@pytest.mark.parametrize("bit", [60, 240])
def test_manchester(bit):
    p = load("manchester", bit=f"{bit} cycles")
    es, bus = trio(p, tol=2)
    bus.wave = []
    data = [0x00, 0xFF, 0x55, 0xAA, 0x96, 0x01]
    got = run(bus, [(es[0], [(0, d) for d in data])], idle=10 * bit)
    clean(bus)
    assert got[B] == got[REF] == [(0, d) for d in data]
    assert manchester_decode(bus.wave, bit) == data


def ps2_decode(wave):
    bits = [x[1] for y, x in zip(wave, wave[1:]) if y[0] and not x[0]]       # DAT at each fall of CLK
    out = []
    for i in range(0, len(bits), 11):
        b = bits[i:i + 11]
        assert b[0] == 0 and b[10] == 1 and sum(b[1:10]) % 2 == 1
        out.append(sum(v << n for n, v in enumerate(b[1:9])))
    return out


def test_ps2_and_inhibit():
    p = load("ps2")
    es, bus = trio(p, tol=3)
    bus.wave = []
    data = [0x1C, 0xF0, 0x1C, 0x00, 0xFF]
    got = run(bus, [(es[0], [(0, d) for d in data])], limit=600000, idle=10000)
    clean(bus)
    assert got[B] == got[REF] == [(0, d) for d in data] and ps2_decode(bus.wave) == data
    # The host does not read its receive FIFO. It then holds CLK low, and the device waits.
    es, bus = trio(p, tol=3)
    bus.wave = []
    data = list(range(0x10, 0x10 + es[1].fifo + 1))
    todo = list(data)
    while todo or es[0].tx:
        while todo and len(es[0].tx) < es[0].fifo:
            es[0].send(todo.pop(0))
        bus.step(1000)
        es[2].rx.clear()
        if len(es[1].rx) == es[1].fifo:
            break
    bus.step(60000)
    assert bus.levels[0] == 0 and len(es[1].rx) == es[1].fifo
    first = [d for _, d in es[1].rx]
    es[1].rx.clear()
    bus.step(100000)
    clean(bus)
    assert first + [d for _, d in es[1].rx] == data == ps2_decode(bus.wave)


SCRATCH = [0x50, 0x05, 0x4B, 0x46, 0x7F, 0xFF, 0x0C, 0x10, 0x1C]


def onewire_decode(wave):
    """A list of 'reset' and bytes. The length of the low pulse gives the meaning, as in a 1-Wire analyzer."""
    out, bits, after_reset = [], [], False
    for low, _ in pulses(wave, 0):
        us = low / 60
        if us >= 480:
            assert not bits
            out.append("reset")
            after_reset = True
        elif after_reset:
            assert 60 <= us <= 240
            out.append("presence")
            after_reset = False
        else:
            assert 1 <= us <= 15 or 15 < us <= 120
            bits.append(int(us <= 15))
            if len(bits) == 8:
                out.append(sum(v << n for n, v in enumerate(bits)))
                bits = []
    assert not bits
    return out


def test_onewire_thermometer():
    """Start a conversion, and then read the 9 bytes of the scratchpad of a DS18B20."""
    p = load("onewire")
    es, bus = trio(p, tol=3)
    bus.wave = []
    a = [(0, 0xCC), (0, 0x44), (1, 0), (0, 0xCC), (0, 0xBE)] + [(0, 0)] * 9 + [(1, 0)]
    got = run(bus, [(es[0], a), (es[1], [(0, d) for d in SCRATCH])], limit=900000, idle=40000)
    clean(bus)
    assert got[A] == [(2, 1)] + [(1, d) for d in SCRATCH] + [(2, 1)]
    assert got[B] == [(0, 0xCC), (0, 0x44), (2, 1), (0, 0xCC), (0, 0xBE), (2, 1)]
    assert got[REF] == got[B][:-1] + got[A][1:]
    assert onewire_decode(bus.wave) == ["reset", "presence", 0xCC, 0x44, "reset", "presence", 0xCC, 0xBE] + SCRATCH


def test_onewire_without_a_device():
    es, bus = trio(load("onewire"), tol=3)
    got = run(bus, [(es[0], [(0, 0xCC)])], limit=100000, idle=40000)
    clean(bus)
    assert got == {A: [(2, 2)], B: [(2, 2)], REF: [(2, 2)]}


def swd_request(ap, read, addr):
    b = [1, ap, read, addr >> 2 & 1, addr >> 3 & 1]
    return sum(v << n for n, v in enumerate(b + [sum(b[1:]) & 1, 0, 1]))


def swd_words(v):
    return [(0, v >> 8 * i & 0xFF) for i in range(4)] + [(0, bin(v).count("1") & 1)]


def swd_decode(wave):
    """Sample DIO at each rise of CLK."""
    bits, out = [x[1] for y, x in zip(wave, wave[1:]) if x[0] and not y[0]], []
    val = lambda b: sum(v << n for n, v in enumerate(b))
    while bits:
        q, ack = bits[:8], bits[9:12]
        assert q[0] == 1 and q[6:] == [0, 1] and sum(q[1:6]) % 2 == 0
        item = ("RW"[1 - q[2]], "DA"[q[1]] + "P", q[3] << 2 | q[4] << 3)
        if ack != [1, 0, 0]:
            out.append(item + (val(ack),))
            bits = bits[13:]
            continue
        d = bits[12:45] if q[2] else bits[13:46]
        assert sum(d) % 2 == 0
        out.append(item + (1, val(d[:32])))
        bits = bits[46:]
    return out


def test_swd():
    """Read IDCODE, write CTRL/STAT, read it again. The target gives the answer WAIT to the last request."""
    p = load("swd")
    es, bus = trio(p, tol=3)
    bus.wave = []
    idcode, ctrl = 0x0BC12477, 0x50000000
    a = [(0, swd_request(0, 1, 0)), (0, swd_request(0, 0, 4))] + swd_words(ctrl) + [(0, swd_request(0, 1, 4)),
                                                                                  (0, swd_request(1, 1, 12))]
    assert a[0] == (0, 0xA5)                                    # the known code of "read IDCODE"
    b = [(0, 1)] + swd_words(idcode) + [(0, 1)] + [(0, 1)] + swd_words(ctrl | 0xA0000000) + [(0, 2)]
    got = run(bus, [(es[0], a), (es[1], b)], idle=3000)
    clean(bus)
    assert swd_decode(bus.wave) == [("R", "DP", 0, 1, idcode), ("W", "DP", 4, 1, ctrl), ("R", "DP", 4, 1, ctrl | 0xA0000000),
                                    ("R", "AP", 12, 2)]
    rx = [d for s, d in got[A] if s == 1]
    assert rx[:4] == list(idcode.to_bytes(4, "little")) and rx[4] >> 7 == bin(idcode).count("1") % 2
    assert got[A][-1] == got[B][-1] == (2, 4) and all(e.state == "HALT" for e in es)


@pytest.mark.parametrize("name,a,b,at,fault,cause", [
    ("ws2812", [(0, 0xFF)], [], "DIN rise at bit", ("shift", 240), "LATE"),
    ("manchester", [(0, 0x35)], [], "MAN data", ("shift", 30), "LATE"),
    ("ps2", [(0, 0x1C)], [], "CLK fall at half", ("shift", 800), "LATE"),
    ("onewire", [(0, 0xCC), (1, 0)], [(0, 0)], "DQ rise at rstd", ("shift", -1500), "EARLY"),
    ("swd", [(0, 0xA5)], [(0, 1)] + swd_words(0x0BC12477), "CLK rise", ("shift", -10), "EARLY"),
])
def test_one_fault_is_found(name, a, b, at, fault, cause):
    """A moves one edge out of its window. B and the referee log the same event with the same time error."""
    p = load(name)
    text = (ROOT / "programs" / f"{name}.jan").read_text().splitlines()
    pc = next(i for i, ln in enumerate(p.src) if ln and at in " ".join(text[ln - 1].split()))
    es, bus = trio(p, tol=3, fault=Fault(fault[0], pc, 0, fault[1]))
    run(bus, [(es[0], a), (es[1], b)], limit=400000, idle=40000)
    first = [e.log[0] for e in es[1:]]
    assert first[0] == first[1] and first[0][0] == pc and first[0][2] == cause, (pc, first)
