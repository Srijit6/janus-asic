#!/usr/bin/env python3
"""Write docs/images/architecture.svg, and architecture.png if `resvg_py` is installed.

Edit this file, not the SVG, to change Figure 1 of the README. All positions are in millimeters."""
import pathlib

OUT = pathlib.Path(__file__).resolve().parents[1] / "docs" / "images"
RED, PINK = "#e0384f", "#ffe0e5"
SANS, MONO = "'Liberation Sans',Arial,sans-serif", "'Liberation Mono','DejaVu Sans Mono',monospace"
o = []


def text(x, y, s, size=2.47, bold=False, italic=False, anchor="middle", fill="#000000", rot=None, font=SANS):
    s = s.replace("&", "&amp;").replace("<", "&lt;")
    r = f' transform="rotate({rot} {x} {y})"' if rot else ""
    o.append(f'<text x="{x}" y="{y}"{r} style="font-family:{font};font-size:{size}px;font-weight:{"bold" if bold else "normal"};'
             f'font-style:{"italic" if italic else "normal"};text-anchor:{anchor};fill:{fill}">{s}</text>')


def rect(x0, y0, x1, y1, fill="#ffffff", rx=1.0, dash=False, sw=0.5):
    d = ";stroke-dasharray:0.5,0.5" if dash else ""
    o.append(f'<rect x="{x0}" y="{y0}" width="{round(x1-x0, 3)}" height="{round(y1-y0, 3)}" rx="{rx}" '
             f'style="fill:{fill};stroke:#000000;stroke-width:{sw}{d}"/>')


def region(x0, y0, x1, y1, title, sub):
    rect(x0, y0, x1, y1, PINK, 0)
    text((x0 + x1) / 2, 41, title, 5.2, bold=True)
    text((x0 + x1) / 2, 45.5, sub)


def box(x0, y0, x1, y1, title, *subs, size=4.3, optional=False):
    """A block with a title and small lines, centered vertically. Red and dashed if it is optional."""
    rect(x0, y0, x1, y1, RED if optional else "#ffffff", dash=optional)
    ink, c = "#ffffff" if optional else "#000000", (x0 + x1) / 2
    y = (y0 + y1) / 2 - (len(subs) * 3.0) / 2 + size * 0.33
    text(c, y, title, size, fill=ink)
    for i, s in enumerate(subs):
        text(c, y + 3.6 + 3.0 * i, s, fill=ink)


def head(x, y, d):
    """An arrow head with its point at (x, y). d: r, l, u, or d."""
    a, b = 2.6458, 1.3229
    pts = {"r": [(-a, -b), (-a, b), (-b, b), (0, 0), (-b, -b)], "l": [(a, -b), (a, b), (b, b), (0, 0), (b, -b)],
           "d": [(-b, -a), (b, -a), (b, -b), (0, 0), (-b, -b)], "u": [(-b, a), (b, a), (b, b), (0, 0), (-b, b)]}[d]
    p = " L ".join(f"{round(x+i, 3)},{round(y+j, 3)}" for i, j in pts)
    o.append(f'<path d="M {p} Z" style="fill:#ffffff;stroke:#000000;stroke-width:0.2646"/>')


def direction(a, b):
    return ("r" if b[0] > a[0] else "l") if a[1] == b[1] else ("d" if b[1] > a[1] else "u")


def wire(*pts, both=False, end=True):
    o.append('<path d="M ' + " L ".join(f"{x},{y}" for x, y in pts) + '" style="fill:none;stroke:#000000;stroke-width:0.2646"/>')
    if end:
        head(*pts[-1], direction(pts[-2], pts[-1]))
    if both:
        head(*pts[0], direction(pts[1], pts[0]))


def cells(x, y, n, w, h, pitch):
    for i in range(n):
        rect(round(x + i * pitch, 3), y, round(x + i * pitch + w, 3), y + h, rx=0, sw=0.2)


