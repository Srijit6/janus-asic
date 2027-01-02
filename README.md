<div align="center">

# Janus

### One program. Both sides of the conversation.

Janus is a protocol emulator chip whose programs are timed contracts: one binary runs as the controller, the device,
a referee that drives nothing, or a faulty partner.

Jane Street protocol emulator ASIC competition. 130 nm. 60 MHz. Every edge accounted for.

![gds](../../actions/workflows/gds.yaml/badge.svg?branch=main) ![test](../../actions/workflows/test.yaml/badge.svg?branch=main) ![docs](../../actions/workflows/docs.yaml/badge.svg?branch=main)

[Instruction set](docs/ISA.md) · [Datasheet](docs/info.md) · [Verification](docs/VERIFICATION.md) · [Status](docs/STATUS.md) · [Decisions](docs/DECISIONS.md) · [Area and timing](docs/PPA.md)

</div>

---

## Same program. Four roles.

![Four waveform panels of one SPI transfer, from the same program. As A, the engine drives CS, SCK and MOSI. As B, it drives only MISO. As the referee, it drives nothing. As the saboteur, it drives the lines of A with one clock edge too early, and B and the referee both record EARLY with the time error.](docs/images/roles.svg)

You describe what two sides agreed to do: **who** moves a line, **what** it says, and **when** it may happen. One register
picks the part Janus plays.

| | |
|---|---|
| **A** | Plays one side. Checks the other. |
| **B** | Plays the other side. Checks the first. |
| **Referee** | Drives nothing. Checks everything. |
| **Saboteur** | Plays a side, with one fault you choose: a shifted edge, a flipped bit, a missing edge, or a glitch. |

Here is the whole loop of a UART.

```
idle: A: TX fall          at bit min lo max inf of t0 set t0 wait tx
cell: A: TX = data        at bit min lo max hi  of t0 set t0
      loop c0, 8 -> cell
      A: TX = high        at bit min lo max hi  of t0 set t0   ; stop bit
      end A
      jmp idle
```

The transmitter is also the receiver. And the timing checker. They can't disagree, because they are the same program.

## A chip that tests itself.

Two engines. One copy of the program. Connect them inside the chip, and Janus holds a conversation with itself.

UART, SPI in all four modes, and I²C all pass this loopback test with no violation, and no pin moves. Then ask one engine to
send a bit 15 cycles early. The other answers with the exact event, and the exact error:

```
(2, 0, 'EARLY', -5)          event 2, line 0, 5 cycles outside its window
```

*Simulated, on the chip design through its host port: [`test/test.py`](test/test.py).*

## New protocols. Same hardware.

We froze the chip first. Then we wrote five protocols it had never seen.

| | Program | What is hard about it |
|---|---|---|
| **WS2812** | [13 words](programs/ws2812.jan) | The data is the width of a pulse. |
| **Manchester code** | [8 words](programs/manchester.jan) | The data is the direction of an edge, and the edge is also the clock. |
| **PS/2** | [16 words](programs/ps2.jan) | The device makes the clock, and the host can stop it. |
| **1-Wire** | [36 words](programs/onewire.jan) | One wire for everything. And silence is also an answer. |
| **SWD** | [49 words](programs/swd.jan) | Both sides drive the same wire, in turns. |

The memory holds 128 words. Nothing in the chip changed, and you can check that yourself:

```sh
git diff rtl-freeze -- src sw/janus      # prints nothing
```

