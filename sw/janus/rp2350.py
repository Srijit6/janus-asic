"""Port of the host driver for the RP2350 of the Tiny Tapeout demo board (MicroPython, with the ttboard SDK).

NOT tested on hardware: there is no chip yet. It has the same API as the port of the simulator. Example, on the board:

    import asyncio
    from ttboard.demoboard import DemoBoard
    from janus.rp2350 import Port, wait
    from janus.host import Janus
    chip = Janus(Port(DemoBoard.get()))
    print(asyncio.run(chip.read(0xC2)))         # 0x4A4E5531

Assemble the programs on a computer, because asm.py needs the full Python language. Then copy `words`, `times`, `names`.
"""
import time

CS, SCK, MOSI = 1, 2, 4
CLOCK = 60_000_000


class Port:
    """Host SPI mode 0 with software control of the pins. This is much slower than the limit of clk / 8."""

    def __init__(self, tt):
        self.tt = tt
        tt.ui_in.value = CS

    async def xfer(self, data):
        ui, uo, out = self.tt.ui_in, self.tt.uo_out, bytearray()
        ui.value = 0
        for byte in data:
            r = 0
            for i in range(7, -1, -1):
                d = MOSI if byte >> i & 1 else 0
                ui.value = d
                r = r << 1 | (int(uo.value) & 1)
                ui.value = d | SCK
            ui.value = 0
            out.append(r)
        ui.value = CS
        return bytes(out)


async def wait(cycles):
    time.sleep_us(cycles * 1_000_000 // CLOCK + 1)