# Background, title, and legend
o.append(f'<rect x="0.75" y="0.75" width="278.5" height="190.5" rx="2.9" style="fill:url(#bg);stroke:#a21f4f;stroke-width:1"/>')
text(4.5, 12.5, "Janus Protocol Emulator", 9.88, bold=True, anchor="start", fill="#ffffff")
text(4.8, 19, "tt_um_srijit6_janus · programs are timed contracts · 60 MHz", 3.2, anchor="start", fill="#ffffff")

region(24, 34, 82, 176, "Host Port", "loads, starts, and reads the engines")
region(88, 34, 146, 144, "Instruction Issue", "engine 0 · at most one instruction per cycle")
region(152, 34, 256, 144, "Window Check & Line Drive", "engine 0 · every cycle")
rect(88, 150, 256, 176, PINK, 0)

rect(100, 17, 256, 29, PINK, 1.9)
text(178, 24.6, "Program Memory  (128 words × 32 bit latches, 1 read port per engine)", 4.5)
for x, name in ((5, "Host Controller (SPI)"), (262, "Protocol Pins  uio[7:0]")):
    rect(x, 34, x + 13, 176)
    text(x + 4.4, 105, name, 6.35, rot=90)

# Host port
box(36, 51, 76, 65, "SPI Host Port", "janus_spi.v · mode 0", "SCK at most clk / 8")
wire((18, 58), (36, 58), both=True)
text(25, 56.2, "SPI", anchor="start")
box(36, 72, 76, 86, "Host Registers", "role · tolerance · pin map", "fault · start and recovery address")
for y, name in ((94, "TX"), (108, "RX")):
    rect(36, y, 76, y + 10)
    text(40.5, y + 6.1, name, 2.82)
    cells(45.5, y + 2, 8, 2.8, 6, 3.6)
text(56, 92.6, "janus_fifo.v · 8 words × 10 bit (tag or source + data)", 2.2)
rect(36, 126, 76, 150)
text(56, 131.5, "Violation Log", 4.3)
cells(41.8, 134, 4, 6.2, 5, 7.4)
text(56, 142.6, "4 records: event address · line")
text(56, 145.6, "cause · time error in cycles")
box(36, 157, 76, 171, "Status Outputs", "interrupt · violated · running", "trigger out: uo[7:1]")
wire((56, 150), (56, 157))
wire((36, 164), (18, 164))
wire((41, 65), (41, 68.5), (30, 68.5), (30, 138), end=False)
wire((30, 79), (36, 79))
wire((30, 99), (36, 99))
wire((36, 113), (30, 113))
wire((36, 138), (30, 138))
wire((76, 54), (79, 54), (79, 23), (100, 23))
text(81, 26, "load program", anchor="start")

# Issue
box(96, 52, 140, 68, "Fetch & Decode", "program counter · 2 loop counters", "branches use only data from the bus")
box(96, 75, 140, 89, "Anchor Timers", "t0 · t1 · t2, 20 bit each", "time table T1 to T14")
box(96, 95, 140, 107, "Value Unit", "data bit · parity · ack · choice tag")
box(96, 113, 140, 124, "Fault Unit", "shift · flip · missing · glitch", optional=True)
box(96, 130, 140, 141, "Capture", "SA · SB · K")
wire((102, 29), (102, 32), (91.5, 32), (91.5, 60), (96, 60))
text(92.3, 50, "ir", anchor="start")
wire((140, 56), (143, 56), (143, 29))
text(142.2, 50, "pc", anchor="end")
wire((76, 79), (96, 79))
wire((76, 99), (96, 99))
wire((96, 135), (85, 135), (85, 113), (76, 113))

