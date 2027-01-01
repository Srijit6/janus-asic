"""One regression test for each finding of the independent RTL review (docs/VERIFICATION.md). Model."""
import pytest
from janus.asm import assemble, AsmError
from janus.isa import *
from janus.model import Engine, Bus, A, B, REF
from directed import CASES
from util import *

HEAD = """time at = 60 cycles
time lo = 40 cycles
time hi = 80 cycles
time d  = 10 cycles
time v  = 20 cycles
line C idle A high opendrain
line D idle A high pushpull
line Y idle B low pushpull
line E idle A high pushpull
start: A: C fall at at min T0 max inf of t0 set t0
"""


def go(body, ext=None, cycles=3000, send=(), grace="100 cycles", **kw):
    p = assemble(HEAD + body + "\nhalt", grace=grace)
    es, bus = trio(p, **kw)
    for e, t, x in send:
        es["AB".index(e)].send(x, t)
    bus.ext.update({k: (lambda c, f=f: f(c, bus)) for k, f in (ext or {}).items()})
    bus.wave = []
    bus.step(cycles)
    return p, es, bus


@pytest.mark.parametrize("tag", [0, 1])
def test_quiet_alternative_does_not_touch_its_line(tag):
    """Finding 2. Line Y is high and B drives it. A selects or does not select the quiet alternative."""
    p, es, bus = go("""B: Y rise at at min lo max hi of t0 set t0
choice A:
  0: D fall at at min lo max hi of t0 set t0 -> x
  1: quiet on Y max hi of t0 set t0 -> y
x: mark 7
halt
y: mark 9""", send=[("A", tag, 0)])
    clean(bus)
    assert all(list(e.rx) == [(2, 9 if tag else 7)] for e in es)
    assert all(e.state == "HALT" for e in es)


def test_jump_resets_the_word():
    """Finding 3. After a glitch and a jump, the next UART bytes are correct."""
    p = load("uart", bit="100 cycles")
    e = Engine(p.words, p.times, role=B, name=B, on_violation="jump", recover=1)
    bits = lambda x: [0] + [x >> i & 1 for i in range(8)] + [1]
    wave = [1] * 300 + [b for v in (0xFF,) for b in bits(v) for _ in range(100)] + [1] * 1500
    wave[300 + 450:300 + 454] = [0] * 4                 # a glitch in bit 3; the jump then waits for a start
    wave += [b for v in (0x0F, 0x33) for b in bits(v) for _ in range(100)] + [1] * 400
    bus = Bus([e], {0: lambda c: wave[min(c, len(wave) - 1)]})
    bus.step(len(wave))
    assert list(e.rx)[-2:] == [(0, 0x0F), (0, 0x33)]


def test_choice_without_possible_alternative():
    """Finding 4. D and E are already high."""
    p, es, bus = go("""choice A:
  0: D rise at at min lo max hi of t0 set t0 -> start
  1: E rise at at min lo max hi of t0 set t0 -> start
mark 3""")
    for e in es:
        assert [x[2] for x in e.log] == ["MISSING"] and list(e.rx) == [(2, 3)] and e.state == "HALT"


def test_two_open_levels_of_one_side():
    """Finding 5. Both levels close at the same edge; the second capture is one cycle later."""
    p, es, bus = go("""A: D = data at d min T0 max next of t0
A: E = data at d min T0 max next of t0
A: C rise at at min lo max hi of t0 set t0
A: D = data at d min T0 max next of t0
A: E = data at d min T0 max next of t0
A: C fall at at min lo max hi of t0 set t0
A: D = data at d min T0 max v of t0
A: D = data at d min T0 max v of t0
end A""", send=[("A", 0, 0b10010000)])
    clean(bus)
    assert list(es[1].rx)[0][1] == 0b100100


@pytest.mark.parametrize("when", range(150, 760, 60))
def test_late_transmit_word_is_not_cut(when):
    """Finding 6. A word that arrives in the middle of a byte is sent complete in the next byte."""
    p = load("spi_cpha0", half="200ns", halfm="150ns", valid="120ns", dly="100ns", gap="300ns")
    es, bus = trio(p)
    for t, x in [(0, 1), (0, 2), (0, 3), (1, 0)]:
        es[0].send(x, t)
    bus.step(when)
    es[1].send(0x42)
    bus.step(3000)
    clean(bus)
    got = [x for s, x in es[0].rx if s == 1]
    assert sorted(got) == sorted([0x42, 0xFF, 0xFF]) or got == [0xFF] * 3 and len(es[1].tx) == 1


JOIN = 130


def test_open_drain_edge_that_another_device_makes_first():
    """Finding 7a. A joins a fall that a device made early, and the line stays low."""
    low = lambda c, bus: 0 if JOIN <= c < JOIN + 10 else None
    p, es, bus = go("""A: C rise at at min lo max inf of t0 set t0
A: C fall at hi min lo max inf of t0 set t0
A: C rise at at min lo max inf of t0 set t0""", ext={0: low})
    w = [x[0] for x in bus.wave]
    rise = next(i for i in range(1, len(w)) if w[i] and not w[i - 1])
    assert rise + 40 < JOIN < rise + 80, rise       # inside the window, and before the edge of A
    assert w[JOIN - 1] == 1 and w[JOIN] == 0
    end = w.index(1, JOIN)
    assert end - JOIN >= 60 and es[0].state == "HALT"
    clean(bus)