Each program plays both sides on the chip design, with no violation. For four of them, the open-source decoder
[sigrok](https://sigrok.org) reads the right data from the pins. It has no Manchester decoder, so we wrote our own.
*Simulated. [What we tested, and the limits.](docs/VERIFICATION.md#4-protocols-that-we-wrote-after-the-rtl-freeze)*

## Know your margin.

Times live in a table, not in the program. So Janus can sweep them, and show you where a link stops working.

![Pass and fail plot of a UART link. Horizontal: error of the bit time of the sender, from minus 10 to plus 10 percent. Vertical: tolerance of the receiver, from 0 to 40 cycles. The pass region grows with the tolerance. Around it, the data is still correct, but a violation is recorded.](docs/images/margin_uart.svg)

The yellow cells are the point. The data is still right, and Janus already tells you that the timing isn't.

![Range of drive times that the other side accepts, for each event that the controller drives in SPI mode 0. Each measured range starts and ends at the limits in the program.](docs/images/margin_spi.svg)

Every measured limit lands exactly on the limit written in the program. *Simulated, on the chip design in loopback.*

## Inside.

![Block diagram of Janus. A host controller connects by SPI to the host port region: an SPI host port, host registers, an 8-word transmit FIFO and an 8-word receive FIFO, a violation log with 4 records, and status outputs. The host also loads a program memory of 128 words of 32 bits. Instruction issue, at most one instruction per cycle: fetch and decode reads the program memory and arms window slots; anchor timers, a value unit, a fault unit, and capture registers. Window check and line drive, every cycle: four window slots supply a window checker and line drivers; a pin map connects four lines to eight protocol pins; an edge detector with synchronizers supplies the checker and the capture registers; violation records go to the log. Engine 1 is a second copy with its own registers, FIFOs, slots and log.](docs/images/architecture.svg)

| | |
|---|---|
| Process | IHP SG13CMOS5L, 130 nm, through Tiny Tapeout |
| Size | 8x4 tiles |
| Clock | 60 MHz |
| Engines | Two, each in any role |
| Program memory | 128 words of 32 bits, shared |
| Lines | 4 per engine, push-pull or open-drain, on any of 8 pins |
| Timers | Three per engine, 20 bits each |
| Fastest reaction | 5 cycles, or 83 ns at 60 MHz |
| Host port | SPI, with 8-word transmit and receive FIFOs per engine |
| Layout | 65 % full, 2.65 m of wire, no design rule errors |
| Timing margin | 0.41 ns of 16.66 ns at the slowest corner (1.08 V, 125 °C) |

![The finished layout of the chip, seen from above. The regular pattern at the lower right is the program memory.](docs/images/layout.jpg)

The layout, from the Tiny Tapeout tools. The pattern at the lower right is the program memory.
[How it got there.](docs/PPA.md)

## Tested from every side.

One AI system wrote both the model and the chip design. So agreement between them isn't enough. We looked for evidence that
comes from somewhere else.

| | |
|---|---|
| **41 proofs** | Eight properties, for every program, not just the ones we tried. A referee never drives a line. A change outside its window is always recorded. |
| **10,000 random programs** | Both sides and the referee agreed on every one. |
| **Every cycle, compared** | The chip design matches the reference model in each clock cycle of 1,600 random runs. |
| **18 waveforms, decoded by sigrok** | Seven protocols, read by software that we didn't write. |
| **Three outside bus libraries** | UART, SPI and I²C, in both directions. |
| **37 planted defects** | We broke the design on purpose, 37 times. The tests caught all 37. |
| **The real netlist** | The chip tests also run on the gates of the finished layout. |

Everything here is simulated, proved, or reported by the layout tools. There is no silicon yet.
[How we checked it, and what we didn't.](docs/VERIFICATION.md)

## Try it.

All you need is Python 3.12. This runs one program in three roles, with one edge moved on purpose.

```sh
python3 - <<'PY'                         # one binary, three roles, one early edge
import sys; sys.path.insert(0, "sw")
from janus.asm import assemble
from janus.model import Engine, Bus, Fault, A, B, REF
p = assemble(open("programs/uart.jan").read())
early = Fault(pc=2, count=3, kind="shift", arg=-150)        # A sends data bit 3 150 cycles early
a, b, ref = [Engine(p.words, p.times, role=r, name=r, fault=early if r == A else None) for r in (A, B, REF)]
bus = Bus([a, b, ref])
a.send(0x55)
bus.step(6000)
for e in (b, ref):
    print(e.name, "received", [hex(d) for _, d in e.rx], "log", e.log)
PY
```

Run everything, or make every plot, with one command each.

```sh
pip install -r test/requirements.txt     # and Icarus Verilog
tools/check.sh                           # all tests. It tells you which ones need a tool that you don't have
tools/plots.py --measure                 # all plots, measured again. Needs matplotlib
```

[`sw/janus/host.py`](sw/janus/host.py) drives the chip, in the simulator today and on the demo board's RP2350 later. That board
port is written, but has never met hardware.

## The idea has a name.

Computer scientists call a two-sided protocol description a *session type*: one type for one side, its dual for the other
([Honda, 1993](https://doi.org/10.1007/3-540-57208-2_35)). Later work added clocks, for many parties
([Bocchi, Yang and Yoshida, 2014](https://doi.org/10.1007/978-3-662-44584-6_29)) and for two
([Bartoletti and others, 2015](https://doi.org/10.1007/978-3-319-19195-9_11)). A Janus program is that idea in hardware: a
contract between two sides with time limits, where the role register picks the side. We use the idea, not the theory. Janus has
no type system, and we claim no theorem from those papers.

## What it doesn't do.

- 10 Mbit/s Ethernet is out of reach. It needs edges closer together than Janus can make them.
- There is no hardware for CRC or bit stuffing.
- The log holds the first 4 violations until you read them. A counter tracks up to 255.
- A wrong data bit at the right time is not a violation. Only constants and parity are checked.
- The proofs don't cover the timing of choices. Simulation does.

## Made with AI. Openly.

Claude Code wrote the model, the design, the tests and the documents. Two other AI agents reviewed the design, and found real
defects. A person supplied the idea, the four roles and the plan, and approved the instruction set.
[Read more.](docs/AI_USE.md)

## Find your way around.

| | |
|---|---|
| [`src/`](src) | The chip |
| [`programs/`](programs) | The protocols |
| [`sw/janus/`](sw/janus) | Assembler, checker, reference model, host driver and margin sweep |
| [`sw/tests/`](sw/tests), [`test/`](test) | The tests |
| [`formal/`](formal) | The proofs |
| [`docs/`](docs) | The details |

---

<div align="center">

Apache-2.0. See [LICENSE](LICENSE).

</div>
