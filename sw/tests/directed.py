"""Directed cases from the second independent review. The model tests check the results below, and the lockstep test
(test/lockstep) compares the RTL with the model in each cycle of the same cases.

Time 0 of each case is the fall of L1, 20 cycles after the start. (cycle, level) lists give the levels of an external device.
"""
from types import SimpleNamespace as Case
from janus.asm import assemble
from janus.model import A, B, REF, Engine, Fault

T = "time q = 50 cycles\ntime a = 60 cycles\ntime m = 100 cycles\ntime g = 140 cycles\n"
LINES = "line L0 idle {} {} {}\nline L1 idle A high pushpull\nline L2 idle A low pushpull\n"
GO = "A: L1 fall at T0 min T0 max inf of t0 set t0\n"
END = "quiet at m of t1\nhalt\n"
TWO = GO + "A: L0 = data at T0 min T0 max next of t0\nA: L1 = data at T0 min T0 max next of t0\nA: L2 rise at a min q max inf of t0 set t1\n"


def wave(idle, *changes):
    def level(c):
        v = idle
        for t, x in changes:
            if c >= 20 + t:
                v = x
        return v
    return level


def case(name, src, role, ext, log, rx=(), line=("A", "high", "pushpull"), cycles=260, tx=(), check=None, **kw):
    if "ext1" not in kw:
        ext = {1: wave(1, (0, 0)), **ext}
    kw.pop("ext1", None)
    p = assemble(T + LINES.format(*line) + src, grace="20 cycles")

    def engine():
        e = Engine(p.words, p.times, role=role, name=role, **kw)
        for t, d in tx:
            e.send(d, t)
        return e
    return Case(name=name, p=p, engine=engine, ext=ext, log=log, rx=list(rx), cycles=cycles, check=check)


def anchors(n):
    return lambda e, bus: e.t[0] - e.t[1] == n


L2 = {2: wave(0, (60, 1))}
CASES = [
    # Two data bits that one edge closes: the next instruction must see both bits
    case("two bits, end", TWO + "end A\n" + END, REF, L2, [], [(0, 2)]),
    case("two bits, br", TWO + "br A.1 == 1 -> yes\nmark 1\nhalt\nyes: mark 2\nhalt\n", REF, L2, [], [(2, 2)]),
    case("two bits, par", TWO + "A: L2 = par at a min T0 max m of t1\n" + END, REF, {0: wave(1), 2: wave(0, (60, 1))}, []),
    # A held change, and a second change in the first cycle of the slot: the slot examines the second change with its own time
    case("edge after a stray change", GO + "quiet at q of t0\nA: L0 fall at q min q max m of t0 set t1\n" + END, REF,
         {0: wave(0, (46, 1), (52, 0))}, [(0, 0, "STRAY")], line=("A", "low", "pushpull"), check=anchors(52)),
    case("level after an early change", GO + "quiet at q of t0\nA: L0 = data at q min q max m of t0 set t1\n" + END, REF,
         {0: wave(0, (46, 1), (52, 0))}, [], line=("none", "low", "pushpull")),
    case("late change after a held change", GO + "quiet at q of t0\nA: L0 = data at T0 min T0 max q of t0 set t1\n" + END, REF,
         {0: wave(0, (46, 1), (52, 0))}, [(3, 0, "LATE", 2)], line=("none", "low", "pushpull")),
    # A held change to the other level does not make an alternative impossible
    case("alternative after a held change", GO + "quiet at q of t0\nchoice A:\n0: L0 rise at T0 min T0 max inf of t0 -> x\n"
         "1: L2 rise at T0 min T0 max inf of t0 -> y\nx: mark 1\nhalt\ny: mark 2\nhalt\n", REF,
         {0: wave(1, (46, 0), (120, 1))}, [], [(2, 1)], line=("none", "high", "pushpull")),
    # The fault unit
    case("shift at the limit of the timer", "time z = 1048544 cycles\n" + GO.replace("at T0", "at z") + "mark 1\nhalt\n", A, {}, [], [(2, 1)],
         ext1=0, fault=Fault("shift", 1, 0, 100)),
    case("missing edge sets the anchor", GO + "A: L2 rise at a min T0 max inf of t0 set t1\n" + END, A, {}, [], ext1=0, check=anchors(60),
         fault=Fault("missing", 2, 0, 0)),
    case("no glitch from a mute engine", GO + "B: L0 = low at T0 min T0 max q of t0\nB: L0 = high at a min q max m of t0\n"
         "B: L0 = mack at m min m max g of t0\nx: jmp x\n", B, {}, [], line=("B", "high", "opendrain"), cycles=400, match=0xFF,
         mask=0xFF, fault=Fault("glitch", 2, 0, 170), check=lambda e, bus: all(w[0] for w in bus.wave[150:])),
    # An alternative does not join an edge of a different device, also if the change was held
    case("alternative does not join", GO + "quiet at q of t0\nchoice A:\n0: L0 fall at T0 min T0 max inf of t0 -> x\n"
         "1: L2 rise at m min T0 max inf of t0 -> x\nx: jmp x\n", A, {0: wave(None, (38, 0))}, [],
         line=("A", "high", "opendrain"), tx=[(1, 0)], ext1=0, check=lambda e, bus: e.oe[0] == 0),
    # Two cases from the defect test (tools/mutate.py): no other test found these defects
    case("flip fault", GO + "A: L0 = high at q min T0 max m of t0\nx: jmp x\n", A, {}, [], ext1=0, fault=Fault("flip", 2, 0, 0),
         check=lambda e, bus: bus.wave[50][0] == 1 and bus.wave[200][0] == 0),
    case("wait for receive space", GO + "mark 5\n" * 8 + "B: L0 rise at q min T0 max inf of t0 wait rx\nhalt\n", B, {}, [], [(2, 5)] * 8,
         line=("B", "low", "pushpull"), check=lambda e, bus: bus.wave[250][0] == 0 and e.state == "WAIT"),
]
