# Status

Date: 2027-01-02. Branch: `main`. All mandatory work is complete. The user submits the entry.

| Gate | Date in the plan | Status |
|---|---|---|
| G0 | 2 January | Passed on 2027-01-01. The template flow passes with 8x4 tiles. |
| G1 | 4 January | Passed on 2027-01-01 in the model. The user approved the ISA. |
| G2 | 8 January | Passed on 2027-01-02 (tag `submittable-1`, one engine). Six defects of decision 29 are in this version. Use it only as a reserve. |
| G3 | | Passed on 2027-01-02 (tag `submittable-2`, commit 2f634e7). Two engines, fault unit, and loopback: GDS, DRC, LVS, precheck, and the gate-level test pass in [run 53296288263](https://github.com/Srijit6/janus-asic/actions/runs/53296288263). |
| G4 | | Passed on 2027-01-02 (tag `rtl-freeze`, commit 2f634e7). No stretch function is in the RTL (decision 27). |
| G5 | | Passed on 2027-01-02. 41 proofs, the gate-level test, and five protocols after the freeze. |
| G6 | | The write-up is complete, and the work is in `main`. The user makes the submission. |

## Summary

**Result.** Janus has two engines. One program runs as side A, side B, a referee, or a faulty partner. The chip can test itself in
loopback. The source is at https://github.com/Srijit6/janus-asic.

**The layout** (from the tools, not from silicon). 60 MHz, 8x4 tiles, 65 % full, 785 434 um2 of cells.

| Corner | Setup slack | Hold slack |
|---|---|---|
| Slow, 1.08 V, 125 C | +0.41 ns | +0.58 ns |
| Typical, 1.20 V, 25 C | +3.60 ns | +0.26 ns |
| Fast, 1.32 V, -40 C | +5.11 ns | +0.08 ns |

Route DRC, Magic DRC, LVS, and antenna: 0 errors. The Tiny Tapeout precheck passes. All 17 gate-level tests pass: 12 in [run 53296288263](https://github.com/Srijit6/janus-asic/actions/runs/53296288263), and the 5 new protocols in a local run on the same netlist (see `docs/VERIFICATION.md`).

**What went wrong, and the corrections.**

1. The first layout had a flip-flop memory, and the router could not connect it. The memory now uses latches.
2. The layout tool used a wire load that was 1.8 times too small. We measured the correct value from our layouts.
3. An independent review found six defects in the engine. Four were in the model and in the RTL. All are corrected, with a test for each one.
4. The defect test first found only 34 of 37 planted defects. We added the three missing tests.
5. The layout with two engines was too slow at the slow corner. The main cause: the router kept 30 % of the metal free, one layer was full, and
   some wires made detours of up to 2 mm. With more free metal, latches for the FIFO words, shorter logic, and strong buffers, the timing passes.

**Tests (all simulated).** See `docs/VERIFICATION.md`. There is no hardware result.

## Risks and limits

1. The setup slack at the slow corner is 2.5 % of the clock period.
2. 41 signals have a slow transition at the slow corner (max slew warnings). The flow permits them, and the timing check includes them.
3. The port for the demo board has no hardware test.
4. The new protocols have no test against real devices.

## Next step

1. The user submits the entry before 18 January 2027, 23:59 AoE (19 January, 17:29 IST). Before this, make sure that the last `gds` run of `main` passes.