def test_line_is_free_after_early_joint_rise():
    """Finding 7b. After an AB rise, no side still pulls the line."""
    p = assemble(HEAD + "AB: C rise at T0 min T0 max inf of t0 set t0\nquiet at hi of t0\nquiet at hi of t0\nhalt")
    es, bus = trio(p)
    for _ in range(4000):
        bus.step()
        for e in es:
            if e.pc >= 4 and e.state == "RUN":
                assert e.oe[0] == 0


@pytest.mark.parametrize("delay", range(0, 8))
def test_edge_soon_after_z(delay):
    """Finding 8. A device drives Y 0 to 7 cycles after C falls. Y is free before."""
    p = assemble(HEAD + "B: Y = z at d min T0 max v of t0\nA: C rise at at min lo max inf of t0 set t0\n"
                 "B: Y rise at d min T0 max hi of t0 set t1\nmark 1\nhalt", grace="50 cycles")
    e = Engine(p.words, p.times, role=A, name=A)
    bus = Bus([e])
    st = {"c": 1, "on": None}

    def dev(c):
        v = bus.levels[0]
        if v and not st["c"]:
            st["on"] = c + delay
        st["c"] = v
        return 1 if st["on"] is not None and c >= st["on"] else 0
    bus.ext[2] = dev
    bus.step(600)
    assert e.log == [] and list(e.rx) == [(2, 1)]


def test_pending_anchor_is_not_overwritten():
    """Finding 9. D sets t1 when its slot closes; the C rise that also sets t1 waits for it."""
    p, es, bus = go("""A: D = low at d min T0 max v of t0 set t1
A: C rise at d min T0 max inf of t0 set t1
A: C fall at hi min hi max hi of t1""")
    clean(bus)
    w = [x[0] for x in bus.wave]
    rise = next(i for i in range(1, len(w)) if w[i] and not w[i - 1])
    assert w.index(0, rise) - rise == 80


def test_maximum_time_ends():
    """Finding 10a. A timer at its limit counts as expired."""
    p = assemble("time m = 1048544 cycles\nline C idle A high opendrain\nline D idle A high opendrain\n"
                 "A: C fall at T0 min T0 max inf of t0 set t0\nA: D = high at T0 min T0 max m of t0\n"
                 "end A\nmark 1\nhalt")
    e = Engine(p.words, p.times, role=REF, name=REF, tol=100)
    bus = Bus([e], {0: lambda c: 0 if c > 20 else None})
    bus.step(60)
    e.t[0] = TIMER_MAX - 5
    bus.step(40)
    assert (2, 1) in e.rx and e.state == "HALT"


@pytest.mark.parametrize("src", ["A: D = low at d min T0 max v of t1", "quiet at d of t1", "A: D fall at d min T0 max v of t1"])
def test_anchor_without_value_is_rejected(src):
    """Finding 10b."""
    with pytest.raises(AsmError, match="no event has set the anchor t1"):
        assemble(HEAD + src + "\nhalt")


def test_change_after_a_closed_window_is_found():
    """Finding 11. The window 0 to 1 ends before the engine can open it."""
    p = assemble(HEAD + "time one = 1 cycles\nA: D = low at one min T0 max one of t0\nquiet at hi of t0\nhalt")
    for delay, bad in ((1, False), (3, True), (5, True)):
        e = Engine(p.words, p.times, role=B, name=B)
        bus = Bus([e], {0: lambda c: 0 if c >= 40 else None, 1: lambda c: 0 if c >= 40 + delay else None,
                        2: lambda c: None})
        bus.step(300)
        assert bool(e.log) == bad, (delay, e.log)


def test_loop_counter_has_8_bits():
    """Lockstep seed 8092. Two loops use one counter, and the second loop has the smaller `n`: the counter must go
    through 255 to 0, as in the RTL. Before the correction the model counted without a limit."""
    words = [encode(LOOP, ctr=0, n=5, target=2), encode(HALT), encode(LOOP, ctr=0, n=1, target=2), encode(HALT)]
    e = Engine(words, [0] * 16, role=B, name=B)
    bus = Bus([e], {l: lambda c: None for l in range(4)})
    bus.step(200)
    assert e.state != "HALT" and max(e.ctr) <= 255
    bus.step(100)
    assert e.state == "HALT"


# ---- second review (2027-01-02): sw/tests/directed.py
@pytest.mark.parametrize("c", CASES, ids=lambda c: c.name)
def test_second_review(c):
    e = c.engine()
    bus = Bus([e], c.ext)
    bus.wave = []
    bus.step(c.cycles)
    assert [r[:len(x)] for r, x in zip(e.log, c.log)] == c.log and len(e.log) == len(c.log), e.log
    assert list(e.rx) == c.rx
    assert c.check is None or c.check(e, bus), (e.t, e.oe)
