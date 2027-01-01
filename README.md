![gds](../../actions/workflows/gds.yaml/badge.svg?branch=dev) ![test](../../actions/workflows/test.yaml/badge.svg?branch=dev) ![docs](../../actions/workflows/docs.yaml/badge.svg?branch=dev)

# Janus: a protocol emulator whose programs are timed contracts

[Instruction set](docs/ISA.md) · [Datasheet](docs/info.md) · [Status](docs/STATUS.md) · [Decisions](docs/DECISIONS.md) ·
[Area and timing](docs/PPA.md) · [Use of AI](docs/AI_USE.md)

**You write a protocol one time. The same binary is then the controller, the device, a checker that drives nothing,
or a faulty partner.**

Janus is an entry for the Jane Street protocol emulator ASIC competition. The target is IHP CMOS5L through Tiny
Tapeout, with 8x4 tiles and a 60 MHz clock.

## The idea

A Janus program does not tell one chip what to do. It describes what the two sides, A and B, agreed to do.
Each event tells **who** changes a line, **what** the value is, and **when** the change can occur.
This is the complete loop of a UART (`programs/uart.jan`):

```
idle: A: TX fall          at bit min lo max inf of t0 set t0 wait tx
cell: A: TX = data        at bit min lo max hi  of t0 set t0
      loop c0, 8 -> cell
      A: TX = high        at bit min lo max hi  of t0 set t0   ; stop bit
      end A
      jmp idle
```

One host register selects the role of an engine:

| Role | It drives | It checks |
|---|---|---|
| A | the events of A, at the time `at` | the events of B, against `min` and `max` |
| B | the events of B | the events of A |
| REFEREE | nothing | all events |
| SABOTEUR (A or B) | the events of its side, with one fault that you select | the events of the other side |

Thus the transmitter above is also the receiver, and also a timing checker. There is no second program that can
disagree with the first.

- **Each violation has a cause and a number.** The log gives the event address, the line, the cause (EARLY, LATE,
  MISSING, STRAY, VALUE, or CONTEND), and the time error in clock cycles.
- **Times are not in the instructions.** They are in a table. The host can change the speed, or move one edge, with
  register writes only.
- **Both sides always take the same branch.** A branch can use only data that was on the bus.
- **No block is for one protocol.** UART, SPI, and I2C are programs of 7 to 44 words.

## Status

Date: 2027-01-01. All results are from simulation or from the layout tools. There is no silicon.

| Item | State | Evidence |
|---|---|---|
| Instruction set and model | Done | [docs/ISA.md](docs/ISA.md), 88 tests in [sw/tests](sw/tests) pass |
| Protocols | UART with and without parity, SPI modes 0 to 3, I2C with repeated start and clock stretching | [programs](programs), [test_protocols.py](sw/tests/test_protocols.py) |
| Random contracts | 10 000 random programs in the roles A, B, and REFEREE: zero violations without a fault | [test_duality.py](sw/tests/test_duality.py), seeds 30000 to 39999 |
| RTL equals the model | No difference in any cycle of the latest 220 seeds | [test/lockstep](test/lockstep) |
| Chip through its pins | 7 of 7 tests pass. The other side of the bus does not use Janus code. | [test/test.py](test/test.py) |
| Independent review | 12 findings. The defects are corrected. | [test_review.py](sw/tests/test_review.py), decision 19 |
| **Layout of one engine** | **Not done. The last layout is clean for DRC and LVS, but it fails timing. A new build operates now.** | [docs/PPA.md](docs/PPA.md), decision 22 |
| Precheck and gate-level test of the layout | Not done. They start after the layout. | |
| Second engine and loopback self-test | Not done | Gate G3 in [docs/STATUS.md](docs/STATUS.md) |
| Formal proofs, mutation tests, external decoders | Not done | Gates G4 and G5 |

## Quick start

You need Python 3.12 or later. The model and the assembler use only the standard library.

