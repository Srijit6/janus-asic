# Decisions

| No. | Date | Decision | Reason |
|---|---|---|---|
| 1 | 2027-01-01 | Work on branch `dev`. | `main` stays at a known state. CI runs on each branch. |
| 2 | 2027-01-01 | Run GDS in CI, and only when layout inputs change. | The computer has 8 GB RAM, and WSL has 3.7 GB. CI minutes for a private repository are limited. |
| 3 | 2027-01-01 | Run the 3D viewer job only when GitHub Pages is on. | It cannot pass without GitHub Pages. It is not part of precheck. |
| 4 | 2027-01-01 | Clock period 16.6 ns in `src/config.json`. | It is slightly stricter than 60 MHz (16.67 ns). |
| 5 | 2027-01-01 | Events have a contract window (`min`, `max`) and a separate drive time (`at`). | A UART sender must drive at the center of a tolerance window. A margin sweep moves `at` only. |
| 6 | 2027-01-01 | Times are in a table, not in instructions. | The host can change speed without a new program. An instruction fits in 32 bits, which is also an SRAM width. |
| 7 | 2027-01-01 | Edge events wait; level events do not. | UART bits can have no edge, and SPI windows overlap. |
| 8 | 2027-01-01 | The transmit word has a 2-bit tag that selects the choice. | I2C must set SDA before the choice can be seen. The first data bit does this without a special case. |
| 9 | 2027-01-01 | `AB` events for open-drain lines. | They give clock stretching for a Janus target without a special case. |
| 10 | 2027-01-01 | The engines share one program memory with two read ports. | Loopback uses one copy of a program in both engines. |
| 11 | 2027-01-01 | 10 Mbit Ethernet is not a target for the contract engine. | Half a bit is 3 cycles at 60 MHz. This is less than one edge-to-edge time. |
| 12 | 2027-01-01 | `tSU;STA` has its own time in the I2C program. | The static checker found that draft 1 used `tLOW`, which is wrong at 400 kHz. |
| 13 | 2027-01-01 | Protocol tests also decode the waveform. | A defect put into the parity logic was not found by the roles, because all roles share that logic. |
| 14 | 2027-01-01 | Publish the repository. Commits use the GitHub noreply address. | Public repositories have free CI minutes. The user approved this. |
| 15 | 2027-01-01 | A change is held for 7 cycles before it is a STRAY change. | A chip test with a fast SPI target gave a false violation: the target answered before the engine opened the next window. |
| 16 | 2027-01-01 | A host read removes a FIFO word at its first bit, not when the word is loaded. | The chip test found that each read lost the next word. |
| 17 | 2027-01-01 | `SCL fall` after an I2C start waits for the host. | Without this wait, a slow host makes the controller send 0xFF as the address. |
| 18 | 2027-01-01 | Program memory uses flip-flops with reset. | The cell library has no flip-flop without reset. Two read ports are simple. SRAM stays a stretch function. Replaced by decision 21. |
| 19 | 2027-01-01 | Corrected 12 findings of an independent review of the RTL against the ISA. | The model and the RTL shared 10 of them, thus the lockstep test could not find them. `sw/tests/test_review.py` and `test/test.py` have a regression test for them. |
| 20 | 2027-01-01 | The assembler requires the first event to be an edge with `max inf`. | Before the first event, no anchor has a value. |
| 21 | 2027-01-01 | Program memory uses latches with reset and one clock gate for each word (`src/janus_store.sv`). The synthesis strategy is `DELAY 3`. | The first layout with flip-flops failed: cell utilization 69 %, 101 % of the routing resources used, and a router error. 5364 hold buffers were necessary, most of them for the enable loops of the memory. The cell area after synthesis decreases by approximately 40 %. |
| 22 | 2027-01-01 | The read port of the program memory is a tree of 4-to-1 multiplexer cells (`janus_read` in `src/janus_store.sv`). Placement density is 42 %, and the synthesis strategy is `AREA 0`. This replaces the strategy of decision 21. | Synthesis made 128 decoded select lines, and each of them went to all 32 bits. In comparison trials that stopped after global routing, the tree decreased the routing use from 59 % (`AREA 0`, density 60 %) to 32 %, and no routing region was overloaded. The memory keeps 128 words. |
| 23 | 2027-01-01 | The comparisons of the timers with the window limits are registers. The engine calculates them one cycle before, from the next values of the timers. | The comparison, the decision, and the fetch of the next instruction were in one clock cycle. The behavior is the same, and the lockstep test shows this. |
| 24 | 2027-01-01 | `src/config.json` gives the wire load of our extracted layouts to the layout tool (`LAYERS_RC`), a larger setup margin, a second timing repair, and a list of weak gates that it must not use. | The estimate of the tool was 0.092 fF/um, and the extracted load was 0.165 fF/um. Thus the timing repair stopped too early: its slack was approximately 0 ns, and the final slack at the slow corner was -4.18 ns. The final check does not use these values. |
| 25 | 2027-01-01 | The chip has two engines (`JANUS_ENGINES` 2), and the loopback connects them in the core. In loopback all protocol pins are released. | The loopback self-test is the strongest check that a user can do on a chip without other instruments. |
| 26 | 2027-01-01 | The violation log has one shared subtractor for the time error. Slots that set an anchor share one value. The comparison with a held change operates only for a slot that is new. | The first layouts with two engines failed: after the clock tree was inserted, utilization was approximately 66 %, and the cells had no legal positions. This change makes one engine 7 % smaller and does not change its function: lockstep and all proofs pass. |
| 27 | 2027-01-02 | Stretch decision (gate G4): no SRAM, no bit unit for stuffing, no USB or Ethernet helpers. | The area of the second engine uses the free space, and the SRAM example has open problems with IR-drop checks. The mandatory functions and their verification have priority. The fault unit stays, including the glitch fault. |
| 28 | 2027-01-02 | The proofs of P1, P2, P3, P7, and P8 use helper facts that are proved by induction. The proofs of P4, P5, and P6 compare two copies of the chip or examine its structure. | Bounded proofs cannot reach the limits of a 20-bit timer. Equivalence of two copies with free differences at the host port or in the other engine covers all times. |
| 29 | 2027-01-02 | A second independent review found 11 points. Six were defects of the engine: the last of two bits that one edge closes was lost for the next instruction; a second change in the first cycle of a slot had the time of an older change; an alternative was not armed after a held change; `shift` at the limit of the timer, the anchor after `missing`, and a glitch of a mute engine were not correct. The RTL and the model are corrected. The status pins are now registers. An alternative never joins an edge of a different device. | Each defect has a directed case in `sw/tests/directed.py` that failed before the correction. Lockstep also has a new random test for two data lines. |

