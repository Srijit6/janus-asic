"""Random valid programs run with zero violations, and one fault gives the exact log record (model).

Number of programs: JANUS_SEEDS (default 300). First seed: JANUS_SEED0.
"""
import os
import random
import pytest
from janus.asm import assemble
from janus.model import Engine, Bus, Fault, A, B, REF

N, SEED0 = int(os.environ.get("JANUS_SEEDS", 300)), int(os.environ.get("JANUS_SEED0", 0))
CHUNKS = 10


def generate(rng):
    """Return (source, faults). Each fault is (instruction address, owner, owner holds the line, drive, min, max)."""
    od = [rng.random() < 0.5 for _ in range(4)]
    owner = [rng.choice("AB") for _ in range(4)]
    level = [1 if o else rng.randint(0, 1) for o in od]
    holder = [None if o else owner[l] for l, o in enumerate(od)]
    head = [f"line L{l} idle {owner[l]} {['low', 'high'][level[l]]} {'opendrain' if od[l] else 'pushpull'}"
            for l in range(4)]
    w = rng.randint(20, 60)                         # level windows close here
    lat = w + 24
    times = {"lmin": rng.randint(0, 8), "lat_": rng.randint(12, w), "lmax": w}
    for i in range(3):
        a = lat + rng.randint(40, 120)
        times[f"at{i}"], times[f"mn{i}"], times[f"mx{i}"] = a, a - rng.randint(0, 30), a + rng.randint(0, 30)
    body, faults, pc, anchor = [], [], 1, 0
    for _ in range(rng.randint(3, 12)):
        known = [l for l in range(4) if level[l] is not None]
        if not known:
            break
        l = rng.choice(known)
        o = rng.choice(["A", "B", "AB"]) if od[l] else owner[l]
        k, new = rng.randrange(3), 1 - level[l]
        nxt = 1 - anchor
        first = not faults and pc == 1
        mx = "inf" if first or rng.random() < 0.2 else f"mx{k}"
        body.append(f"{o}: L{l} {['fall', 'rise'][new]} at at{k} min mn{k} max {mx} of t{anchor} set t{nxt}")
        faults.append((pc, o, not od[l] or new == 0 or holder[l] == o, times[f"at{k}"], times[f"mn{k}"],
                       None if mx == "inf" else times[mx], first))
        pc, anchor, level[l] = pc + 1, nxt, new
        holder[l] = o if od[l] else holder[l]
        others = [x for x in range(4) if x != l]
        for x in rng.sample(others, rng.randint(0, 3)):
            o = rng.choice("AB") if od[x] else owner[x]
            v = rng.choice(["low", "high", "data", "data", "~data"])
            body.append(f"{o}: L{x} = {v} at lat_ min lmin max lmax of t{anchor}")
            level[x] = {"low": 0, "high": 1}.get(v)
            if od[x]:
                holder[x] = o
            pc += 1
        if rng.random() < 0.4:
            body.append(f"end {rng.choice('AB')}")
            pc += 1
    order = f"order {rng.choice(['msb', 'lsb'])}"
    return "\n".join([f"time {k} = {v} cycles" for k, v in times.items()] + head + [order] + body + ["halt"]), faults


def simulate(p, rng_data, fault=None, side=None):
    es = [Engine(p.words, p.times, role=r, name=r, fault=fault if r == side else None, fifo=64) for r in (A, B, REF)]
    bus = Bus(es)
    for e in es[:2]:
        for d in rng_data[e.name]:
            e.send(d)
    while any(e.state != "HALT" for e in es) and bus.cycle < 8000:
        bus.step()
    return es, bus


@pytest.mark.parametrize("chunk", range(CHUNKS))
def test_random_programs(chunk):
    detected = 0
    for seed in range(SEED0 + chunk, SEED0 + N, CHUNKS):
        rng = random.Random(seed)
        src, faults = generate(rng)
        p = assemble(src, grace="200 cycles")
        data = {s: [rng.randrange(256) for _ in range(16)] for s in "AB"}
        es, bus = simulate(p, data)
        assert all(e.state == "HALT" and e.log == [] for e in es), (seed, [e.log[:2] for e in es], src)
        assert bus.fights == 0, seed
        assert [x for x in es[2].rx if x[0] == 1] == list(es[0].rx), seed
        assert [x for x in es[2].rx if x[0] == 0] == list(es[1].rx), seed
        # One fault out of the limits: the first record must be exact in the other role and the referee.
        late = [f for f in faults if f[5] is not None and f[1] != "AB" and f[2]]
        early = [f for f in faults if f[1] != "AB" and f[2] and not f[6]]
        kind = rng.choice([k for k, v in (("LATE", late), ("EARLY", early)) if v] or [None])
        if kind is None:
            continue
        pc, o, _, at, mn, mx, _ = rng.choice(late if kind == "LATE" else early)
        err = rng.randint(1, 150) if kind == "LATE" else -rng.randint(1, 15)
        arg = mx + err - at if kind == "LATE" else mn + err - at
        es, bus = simulate(p, data, Fault("shift", pc, 0, arg), o)
        for e in (es[1] if o == "A" else es[0], es[2]):
            assert e.log and (e.log[0][0], e.log[0][2], e.log[0][3]) == (pc, kind, err), \
                (seed, e.name, e.log[:3], (pc, kind, err), src)
        detected += 1
    assert detected > 0
