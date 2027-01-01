"""UART, SPI, and I2C in the roles A, B, and REFEREE on one bus. All results are from the model."""
import pytest
from util import *

DATA = [0x00, 0xFF, 0x55, 0xA3, 0x01, 0x80, 0x7E]


@pytest.mark.parametrize("prog,defs", [("uart", {}), ("uart", {"bit": "1us"}), ("uart", {"bit": "104.167us"}),
                                       ("uart_parity", {}), ("uart_parity", {"parity": "odd"})])
def test_uart(prog, defs):
    p = load(prog, **defs)
    es, bus = trio(p)
    bit = p.cycles["bit"]
    got = run(bus, [(es[0], [(0, d) for d in DATA])], limit=100 * bit + 1000, idle=12 * bit)
    clean(bus)
    assert got == {A: [], B: [(0, d) for d in DATA], REF: [(0, d) for d in DATA]}


def uart_decode(wave, bit):
    """Independent UART decoder: it samples at the center of each bit."""
    out, i = [], 1
    while i < len(wave):
        if wave[i - 1] == 1 and wave[i] == 0:
            b = [wave[i + int((n + 0.5) * bit)] for n in range(10)]
            assert b[0] == 0 and b[9] == 1
            out.append(sum(x << n for n, x in enumerate(b[1:9])))
            i += int(9.5 * bit)
        i += 1
    return out


def test_uart_waveform():
    p = load("uart")
    es, bus = trio(p)
    bus.wave = []
    run(bus, [(es[0], [(0, d) for d in DATA])], idle=12 * 521)
    w = [x[0] for x in bus.wave]
    assert uart_decode(w, 60e6 / 115200) == DATA
    edges = [i for i in range(1, len(w)) if w[i] != w[i - 1]]
    assert all((e - edges[0]) % p.cycles["bit"] == 0 for e in edges)     # each edge at its exact cycle


@pytest.mark.parametrize("mode", range(4))
def test_spi(mode):
    p = load(f"spi_cpha{mode & 1}", lead="fall" if mode & 2 else "rise")
    es, bus = trio(p)
    bus.wave = []
    mosi, miso = [0x9F, 0x00, 0xFF, 0x5A], [0x12, 0xEF, 0x40, 0x18]
    got = run(bus, [(es[0], [(0, d) for d in mosi] + [(1, 0)] + [(0, 0xC3), (1, 0)]),
                    (es[1], [(0, d) for d in miso + [0x77]])], idle=2000)
    clean(bus)
    sent_b = miso + [0x77]
    assert [d for s, d in got[A] if s == 1] == sent_b
    assert [d for s, d in got[B] if s == 0] == mosi + [0xC3]
    assert got[REF] == [x for m, s in zip(mosi, miso) for x in ((0, m), (1, s))] + [(2, 1), (0, 0xC3), (1, 0x77), (2, 1)]
    # Independent decoder: sample at the edge that the mode gives.
    rise = mode in (0, 3)
    w, o = bus.wave, []
    for a, b in zip(w, w[1:]):
        if b[0] == 0 and a[1] != b[1] and b[1] == int(rise) and a[0] == 0:
            o.append(b[2])
    by = [int("".join(map(str, o[i:i + 8])), 2) for i in range(0, len(o), 8)]
    assert by == mosi + [0xC3]


FAST = dict(tLOW="1.3us", tHIGH="0.6us", tVD="0.9us", tSUSTA="0.6us", low="1.6us", high="0.9us", dly="300ns")
STOP, RESTART = (1, 0x00), (2, 0xFF)
ACK, NACK = (0, 0x00), (0, 0xFF)


