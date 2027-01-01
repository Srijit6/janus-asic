"""Margin sweeps with the loopback self-test: one program, engine 0 has the role A and engine 1 has the role B.

The functions use the host driver only. `wait(cycles)` is a coroutine that waits for chip clock cycles. Thus the same code
operates in the simulator (test/sweep) and on a board (rp2350.py).
"""
from . import host as H
from .isa import ALT, EDGE, LEVEL, OWN_A, T_INF, decode, time_decode

PASS, WARN, FAIL = 0, 1, 2      # data correct and no violation; data correct with a violation; data not correct


class SelfTest:
    def __init__(self, chip, wait, program, a, b, expect, cycles, match=0, mask=0):
        self.chip, self.wait, self.p, self.a, self.b = chip, wait, program, a, b
        self.expect, self.cycles, self.match, self.mask = expect, cycles, match, mask

    async def setup(self, tol=0):
        c = self.chip
        await c.control(stop=3, loopback=True)
        await c.load(self.p)
        await c.setup(0, self.p, H.A)
        await c.setup(1, self.p, H.B, tol=tol, match=self.match, mask=self.mask)
        await c.fault(0, "none")
        await c.fault(1, "none")

    async def run(self):
        """One measurement. Returns (result, violation log of B)."""
        c = self.chip
        await c.control(stop=3)                     # this also empties the FIFOs and the logs
        for e, words in ((0, self.a), (1, self.b)):
            if words:
                await c.send(e, *words)
        await c.control(start=3)
        await self.wait(self.cycles)
        rx, log = [await c.receive(0), await c.receive(1)], await c.log(1)
        return (FAIL if rx != self.expect else WARN if log else PASS), log


async def bit_rate(test, time, cycles, tols):
    """Change the bit time of the sender only. Returns rows of (tolerance, cycles, result)."""
    out = []
    for tol in tols:
        await test.setup(tol)
        for n in cycles:
            await test.chip.set_time(0, test.p.names[time], n)
            out.append((tol, n, (await test.run())[0]))
    return out


def events(p):
    """The events of A with a time window: (address, line, at, min, max), in cycles. max is None if there is no limit.
    The first event of the program is not in the list: it has no earlier edge as a reference."""
    t = [time_decode(x) for x in p.times]
    out = []
    for pc, w in enumerate(p.words[2:], 2):
        d = decode(w)
        if d["op"] in (EDGE, LEVEL, ALT) and d["owner"] == OWN_A and not d.get("quiet"):
            out.append((pc, d["line"], t[d["at"]], t[d["min"]], None if d["max"] == T_INF else t[d["max"]]))
    return out


async def edge_margin(test, pc, at, limit, count=0):
    """Move one edge of A with the shift fault. Returns the first and the last drive time that B accepts, in cycles.

    `count` selects the occurrence. An alternative of a choice also counts when the tag selects a different one.
    The search starts at the programmed time and stops at 0 and at `limit`. It is a linear search, because a binary search
    would hide a hole in the range."""
    ends = []
    for step, stop in ((-1, 0), (1, limit)):
        x = at
        while x != stop:
            await test.chip.fault(0, "shift", pc, count, x + step - at)
            if (await test.run())[0] != PASS:
                break
            x += step
        ends.append(x)
    await test.chip.fault(0, "none")
    return ends
