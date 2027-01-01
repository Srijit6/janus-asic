"""Host driver for the Janus register port. `port` gives two coroutines: xfer(bytes) -> bytes, and nothing else.

The same class operates with the cocotb port in test/test.py. A port for the RP2350 on the demo board has the same API.
"""
from .isa import time_encode

A, B, REFEREE = 0, 1, 2
CONTINUE, STOP, JUMP = 0, 1, 2
CAUSES = ["?", "EARLY", "LATE", "MISSING", "STRAY", "VALUE", "CONTEND", "?"]
FAULTS = {"none": 0, "shift": 1, "flip": 2, "missing": 3, "glitch": 4}
CTRL, IRQ, IDENT = 0xC0, 0xC1, 0xC2
ID = 0x4A4E5531


class Janus:
    def __init__(self, port):
        self.port, self.loopback = port, 0

    async def write(self, addr, *words, inc=True):
        await self.port.xfer(bytes([0x40 if inc else 0, addr]) + b"".join(w.to_bytes(4, "big") for w in words))

    async def read(self, addr, n=1, inc=False):
        r = await self.port.xfer(bytes([0xC0 if inc else 0x80, addr, 0]) + bytes(4 * n))
        return [int.from_bytes(r[3 + 4 * i:7 + 4 * i], "big") for i in range(n)]

    async def load(self, program, base=0):
        await self.write(base, *program.words)

    async def setup(self, e, program, role, pins=(0, 1, 2, 3), tol=0, action=CONTINUE, self_check=False, match=0,
                    mask=0, start=0, recover=0):
        b = 0x80 + 0x20 * e
        cfg = role | int(self_check) << 2 | action << 3 | sum(p << 5 + 3 * i for i, p in enumerate(pins)) | tol << 17
        await self.write(b, cfg, *program.times[1:15], start | recover << 7, match | mask << 8)

    async def set_time(self, e, index, cycles):
        await self.write(0x80 + 0x20 * e + index, time_encode(cycles))

    async def fault(self, e, kind, pc=0, count=0, arg=0):
        await self.write(0x91 + 0x20 * e, FAULTS[kind] | pc << 3 | count << 10, arg & 0xFFFF)

    async def send(self, e, *words):
        """words: (tag, data) pairs."""
        await self.write(0x93 + 0x20 * e, *[t << 8 | d for t, d in words], inc=False)

    async def receive(self, e):
        """Read the receive FIFO until it is empty. Returns (source, data) pairs."""
        out = []
        while True:
            w = (await self.read(0x94 + 0x20 * e))[0]
            if not w >> 31:
                return out
            out.append((w >> 8 & 3, w & 0xFF))

    async def log(self, e):
        """Read the violation log. Returns (address, line, cause, time error)."""
        out = []
        while True:
            w = (await self.read(0x95 + 0x20 * e))[0]
            if not w >> 31:
                return out
            err = w & 0xFFFF
            out.append((w >> 16 & 0x7F, w >> 26 & 3, CAUSES[w >> 23 & 7], err - 0x10000 if err & 0x8000 else err))

    async def status(self, e):
        w = (await self.read(0x96 + 0x20 * e))[0]
        return dict(violations=w >> 24, pc=w >> 16 & 0x7F, tx=w >> 12 & 15, rx=w >> 8 & 15, k=w >> 5 & 1, mute=w >> 4 & 1,
                    overflow=w >> 3 & 1, underflow=w >> 2 & 1, state=["HALT", "SETTLE", "RUN", "WAIT"][w & 3])

    async def control(self, start=0, stop=0, loopback=None, trigger=0):
        """start, stop, and trigger are masks: 1 = engine 0, 2 = engine 1."""
        if loopback is not None:
            self.loopback = int(loopback)
        await self.write(CTRL, start | stop << 2 | self.loopback << 4 | trigger << 5)
