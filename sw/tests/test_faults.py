"""The checkers find faults, and the log gives the event and the time error (model)."""
import pytest
from janus.model import Fault
from util import *


def pc(p, text, name):
    src = (ROOT / "programs" / f"{name}.jan").read_text().splitlines()
    return next(i for i, n in enumerate(p.src) if n and text in src[n - 1])


@pytest.mark.parametrize("arg,cause", [(-130, None), (-131, "EARLY"), (130, None), (131, "STRAY")])
def test_uart_bit_shift(arg, cause):
    """0x01 has an edge at the end of bit 0. The window is 521 - 130 to 521 + 130 cycles."""
    p = load("uart")
    i = pc(p, "cell:", "uart")
    es, bus = trio(p, fault=Fault("shift", i, 1, arg))
    run(bus, [(es[0], [(0, 0x01)])], limit=20000, idle=6000)
    for e in es[1:]:
        if cause is None:
            assert e.log == []
        else:
            assert (e.log[0][0], e.log[0][2], e.log[0][3]) == (i, cause, {"EARLY": -1, "STRAY": 1}[cause])


@pytest.mark.parametrize("by", [-59, -60, -61, -62, -100])
def test_i2c_scl_high_too_short(by):
    """SCL high is driven for 300 cycles; the minimum is 240."""
    p = load("i2c")
    i = pc(p, "0: SCL fall", "i2c")
    es, bus = trio(p, match=0xA0, mask=0xFE, fault=Fault("shift", i, 0, by))
    run(bus, [(es[0], [(0, 0xA0), (0, 0xFF), (1, 0)])])
    for e in es[1:]:
        assert e.log == ([] if by >= -60 else [(i, 0, "EARLY", by + 60)])


def test_parity_flip():
    p = load("uart_parity")
    i = pc(p, "TX = par", "uart_parity")
    es, bus = trio(p, fault=Fault("flip", i))
    run(bus, [(es[0], [(0, 0x31)])], limit=20000, idle=6000)
    assert [x[:3] for x in es[1].log] == [(i, 0, "VALUE")] == [x[:3] for x in es[2].log]


def test_missing_edge_and_glitch():
    p = load("spi_cpha0")
    i = pc(p, "bits:", "spi_cpha0")
    for f in (Fault("missing", i, 2), Fault("glitch", i, 2, 10)):
        es, bus = trio(p, fault=f)
        run(bus, [(es[0], [(0, 0x55), (1, 0)]), (es[1], [(0, 0x0F)])], idle=3000)
        assert es[1].log and es[2].log, f.kind


def test_fault_on_event_of_other_side_does_nothing():
    p = load("spi_cpha0")
    i = pc(p, "B: MISO = data", "spi_cpha0")
    es, bus = trio(p, fault=Fault("shift", i, 0, 500))
    run(bus, [(es[0], [(0, 0x55), (1, 0)]), (es[1], [(0, 0x0F)])], idle=3000)
    clean(bus)
