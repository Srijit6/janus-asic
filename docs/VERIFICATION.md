# Verification

All results in this document are from simulation, from proofs, or from the layout tools. There is no silicon.
One AI system wrote the model and the RTL. Thus agreement between the two is not sufficient, and this plan uses sources
that are independent of both.

One command runs all checks that the installed tools permit: `tools/check.sh`.

## 1. Method

| Check | Question | Command |
|---|---|---|
| Model tests | Do the programs give the correct waveforms, and does each fault give the correct record? | `python3 -m pytest -q sw/tests` |
| Duality | Do A, B, and REFEREE agree on a program that no person wrote? | `JANUS_SEED0=… JANUS_SEEDS=… python3 -m pytest -q sw/tests/test_duality.py` |
| Lockstep | Is each register of the RTL equal to the model in each clock cycle? | `python3 test/lockstep/run.py 8 50 0` |
| Chip tests | Does the chip operate through its pins, also in loopback? | `cd test && make` |
| Outside models | Does the chip operate with bus models and decoders that other people wrote? | `python3 test/outside/run.py` |
| Proofs | Do the eight properties hold for all programs and all inputs? | `python3 formal/run.py` |
| Defect test | Do the tests find a known defect? | `python3 tools/mutate.py` |
| Gate level | Does the netlist of the layout pass the chip tests? | job `gl_test` of the workflow `gds` |
| Review | Do the model and the RTL have the same error? | `sw/tests/test_review.py`, `sw/tests/directed.py` |

## 2. Properties

The proofs are in `formal/`. They need the OSS CAD Suite: some older versions of Yosys do not accept them. The instruction
input is free: a proof is for all programs, not for examples.

| | Property | Method | Limits |
|---|---|---|---|
| P1 | An engine never drives a push-pull line for an event that the other side owns. | Induction (`p12`) | |
| P2 | A referee never drives a line, also with a fault. | Induction (`p12`) | |
| P3 | A driven edge occurs at the programmed cycle. | Induction (`p3_0` to `p3_3`) | Not for alternatives, and not for events that wait for the host or whose time is in the past |
| P4 | Host traffic does not change the time of an event. | Equivalence of two chips with different host traffic (`host`) | The FIFOs have the same content |
| P5 | One engine cannot change the other engine when loopback is off. | Equivalence of two chips with a different engine 1 (`core`) | Not for two engines that use the same pin |
| P6 | Reset puts all state in a known condition and releases all lines. | Structure and SAT (`reset`) | |
| P7 | A change out of its window always sets a violation. | Induction (`p78_0` to `p78_3`) | Not for alternatives. The timer is not at its limit. |
| P8 | A change in its window never sets a violation. | Induction (`p78_0` to `p78_3`) | As P7 |

P3, P7, and P8 use 16 facts about the registers of a window slot. The tasks `state`, `early`, `late`, `close`, `gone`, `due`,
and `sat` prove these facts for each line, and each proof uses only the facts of the cycle before.

**Conditions of use that the proofs assume** (from `docs/ISA.md`): the host changes the settings of an engine only when it is halted,
and not in the cycle of a start; `cfg` is the first instruction; a group of alternatives is complete and has 4 members at most;
the code 3 for an anchor does not occur. The assembler makes only such programs.

**The proofs are not empty.** The task `cover` shows that violations and driven edges occur. We also made sure that
the proofs of P4 and P6 can fail: P4 fails if the exception for the receive FIFO is removed, and P6 fails without the reset.

## 3. Results

On the frozen RTL with two engines (tag `rtl-freeze`, 2027-01-02):

