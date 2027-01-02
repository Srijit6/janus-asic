#!/usr/bin/env python3
"""Decode the waveforms of test_outside.py with sigrok, and compare the bytes."""
import json
import re
import subprocess
import sys
from pathlib import Path


def sigrok(vcd, decoder, annotations):
    r = subprocess.run(["sigrok-cli", "-I", "vcd", "-i", str(vcd), "-P", decoder, "-A", annotations], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stderr)
    return [x.split(": ", 1)[1] for x in r.stdout.splitlines() if ": " in x]


def uart(vcd, _):
    return [int(x, 16) for x in sigrok(vcd, "uart:rx=tx:baudrate=1000000:format=hex", "uart=rx-data")]


def i2c(vcd, _):
    out = []
    for x in sigrok(vcd, "i2c:scl=scl:sda=sda", "i2c=address-read:address-write:data-read:data-write"):
        m = re.fullmatch(r"(Address|Data) (read|write): ([0-9A-F]+)", x)
        if not m:                       # the separate `Read` and `Write` bit
            continue
        if m[1] == "Address":
            out.append([m[2][0], int(m[3], 16), []])
        else:
            assert out[-1][0] == m[2][0]
            out[-1][2].append(int(m[3], 16))
    return out


def spi(vcd, expect):
    m = expect["mode"]
    d = f"spi:clk=clk:mosi=mosi:miso=miso:cs=cs:cpol={m >> 1}:cpha={m & 1}"
    return dict(mode=m, mosi=[int(x, 16) for x in sigrok(vcd, d, "spi=mosi-data")],
                miso=[int(x, 16) for x in sigrok(vcd, d, "spi=miso-data")])


def ws2812(vcd, _):
    rgb = [int(x.lstrip("#"), 16) for x in sigrok(vcd, "rgb_led_ws281x:din=din", "rgb_led_ws281x=rgb")]
    return [b for v in rgb for b in (v >> 8 & 0xFF, v >> 16, v & 0xFF)]         # the line has the order green, red, blue


def ps2(vcd, _):
    return [int(x.removeprefix("Data: "), 16) for x in sigrok(vcd, "ps2:clk=clk:data=data", "ps2=word:parity-err")]


def onewire(vcd, _):
    out, bits = [], []
    for x in sigrok(vcd, "onewire_link:owr=owr", "onewire_link=bit:reset:presence:warnings"):
        m = re.fullmatch(r"Bit: ([01])", x)
        if m:
            bits.append(int(m[1]))
            if len(bits) == 8:
                out.append(sum(v << n for n, v in enumerate(bits)))
                bits = []
        else:
            out.append(x)
    return out + bits


def swd(vcd, _):
    return sigrok(vcd, "swd:swclk=swclk:swdio=swdio", "swd=read:write:ack:data:parity")


def check(waves):
    good = True
    for f in sorted(Path(waves).glob("*.vcd")):
        expect = json.loads(f.with_suffix(".json").read_text())
        got = {"uart": uart, "i2c": i2c, "spi": spi, "ws2812": ws2812, "ps2": ps2, "onewire": onewire,
               "swd": swd}[f.stem.split("_")[0]](f, expect)
        ok = got == expect
        good &= ok
        print(f"sigrok {f.stem:8} {'pass' if ok else f'FAIL: {got} and not {expect}'}")
    return good


if __name__ == "__main__":
    sys.exit(not check(sys.argv[1]))
