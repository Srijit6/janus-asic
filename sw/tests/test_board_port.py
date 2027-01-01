"""The port for the demo board against a small model of an SPI mode 0 device. There is no hardware test."""
import asyncio
from janus.host import Janus, IDENT, ID
from janus.rp2350 import CS, MOSI, SCK, Port


class Device:
    """Answers each read with `word`. It samples MOSI at a rise of SCK, and changes MISO at a fall."""

    def __init__(self, word):
        self.word, self.old, self.bits, self.frames = word, CS, [], []
        self.ui_in, self.uo_out = self, type("Out", (), {"value": 0})()

    value = property(lambda self: self.old)

    @value.setter
    def value(self, v):
        if v & CS and not self.old & CS:
            self.frames.append(bytes(int("".join(map(str, self.bits[i:i + 8])), 2) for i in range(0, len(self.bits), 8)))
            self.bits = []
        if not v & CS and v & SCK and not self.old & SCK:
            assert v & MOSI == self.old & MOSI, "MOSI must not change together with the rise of SCK"
            self.bits.append(int(bool(v & MOSI)))
        elif not v & CS and self.old & SCK and not v & SCK:
            n = len(self.bits) - 24
            self.uo_out.value = self.word >> 31 - n & 1 if 0 <= n < 32 else 0
        self.old = v


def test_port_reads_and_writes():
    d = Device(ID)
    chip = Janus(Port(d))
    assert asyncio.run(chip.read(IDENT)) == [ID]
    asyncio.run(chip.write(0x12, 0xDEADBEEF))
    assert d.frames[0][:2] == bytes([0x80, IDENT]) and len(d.frames[0]) == 7
    assert d.frames[1] == bytes([0x40, 0x12, 0xDE, 0xAD, 0xBE, 0xEF])
