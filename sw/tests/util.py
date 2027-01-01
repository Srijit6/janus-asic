import pathlib
from janus.asm import assemble
from janus.model import Engine, Bus, A, B, REF

ROOT = pathlib.Path(__file__).parents[2]


def load(name, **defs):
    return assemble((ROOT / "programs" / f"{name}.jan").read_text(), **defs)


def trio(p, fault=None, faulty=A, **kw):
    """One program in the roles A, B, and REFEREE on one bus."""
    es = [Engine(p.words, p.times, role=r, name=r, fault=fault if r == faulty else None, **kw)
          for r in (A, B, REF)]
    return es, Bus(es)


def run(bus, feeds=(), limit=200000, idle=20000):
    """Run until nothing moves for `idle` cycles. feeds: [(engine, [(tag, data), ...])].
    The receive FIFOs are emptied in each cycle. Returns the received words for each engine."""
    got = {e.name: [] for e in bus.engines}
    feeds = [(e, list(w)) for e, w in feeds]
    quiet, last = 0, None
    for _ in range(limit):
        for e, w in feeds:
            while w and len(e.tx) < e.fifo:
                t, d = w.pop(0)
                e.send(d, t)
        bus.step()
        for e in bus.engines:
            while e.rx:
                got[e.name].append(e.rx.popleft())
        quiet = quiet + 1 if bus.levels == last else 0
        last = list(bus.levels)
        if quiet > idle:
            return got
    raise AssertionError("the bus did not become idle")


def clean(bus):
    for e in bus.engines:
        assert e.log == [], (e.name, e.log[:4], "cycle", bus.cycle)
        assert not e.overflow
    assert bus.fights == 0
