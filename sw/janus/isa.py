"""Encoding constants from docs/ISA.md section 8."""
try:
    from functools import lru_cache
except ImportError:                     # MicroPython on the demo board
    def lru_cache(maxsize=None):
        return lambda f: f

HALT, EDGE, LEVEL, ALT, LOOP, BR, WORD, CFG = range(8)
OWN_A, OWN_B, OWN_AB, OWN_NONE = range(4)
V_LOW, V_HIGH, V_DATA, V_NDATA, V_ACK, V_MACK, V_PAR, V_Z = range(8)
W_END, W_DROP, W_KEEP, W_MARK = range(4)
SRC_A, SRC_B, SRC_K = range(3)
T_ZERO, T_GRACE, T_INF = 0, 14, 15
TIMER_MAX = (1 << 20) - 1
MEM_WORDS = 128


def bits(w, hi, lo):
    return (w >> lo) & ((1 << (hi - lo + 1)) - 1)


def time_decode(e):
    return (e & 0x7FFF) * (32 if e & 0x8000 else 1)


def time_encode(cycles):
    if cycles < 0:
        raise ValueError("negative time")
    if cycles < 0x8000:
        return cycles
    m = (cycles + 16) // 32
    if m > 0x7FFF:
        raise ValueError(f"time of {cycles} cycles is more than {0x7FFF * 32}")
    return 0x8000 | m


@lru_cache(maxsize=None)
def decode(w):
    """Return a dict of the fields of one instruction. The result is shared: do not change it."""
    op = bits(w, 31, 29)
    d = {"op": op}
    if op in (EDGE, LEVEL):
        d.update(owner=bits(w, 28, 27), line=bits(w, 26, 25), value=bits(w, 24, 22), ref=bits(w, 21, 20),
                 set=bits(w, 19, 18), wrx=bits(w, 17, 17), wtx=bits(w, 16, 16), at=bits(w, 15, 12),
                 min=bits(w, 11, 8), max=bits(w, 7, 4))
    elif op == ALT:
        d.update(owner=bits(w, 28, 28), line=bits(w, 27, 26), value=bits(w, 25, 25), quiet=bits(w, 24, 24),
                 last=bits(w, 23, 23), ref=bits(w, 22, 21), set=bits(w, 20, 19), at=bits(w, 18, 15),
                 min=bits(w, 14, 11), max=bits(w, 10, 7), target=bits(w, 6, 0), wrx=0, wtx=0)
    elif op == LOOP:
        d.update(ctr=bits(w, 28, 28), n=bits(w, 27, 20) + 1, target=bits(w, 6, 0))
    elif op == BR:
        d.update(always=bits(w, 28, 28), src=bits(w, 27, 26), bit=bits(w, 25, 23), val=bits(w, 22, 22),
                 target=bits(w, 6, 0))
    elif op == WORD:
        d.update(fn=bits(w, 28, 27), side=bits(w, 26, 26), mark=bits(w, 25, 18))
    elif op == CFG:
        d.update(lines=[dict(owner=bits(w, 4 * i + 3, 4 * i + 2), level=bits(w, 4 * i + 1, 4 * i + 1),
                             od=bits(w, 4 * i, 4 * i)) for i in range(4)],
                 lsb=bits(w, 16, 16), odd=bits(w, 17, 17))
    return d


_F = {
    EDGE: dict(owner=27, line=25, value=22, ref=20, set=18, wrx=17, wtx=16, at=12, min=8, max=4),
    ALT: dict(owner=28, line=26, value=25, quiet=24, last=23, ref=21, set=19, at=15, min=11, max=7, target=0),
    LOOP: dict(ctr=28, n=20, target=0),
    BR: dict(always=28, src=26, bit=23, val=22, target=0),
    WORD: dict(fn=27, side=26, mark=18),
}
_F[LEVEL] = _F[EDGE]


def encode(op, **f):
    if op == HALT:
        return 0
    w = op << 29
    if op == CFG:
        for i, l in enumerate(f["lines"]):
            w |= (l["owner"] << 2 | l["level"] << 1 | l["od"]) << (4 * i)
        return w | f["lsb"] << 16 | f["odd"] << 17
    if op == LOOP:
        f = dict(f, n=f["n"] - 1)
    for k, v in f.items():
        w |= v << _F[op][k]
    return w