# Check and drive
rect(158, 52, 206, 92)
text(182, 58.5, "4 Window Slots", 4.3)
text(182, 62.3, "owner · value · at · min · max")
for i, (a, b, at) in enumerate(((172, 186, 179), (178, 198, 184), (170, 180, 176), (184, 201, 195))):
    y = 68.5 + 5.6 * i
    text(162.3, y + 0.9, f"line {i}", 2.3)
    o.append(f'<path d="M 167,{y} H 203" style="stroke:#9aa3b2;stroke-width:0.25"/>')
    o.append(f'<rect x="{a}" y="{y-1.5}" width="{b-a}" height="3" style="fill:{PINK};stroke:{RED};stroke-width:0.3"/>')
    o.append(f'<path d="M {at},{y-2.1} V {y+2.1}" style="stroke:{RED};stroke-width:0.6"/>')
text(182, 90.5, "box: contract window min to max · bar: drive time at", 1.95)
rect(214, 52, 250, 92)
text(232, 58.5, "Window Checker", 4.0)
text(232, 62.5, "pin time against")
text(232, 65.5, "min - TOL and max + TOL")
for i, s in enumerate(("EARLY", "LATE", "MISSING", "STRAY", "VALUE", "CONTEND")):
    text(223.5 if i % 2 == 0 else 240.5, 73 + 5 * (i // 2), s, 2.82, font=MONO)
box(158, 99, 206, 112, "Line Drivers", "own events only, at time 'at'", "push-pull or open-drain")
box(158, 122, 206, 138, "Edge Detector", "2-flip-flop synchronizers", "holds an early change for 7 cycles")
box(220, 99, 250, 138, "Pin Map", "4 lines to any", "of 8 pins", "", "loopback for", "the self-test")
wire((140, 60), (158, 60))
text(147, 58.6, "arm", anchor="start")
wire((140, 82), (158, 82))
text(146.7, 80.6, "time", anchor="start")
wire((140, 101), (149, 101), (149, 88), (158, 88))
wire((140, 118.5), (154, 118.5), (154, 105.5), (158, 105.5))
wire((158, 135), (140, 135))
text(149, 133.6, "bits")
wire((206, 72), (214, 72))
wire((182, 92), (182, 99))
wire((206, 105.5), (220, 105.5))
wire((220, 131), (206, 131))
wire((206, 126), (210, 126), (210, 87), (214, 87))
text(210.8, 118, "edge", anchor="start")
wire((250, 118.5), (262, 118.5), both=True)
wire((250, 80), (254.3, 80), (254.3, 147), (76, 147))
text(178, 146.3, "violation record", 2.1)

# Engine 1
box(94, 154, 250, 172, "Engine 1  (the same RTL, with its own registers, FIFOs, slots, and log)",
    "reads the same program memory, so one copy of a program runs as side A and side B",
    "in loopback, the two engines see only each other, and the pins are released", size=4.23)
wire((250, 163), (262, 163), both=True)

rect(24, 180.5, 30.5, 187, RED, 0, dash=True)
text(33.5, 185.4, "Fault injection: off in normal operation", 4.23, italic=True, anchor="start", fill="#ffffff")
text(275, 186, "shortest reaction: 5 cycles (83 ns), edge at a pin to the next driven edge", 2.82, anchor="end")

svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="280mm" height="192mm" viewBox="0 0 280 192" version="1.1">\n'
       '<title>Janus architecture</title>\n<defs><linearGradient id="bg" x1="0" y1="0" x2="1" y2="0"><stop offset="0" '
       'stop-color="#e0384f"/><stop offset="1" stop-color="#ffffff"/></linearGradient></defs>\n'
       '<rect x="0" y="0" width="280" height="192" fill="#ffffff"/>\n' + "\n".join(o) + "\n</svg>\n")
OUT.mkdir(exist_ok=True)
(OUT / "architecture.svg").write_text(svg)
try:
    import resvg_py
    big = svg.replace('width="280mm" height="192mm"', 'width="2240" height="1536"')
    (OUT / "architecture.png").write_bytes(bytes(resvg_py.svg_to_bytes(svg_string=big)))
except ImportError:
    print("resvg_py is not installed: wrote the SVG only")