## Checked facts

- The competition post and the Tiny Tapeout page agree with section 2 of the project prompt (read on 2027-01-01).
- A driven bidirectional pin can be read back. The IHP pad model connects `p2c` to the pad at all times. The
  Tiny Tapeout multiplexer passes `uio_in` to the design, and its formal harness `formal/tt_um_formal.v`
  asserts `uio_in == (uio_out & uio_oe)`.
- The 8x4 die area is 1724.16 x 710.64 um (`tile_sizes.yaml` in tt-support-tools).
- The SRAM example has open issues 3 and 4: the IR-drop report fails (PSM-0069) with LibreLane 3.1.0rc1.
  This is a risk for the SRAM stretch function.

## 30. Rules check and the merge into `main` (2027-01-02)

- We read the competition post, the Tiny Tapeout competition page, the terms, and the template again. The repository agrees with them.
- The default branch `main` contains only the template. The user approved a merge of `dev` into `main` after the version with two
  engines passes the GDS, precheck, and the gate-level test. Do not merge before that.
- The submission form is not open yet. Only the user submits.

## 31. Two paths become shorter for the layout with two engines (2027-01-02)

- The layouts with two engines missed the setup time at the slow corner by 0.8 to 1.9 ns. In the layout with the best result, the
  longest path started at the read pointer of the transmit FIFO, decided the events of the cycle, calculated the time error, and
  wrote the violation log: 73 gates.
- The record of a violation is now a register, and the log stores it one cycle later. The first word of the transmit FIFO is now a
  register. The time of each event, the count of violations, and the status pins did not change. `docs/ISA.md` rule 8 tells the change.
- We changed the model first. The lockstep test then failed on the old RTL, and passes on the new RTL.
- `xnor2_1` and `a21o_1` are also excluded: they have no margin for a long wire, and one of them had a delay of 3.7 ns.

## 32. Less area and free wires for the layout with two engines (2027-01-02)

- The words of the transmit FIFO and of the violation log are now latches, as the words of the program memory are (decision 21).
  Flip-flops with a hold multiplexer used more area, and the placement of the layout failed.
- The global router kept 30 % of each metal layer free (`GRT_ADJUSTMENT`). Metal3 was then full, and some wires made long detours. One
  wire between two points at a distance of 0.6 mm went to the lower edge of the chip and back. With 10 %, the router reports no
  congestion, and the worst setup slack of the same design changed from -1.39 ns to -0.22 ns.
- `CLOCK_PERIOD` is 16.66 ns (60.02 MHz). The clock of the design is 60 MHz.
- The last multiplexer cell of the program memory has only a weak size. A `buf_4` cell now drives its long wire.

## 33. RTL freeze, and five protocols after it (2027-01-02)

- The tag `rtl-freeze` is on commit 2f634e7. The RTL has no SRAM, no bit unit, and no USB or Ethernet helper (decision 27).
- After the tag, we wrote programs for WS2812, Manchester code, PS/2, 1-Wire, and SWD. We did not write drafts before it. The RTL,
  the assembler, the model, and the host driver did not change: `git diff rtl-freeze -- src sw/janus` shows nothing.
- Limits that the programs show: the parity in Janus is for one word of 8 bits. Thus the host calculates the parity of the
  32 bits of SWD. The 1-Wire program gets the direction of a byte from the high bits of the byte before it. This is correct for
  "skip ROM", "convert", and "read scratchpad", but not for each command of each 1-Wire device.
- The sigrok decoder for PS/2 gives a word only at the next fall of CLK, and does not use this fall for the next word. Thus the test
  writes one waveform file for each word.

## 34. Merge into `main` (2027-01-02)

- All checks passed for `submittable-2`. Thus `dev` is now in `main`, as decision 30 permits. Decision 30 describes the state before the merge.
- We removed the branches of the layout trials. Their results are in `docs/PPA.md`.