| Check | Result |
|---|---|
| Model tests | 120 tests pass. 17 of them are for the protocols of section 4. |
| Duality | 10 000 random programs (seeds 80000 to 89999): no violation without a fault. A shifted edge gave the correct record. |
| Lockstep | 400 seeds for each of 4 random tests (95000 to 95399), 4 protocols in 3 roles, and 13 directed cases: no difference in any cycle |
| Chip tests | 17 of 17 pass. 10 of them use the loopback. |
| Gate level | 17 of 17 chip tests pass on the netlist of `submittable-2`: 12 in [run 53296288263](https://github.com/Srijit6/janus-asic/actions/runs/53296288263), and the 5 new protocols in a local run of `GATES=yes make` with the same netlist, cell models, and simulator version (Icarus Verilog 13.0). Version 12.0 gives unknown values in reset with these cell models. Do not use it for this test. |
| Outside models | cocotbext-uart, cocotbext-i2c, and cocotbext-spi (modes 0 to 3), in both directions: 6 of 6 tests pass. |
| sigrok | The decoders give the correct data for 18 of 18 waveforms: UART, I2C, SPI, WS2812, PS/2, 1-Wire, and SWD. |
| Proofs | 41 of 41 tasks pass |
| Defect test | 37 defects, and the tests find all of them: 33 by lockstep, 2 by a chip test, and 2 by a proof. |
| Margins | `docs/data/margin_uart.csv` and `docs/data/margin_spi.csv`. Each measured SPI limit is equal to the limit in the program. |

The first run of the defect test found 34 of 37. It showed three gaps: no test found a flip fault without effect, `wait rx` that does not wait, and a trigger that
starts an engine without an edge. We added a test for each one.

The SPI target of cocotbext-spi changes MOSI after the last clock edge while CS is still low. The program does not permit this, and
Janus records it. Thus the data of this test ends with a 0 bit.

## 4. Protocols that we wrote after the RTL freeze

The tag `rtl-freeze` came first. Then we wrote five programs. `git diff rtl-freeze -- src sw/janus` shows no change of the chip, the
assembler, the model, or the host driver.

| Program | Words of 128 | Model: A, B, and REFEREE agree | Decoder in the test | RTL in loopback | sigrok, from the pins |
|---|---|---|---|---|---|
| `ws2812.jan` | 13 | yes | yes | yes | yes |
| `manchester.jan` | 8 | yes | yes | yes | no decoder in sigrok |
| `ps2.jan` | 16 | yes, with the "inhibit" condition of the host | yes | yes | yes |
| `onewire.jan` | 36 | yes, also without a device | yes | yes | yes |
| `swd.jan` | 49 | yes, also with the answer WAIT | yes | yes | yes |

One shifted edge in each program gave the correct event, cause, and time error in B and in the referee. For sigrok, engine 0 is A and
engine 1 is B on the same pins of the chip. There was no real WS2812, PS/2, 1-Wire, or SWD device, also no model of one that other people wrote.
The limits of each program are in decision 33.

## 5. Defects that this work found

| Source | Found |
|---|---|
| First review (an AI agent that did not write the RTL) | 12 findings, in `sw/tests/test_review.py` |
| Lockstep | Loop counter without a limit in the model (seed 8092) |
| Second review (a different AI agent) | 6 defects in the engine, 1 unclear rule, and 3 weak properties. See decision 29 and `sw/tests/directed.py`. |

Four of the six defects of the second review were the same in the model and in the RTL. Lockstep cannot find such a defect.
The other two were different in the model and in the RTL, but no random program had the necessary sequence. Lockstep now
has a random test for the more important one (`random_data_lines`).

## 6. Gaps

- There is no hardware test. Pad delays, signal shape, and real pull-up resistors are not in the simulations.
- The new protocols of section 4 have tests against themselves and against decoders, not against device models of other people.
- The gate-level test has no delays from the layout. The static timing analysis of the flow covers them.
- P3, P7, and P8 do not cover alternatives of a choice. Lockstep and the protocol tests cover them.
- The proofs use the RTL. The flow does not prove that the netlist is equal to the RTL.
- The port for the demo board (`sw/janus/rp2350.py`) passes a test with a small SPI model only.
- If a program uses one pin for both engines without loopback, no property applies to it.