@pytest.mark.parametrize("speed", [{}, FAST])
def test_i2c_write_restart_read(speed):
    p = load("i2c", **speed)
    es, bus = trio(p, match=0xA0, mask=0xFE)
    a = [(0, 0xA0), (0, 0x10), (0, 0x55), RESTART, (0, 0xA1), ACK, ACK, NACK, STOP]
    got = run(bus, [(es[0], a), (es[1], [(0, 0xDE), (0, 0xAD), (0, 0x3C)])])
    clean(bus)
    w = [(0, 0xA0), (0, 0x10), (0, 0x55), (2, 2), (0, 0xA1)]
    r = [(1, 0xDE), (1, 0xAD), (1, 0x3C)]
    assert got[REF] == w + r + [(2, 1)]
    assert got[B] == w + [(2, 1)]
    assert got[A] == [(2, 2)] + r + [(2, 1)]


def test_i2c_other_target_is_mute():
    """Two targets with different addresses. The one that is not selected stays silent and in step."""
    p = load("i2c", **FAST)
    a = Engine(p.words, p.times, role=A, name=A)
    b1 = Engine(p.words, p.times, role=B, name="B1", match=0xA0, mask=0xFE)
    b2 = Engine(p.words, p.times, role=B, name="B2", match=0x42, mask=0xFE)
    bus = Bus([a, b1, b2])
    got = run(bus, [(a, [(0, 0xA0), (0, 0x11), RESTART, (0, 0x43), NACK, STOP]), (b2, [(0, 0x99)])])
    clean(bus)
    assert got["B1"] == [(0, 0xA0), (0, 0x11), (2, 2)]
    assert got["B2"] == [(0, 0x43), (2, 1)]
    assert got[A] == [(2, 2), (1, 0x99), (2, 1)]


def test_i2c_absent_target_gives_nack():
    p = load("i2c", **FAST)
    es, bus = trio(p, match=0x42, mask=0xFE)
    run(bus, [(es[0], [(0, 0xA0), STOP])])
    clean(bus)
    assert es[0].k == 1


def test_i2c_clock_stretch_by_slow_host():
    """B has no data for 100 us. It holds SCL low, A waits, and there is no violation."""
    p = load("i2c", **FAST)
    es, bus = trio(p, match=0xA0, mask=0xFE)
    for t, d in [(0, 0xA1), NACK, STOP]:
        es[0].send(d, t)
    bus.wave = []
    bus.step(6000)
    es[1].send(0x6B)
    bus.step(6000)
    clean(bus)
    scl, low, longest = [x[0] for x in bus.wave], 0, 0
    for v in scl:
        low = 0 if v else low + 1
        longest = max(longest, low)
    assert longest > 3000
    assert (1, 0x6B) in es[0].rx


def test_i2c_clock_stretch_by_external_device():
    """A device that is not Janus holds SCL low after each SCL fall."""
    p = load("i2c", **FAST)
    es, bus = trio(p, match=0xA0, mask=0xFE)
    st = {"prev": 1, "until": 0}

    def hold(cycle):
        v = bus.levels[0]
        if st["prev"] and not v:
            st["until"] = cycle + 400
        st["prev"] = v
        return 0 if cycle < st["until"] else None
    bus.ext[0] = hold
    got = run(bus, [(es[0], [(0, 0xA0), (0, 0x37), STOP])])
    clean(bus)
    assert got[B] == [(0, 0xA0), (0, 0x37), (2, 1)]


@pytest.mark.parametrize("parity", ["even", "odd"])
def test_parity_on_the_wire(parity):
    """All roles share the parity logic, so only the waveform can show an error in it."""
    p = load("uart_parity", parity=parity, bit="40 cycles")
    es, bus = trio(p)
    bus.wave = []
    run(bus, [(es[0], [(0, d) for d in DATA])], idle=600)
    clean(bus)
    w, i, seen = [x[0] for x in bus.wave], 1, []
    while i < len(w):
        if w[i - 1] and not w[i]:
            b = [w[i + 20 + 40 * n] for n in range(11)]
            seen.append(sum(x << n for n, x in enumerate(b[1:9])))
            assert sum(b[1:10]) % 2 == (parity == "odd") and b[10] == 1
            i += 40 * 10 + 20
        i += 1
    assert seen == DATA
