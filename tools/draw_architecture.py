#!/usr/bin/env python3
"""Write docs/images/architecture.svg, and architecture.png if `resvg_py` is installed.

Edit this file, not the SVG, to change Figure 1 of the README."""
import pathlib

OUT = pathlib.Path(__file__).resolve().parents[1] / "docs" / "images"
INK, BLUE, RED, GREY = "#1f2933", "#1d5fa8", "#c0392b", "#6b7785"
o = []


def text(x, y, s, size=15, weight="normal", fill=INK, anchor="middle"):
    s = s.replace("&", "&amp;").replace("<", "&lt;")
    o.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{fill}" text-anchor="{anchor}">{s}</text>')


def region(x0, y0, x1, y1, title, fill):
    o.append(f'<rect x="{x0}" y="{y0}" width="{x1-x0}" height="{y1-y0}" rx="10" fill="{fill}" stroke="#c5ced8"/>')
    text((x0 + x1) / 2, y0 + 26, title, 16, "bold", BLUE)


def box(x0, y0, x1, y1, title, *lines, red=False):
    dash = f'stroke="{RED}" stroke-dasharray="7 4"' if red else f'stroke="{INK}"'
    o.append(f'<rect x="{x0}" y="{y0}" width="{x1-x0}" height="{y1-y0}" rx="5" fill="#ffffff" stroke-width="1.6" {dash}/>')
    n, c = len(lines), (x0 + x1) / 2
    y = (y0 + y1) / 2 - n * 9.5 + 5
    text(c, y, title, 16, "bold", RED if red else INK)
    for i, s in enumerate(lines):
        text(c, y + 20 + 19 * i, s, 13.5)


def wire(*pts, red=False, both=False):
    c = RED if red else INK
    d = ' stroke-dasharray="7 4"' if red else ""
    m = "r" if red else "k"
    s = f' marker-start="url(#{m})"' if both else ""
    p = " ".join(f"{x},{y}" for x, y in pts)
    o.append(f'<polyline points="{p}" fill="none" stroke="{c}" stroke-width="1.8"{d} marker-end="url(#{m})"{s}/>')


region(20, 60, 410, 800, "HOST SIDE", "#f3f6fa")
region(430, 60, 830, 690, "ENGINE 0: ISSUE", "#eef5ee")
region(850, 60, 1290, 690, "ENGINE 0: CHECK AND DRIVE, EACH CYCLE", "#fdf6ea")
region(1310, 60, 1620, 800, "PINS", "#f3f6fa")
text(820, 36, "Janus: tt_um_srijit6_janus, one clock domain, 60 MHz", 20, "bold")

box(40, 110, 390, 200, "SPI host port", "mode 0, SCK at most clk / 8", "ui[2:0], uo[0]")
box(80, 250, 390, 330, "Host registers", "role, tolerance, pin map, fault,", "start and recovery address")
box(80, 380, 390, 480, "Program memory", "128 words of 32 bits, latches", "one read port for each engine")
box(80, 530, 390, 610, "Transmit and receive FIFOs", "8 words of 10 bits each")
box(80, 655, 390, 750, "Violation log", "4 records: event address, line,", "cause, time error in cycles")
wire((58, 200), (58, 290), (80, 290))
wire((58, 200), (58, 430), (80, 430))
wire((58, 200), (58, 570), (80, 570), both=True)
wire((58, 200), (58, 702), (80, 702), both=True)

box(460, 110, 800, 210, "Fetch and decode", "program counter, 2 loop counters,", "branch on captured bits only")
box(460, 250, 800, 330, "Anchor timers t0, t1, t2", "20 bits each; time table T1 to T14")
box(460, 370, 800, 460, "Value unit", "data bit, parity, acknowledge,", "choice tag")
box(460, 500, 800, 575, "Fault unit (SABOTEUR)", "shift, flip, missing, glitch", red=True)
box(460, 605, 800, 662, "Capture registers", "SA, SB, K")

box(880, 110, 1260, 220, "Four window slots, one for each line", "owner, value, drive time (at),", "contract window (min, max)")
box(880, 270, 1260, 380, "Window checker", "pin time against min - TOL and max + TOL", "EARLY  LATE  MISSING", "STRAY  VALUE  CONTEND")
box(880, 430, 1260, 510, "Edge detector", "holds an early change for 7 cycles")
box(880, 560, 1260, 650, "Line drivers", "drive own events only, at the time 'at'", "push-pull or open-drain")

box(1340, 110, 1600, 200, "Status outputs", "interrupt, violation, running,", "trigger out: uo[7:1]")
box(1340, 430, 1600, 510, "Synchronizers", "2 flip-flops for each line")
box(1340, 560, 1600, 650, "Pin map", "4 lines to any of 8 pins", "loopback for the self-test")
box(1340, 700, 1600, 770, "Protocol pins", "uio[7:0]")

box(430, 715, 1290, 800, "Engine 1: the same RTL with its own registers, FIFOs, slots, and log",
    "It reads the same program memory. It is not in the one-engine build (gate G2); gate G3 connects it.", red=True)

wire((390, 430), (420, 430), (420, 160), (460, 160), both=True)
wire((390, 290), (460, 290))
wire((390, 550), (420, 550), (420, 440), (460, 440))
wire((460, 634), (440, 634), (440, 592), (390, 592))
wire((800, 160), (880, 160))
text(840, 152, "arm", 13, fill=GREY)
wire((800, 310), (880, 310))
text(816, 302, "time", 13, fill=GREY)
wire((800, 400), (840, 400), (840, 200), (880, 200))
wire((800, 538), (840, 538), (840, 590), (880, 590), red=True)
wire((880, 470), (820, 470), (820, 634), (800, 634))
wire((880, 360), (862, 360), (862, 676), (390, 676))
wire((1070, 220), (1070, 270))
wire((1070, 430), (1070, 380))
wire((1260, 165), (1276, 165), (1276, 585), (1260, 585))
wire((1260, 330), (1300, 330), (1300, 155), (1340, 155))
wire((1340, 470), (1260, 470))
wire((1260, 620), (1340, 620))
wire((1470, 560), (1470, 510))
wire((1470, 650), (1470, 700), both=True)
wire((1290, 757), (1324, 757), (1324, 638), (1340, 638), red=True)

text(40, 832, "Solid: in the one-engine build.   Red dashed: optional, or not connected yet.   Each arrow is a data path; "
     "the clock, the reset, and the control signals are not shown.", 14, fill=GREY, anchor="start")

mark = "".join(f'<marker id="{i}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
               f'orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{c}"/></marker>' for i, c in (("k", INK), ("r", RED)))
svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1640 850" width="1640" height="850" '
       'font-family="DejaVu Sans, Arial, sans-serif">' f'<defs>{mark}</defs><rect width="1640" height="850" fill="#ffffff"/>'
       + "\n".join(o) + "</svg>\n")
OUT.mkdir(exist_ok=True)
(OUT / "architecture.svg").write_text(svg)
try:
    import resvg_py
    png = resvg_py.svg_to_bytes(svg_string=svg, width=1640)
    (OUT / "architecture.png").write_bytes(bytes(png))
except ImportError:
    print("resvg_py is not installed: wrote the SVG only")
