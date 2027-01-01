import pytest
from janus.asm import assemble, disassemble, AsmError
from janus.isa import time_decode
from util import load

HEAD = "time t = 1us\ntime u = 2us\nline X idle A high pushpull\nline Y idle A high opendrain\n"
FIRST = "A: Y fall at t min t max inf of t0 set t0\n"      # the first event sets t0


@pytest.mark.parametrize("name", ["uart", "uart_parity", "spi_cpha0", "spi_cpha1", "i2c"])
def test_round_trip(name):
    p = load(name)
    q = assemble(disassemble(p.words, p.times))
    assert (q.words, q.times) == (p.words, p.times)


@pytest.mark.parametrize("src,line,msg", [
    ("A: X fall at t min u max inf of t0\nhalt", 5, "impossible window"),
    ("A: X fall at u min t max t of t0\nhalt", 5, "impossible window"),
    ("br X == 1 -> a\na: halt", 5, "only data that was on the bus"),
    ("B: X = low at t min t max t of t0\nhalt", 6, "incorrect owner"),
    ("AB: X rise at t min t max t of t0\nhalt", 5, "open-drain"),
    ("A: X = low at t min t max t of t0", 6, "continues after"),
    ("jmp nowhere", 5, "unknown label"),
    ("A: Z fall at t min t max t of t0", 5, "unknown line"),
    ("A: X fall", 5, "a window is necessary"),
    ("A: X = low at t min t max inf of t0", 5, "not permitted"),
])
def test_errors(src, line, msg):
    with pytest.raises(AsmError, match=msg) as e:
        assemble(HEAD + (FIRST if line == 6 else "") + src)
    assert e.value.line == line


def test_time_range():
    assert time_decode(assemble(HEAD + FIRST + "quiet at t of t0\nhalt", t="17ms").times[1]) == 1020000
    with pytest.raises(AsmError, match="cycles|range|time"):
        assemble(HEAD + FIRST + "quiet at t of t0\nhalt", t="18ms")