```sh
pip install pytest
python3 -m pytest -q sw/tests            # model, assembler, protocols, faults, random contracts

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

The receiver and the referee both find the edge. The bit starts at cycle 371 of its cell, and the window opens at 391:

```
B received ['0x55'] log [(2, 0, 'EARLY', -20)]
REF received ['0x55'] log [(2, 0, 'EARLY', -20)]
```

With Icarus Verilog and `pip install -r test/requirements.txt`:

```sh
python3 test/lockstep/run.py 8 50 0      # RTL against the model in each cycle: shards, programs, first seed
make -C test                             # the chip through its SPI host port
tools/lint.sh                            # lint and synthesis check (needs Verilator and Yosys)
```

## Architecture

![Block diagram of Janus. A host controller connects by SPI to the host port region: an SPI host port, host registers, an 8-word transmit FIFO and an 8-word receive FIFO, a violation log with 4 records, and status outputs. The host also loads a program memory of 128 words of 32 bits. Instruction issue, at most one instruction per cycle: fetch and decode reads the program memory and arms window slots; anchor timers, a value unit, an optional fault unit, and capture registers. Window check and line drive, every cycle: four window slots supply a window checker and line drivers; a pin map connects four lines to eight protocol pins; an edge detector with synchronizers supplies the checker and the capture registers; violation records go to the log. Engine 1 is red and dashed, because it is not connected yet.](docs/images/architecture.svg)

*Figure 1. Block diagram of `tt_um_srijit6_janus`: host port, instruction issue, and window check with line drive. Red
blocks with a dashed border are optional or are not connected yet. Files:
[SVG](docs/images/architecture.svg), [PNG](docs/images/architecture.png). To change it, edit
[`tools/draw_architecture.py`](tools/draw_architecture.py).*

**Host port (`janus_spi.v`).** The host uses SPI mode 0, at most at 1/8 of the chip clock. The chip samples SCK as data,
thus there is one clock domain. A read removes a word from a FIFO only if the host saw that the word is valid.

**Program memory (`janus_core.sv`, `janus_store.sv`).** It has 128 words of 32 bits, made from latches with reset.
Each engine has its own read port and start address. Thus the two engines can run one copy of a program as A and B.

**Issue (`janus_engine.sv`).** The engine issues one instruction in each cycle. An edge event waits until the engine
sees the edge. A level event arms the window slot of its line, and the engine continues. Thus windows on different
lines can be open at the same time, which SPI needs for MOSI and MISO.

**Timers and window slots.** Three 20-bit anchor timers count cycles from earlier events. Each of the four lines has one
window slot with the owner, the value, the drive time, and the limits. In each cycle, the checker compares each slot
with its timer. All times refer to the pin: the engine subtracts the two cycles of the synchronizer.

**Edge detector.** A device can answer before the engine opens the next window. The detector holds such a change for
7 cycles, and the next event of that line then examines it. A change that no event accepts is a STRAY violation.

**Line drivers and pin map (`janus_core.sv`).** An engine drives only the events that it owns. A referee has no driver.
A line is push-pull or open-drain, and a register connects each of the 4 lines to one of the 8 pins. In loopback, the
pins are released and the engines see only each other.

**Fault unit.** It changes one occurrence of one event: a shifted edge, an inverted level, a missing edge, or a glitch
of 4 cycles. It acts only if this engine owns the event.

**Shortest reaction.** The engine needs 5 cycles (83 ns at 60 MHz) from an edge at a pin to its next driven edge.

## How we check it

One AI system wrote the model and the RTL. Thus agreement between the two is not sufficient.

| Check | Question | Location |
|---|---|---|
| Duality on random contracts | Do A, B, and REFEREE agree on a program that no person wrote? | `sw/tests/test_duality.py` |
| Fault injection | Does the log give the correct event, cause, and time error? | `sw/tests/test_faults.py` |
| Waveform decoders | Is the signal correct without the Janus checker? | `sw/tests/test_protocols.py` |
| Lockstep | Is the RTL equal to the model in each cycle, also for random instruction words? | `test/lockstep/` |
| Chip tests with other devices | Does the chip operate with a UART terminal, an SPI target, and an I2C memory? | `test/test.py` |
| Independent review | Do the model and the RTL share an error? | `sw/tests/test_review.py` |

The last check was important. A reviewer compared the RTL with the specification, and most of its findings were in the
model also. The lockstep test cannot find such an error.

## Limits

- There is no silicon, no FPGA test, and no finished layout.
- The chip tests use device models that we wrote. External decoders and bus models are not used yet.
- The engine is too slow for 10 Mbit/s Ethernet. Half a bit is 3 cycles, and the engine needs 5 cycles between edges.
- There is no hardware for CRC, bit stuffing, or line codes.
- The violation log keeps the first 4 records until the host reads them. A counter counts all violations, up to 255.
- A change of the wrong value of a data bit, inside its window, is not a violation. Only constants and parity are
  checked.

## Use of AI

Claude Code wrote the model, the RTL, the tests, and the documents. A second AI agent reviewed the RTL. A person supplied
the idea, the four roles, the plan with its gates, and the approval of the instruction set. See
[docs/AI_USE.md](docs/AI_USE.md).

## Repository map

| Path | Contents |
|---|---|
| `src/` | RTL and the configuration of the layout flow |
| `sw/janus/` | Assembler, static checker, disassembler, golden model, host driver |
| `programs/` | Protocol programs |
| `sw/tests/` | Tests of the model and the assembler |
| `test/` | Chip tests and the lockstep test |
| `tools/` | Lint script and the source of Figure 1 |
| `docs/` | Instruction set, decisions, status, area and timing |

## Make the GDS

Each push that changes `src/` or `info.yaml` starts the workflow [`gds`](.github/workflows/gds.yaml). It runs the Tiny
Tapeout flow (LibreLane 3.1.0), the precheck, and the gate-level test. Its artifacts contain the files for submission.

## Dates

| Date | Gate |
|---|---|
| 2 January 2027 | G0: the template passes the flow. Passed on 1 January. |
| 4 January | G1: instruction set and model. Passed on 1 January. |
| 8 January | G2: one engine passes all tests and the precheck |
| 11 January | G3: two engines, loopback self-test |
| 16 January | G5: formal proofs, gate-level protocol tests, new protocols after the RTL freeze |
| 17 January | G6: write-up and submission. The deadline of the competition is 18 January, anywhere on earth. |

## License

Apache-2.0. See [LICENSE](LICENSE).
