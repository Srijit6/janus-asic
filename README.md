<div align="center">

# Janus

### One program. Both sides of the conversation.

A protocol emulator chip for the Jane Street ASIC competition.<br>
130 nm. 60 MHz. Every edge accounted for.

![gds](../../actions/workflows/gds.yaml/badge.svg?branch=dev) ![test](../../actions/workflows/test.yaml/badge.svg?branch=dev) ![docs](../../actions/workflows/docs.yaml/badge.svg?branch=dev)

[Instruction set](docs/ISA.md) · [Datasheet](docs/info.md) · [Status](docs/STATUS.md) · [Decisions](docs/DECISIONS.md) · [Area and timing](docs/PPA.md)

</div>

---

## Write it once.

Most protocol tools need one program to send, another to receive, and a third to check them both.

Janus needs one.

You describe what two sides agreed to do: **who** moves a line, **what** it says, and **when** it may happen.
The chip plays whichever part you choose. Here is the whole loop of a UART.

```
idle: A: TX fall          at bit min lo max inf of t0 set t0 wait tx
cell: A: TX = data        at bit min lo max hi  of t0 set t0
      loop c0, 8 -> cell
      A: TX = high        at bit min lo max hi  of t0 set t0   ; stop bit
      end A
      jmp idle
```

The transmitter is also the receiver. And the timing checker. They can't disagree, because they are the same program.

## Four roles. One register.

| | |
|---|---|
| **A** | Plays one side. Checks the other. |
| **B** | Plays the other side. Checks the first. |
| **Referee** | Drives nothing. Checks everything. |
| **Saboteur** | Plays a side, with one fault you choose: a shifted edge, a flipped bit, a missing edge, or a glitch. |

## Precision you can read.

When something goes wrong, Janus doesn't just say so. It tells you which event, on which line, why, and by how many
clock cycles.

```
B received ['0x55'] log [(2, 0, 'EARLY', -20)]
REF received ['0x55'] log [(2, 0, 'EARLY', -20)]
```

One edge, 20 cycles too early. The receiver caught it. So did the referee.

## Small programs. Familiar protocols.

UART, with or without parity. SPI, in all four modes. I²C, with repeated start and clock stretching.

None of them is built into the hardware. Each is a program of 7 to 44 words. And because times live in their own table,
you can change the speed without touching the program.

## Inside.

![Block diagram of Janus. A host controller connects by SPI to the host port region: an SPI host port, host registers, an 8-word transmit FIFO and an 8-word receive FIFO, a violation log with 4 records, and status outputs. The host also loads a program memory of 128 words of 32 bits. Instruction issue, at most one instruction per cycle: fetch and decode reads the program memory and arms window slots; anchor timers, a value unit, an optional fault unit, and capture registers. Window check and line drive, every cycle: four window slots supply a window checker and line drivers; a pin map connects four lines to eight protocol pins; an edge detector with synchronizers supplies the checker and the capture registers; violation records go to the log. Engine 1 is red and dashed, because it is not connected yet.](docs/images/architecture.svg)

| | |
|---|---|
| Process | IHP SG13CMOS5L, 130 nm, through Tiny Tapeout |
| Size | 8x4 tiles |
| Clock | 60 MHz target |
| Program memory | 128 words of 32 bits |
| Lines | 4 per engine, push-pull or open-drain, on any of 8 pins |
| Timers | Three, 20 bits each |
| Fastest reaction | 5 cycles, or 83 ns at 60 MHz |
| Host port | SPI, with 8-word transmit and receive FIFOs |
| Engines | One today. A second is planned. |

Blocks with a dashed red border are optional or not connected yet. The [instruction set](docs/ISA.md) has every detail.

## Try it.

All you need is Python 3.12 and `pytest`. This runs one program in three roles, with one edge moved on purpose.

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

Then run the tests.

```sh
pip install pytest
python3 -m pytest -q sw/tests            # model, assembler, protocols, faults
```

To test the chip design itself, add Icarus Verilog and `pip install -r test/requirements.txt`.

```sh
make -C test                             # the chip, through its pins
python3 test/lockstep/run.py 8 50 0      # the design against the model, cycle by cycle
tools/lint.sh                            # needs Verilator and Yosys
```

## Tested from every side.

- **10,000 random programs.** Both sides and the referee agreed on every one.
- **Cycle by cycle.** The chip design is compared with a reference model on random programs, in every clock cycle.
- **Through the pins.** 7 of 7 chip tests pass, against devices that don't use Janus code.
- **A second opinion.** An independent AI review raised 12 findings. The defects it found are fixed.

These results come from simulation. [Every test is in the repository.](sw/tests)

## Where it stands.

*1 January 2027. There is no silicon yet.*

| | |
|---|---|
| Instruction set, model and tools | Done |
| UART, SPI and I²C | Done, in simulation |
| One-engine layout | [A trial layout](https://github.com/Srijit6/janus-asic/actions/runs/53176318944) meets 60 MHz in all three timing corners. The build with every check is running. |
| Second engine and loopback self-test | Next |
| Formal proofs | Planned |

## What it doesn't do.

- 10 Mbit/s Ethernet is out of reach. It needs edges closer together than Janus can make them.
- There is no hardware for CRC, bit stuffing or line codes.
- The log holds the first 4 violations until you read them. A counter tracks up to 255.
- A wrong data bit at the right time is not a violation. Only constants and parity are checked.
- We wrote the devices used in the chip tests. Outside decoders and bus models come later.

## Made with AI. Openly.

Claude Code wrote the model, the design, the tests and the documents. A second AI agent reviewed the design. A person
supplied the idea, the four roles and the plan, and approved the instruction set. [Read more.](docs/AI_USE.md)

## Find your way around.

| | |
|---|---|
| [`src/`](src) | The chip |
| [`programs/`](programs) | The protocols |
| [`sw/janus/`](sw/janus) | Assembler, checker, reference model and host driver |
| [`sw/tests/`](sw/tests), [`test/`](test) | The tests |
| [`docs/`](docs) | The details |

---

<div align="center">

Apache-2.0. See [LICENSE](LICENSE).

</div>
