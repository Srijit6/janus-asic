# Area, timing, and run time

All numbers are from the Tiny Tapeout flow (LibreLane, IHP CMOS5L) in GitHub Actions. They are not silicon results.

| Date | Design | Cell area (um2) | Core area (um2) | Utilization | Worst setup slack | Worst hold slack | Route DRC / Magic DRC / LVS errors | GDS job time |
|---|---|---|---|---|---|---|---|---|
| 2027-01-01 | Template adder, 8x4 tiles, 16.6 ns | 875 | 1 208 170 | 0.07 % | 8.29 ns | 6.51 ns | 0 / 0 / 0 | 34.6 min |
| 2027-01-01 | One engine, flip-flop memory, commit 436d95b. Detailed routing FAILED. | 835 840 | 1 208 170 | 69 % | (4.27 ns, typical corner, before routing) | (0.27 ns) | No result | 42.8 min |
| 2027-01-01 | One engine, latch memory, `DELAY 3`, commit 90e124a. Complete layout, timing FAILED. | 491 610 | 1 208 170 | 41 % | -16.73 ns slow, -4.32 ns typical, +2.61 ns fast | -1.11 ns slow, -1.52 ns typical, -1.70 ns fast | 0 / 0 / 0 | 258 min |
| 2027-01-01 | One engine, multiplexer tree (decision 22), `AREA 0`, commit 0b3934b. Timing FAILED at the slow corner only. | 487 273 | 1 208 170 | 40 % | -4.44 ns slow, positive at typical and fast | No violations | 0 / 0 / 0 | 113 min |
| 2027-01-01 | The same with `DELAY 3` and hold margin 0.2 ns (branch g2-d3). Timing FAILED at the slow corner only. | 515 614 | 1 208 170 | 43 % | -5.15 ns slow, +2.28 ns typical, +5.04 ns fast | +0.84 ns slow, +0.43 ns typical, +0.20 ns fast | 0 / 0 / 0 | 98 min |
| 2027-01-02 | **Tag `submittable-1`.** One engine, shorter longest paths (decision 23) and measured wire load (decision 24), `AREA 0`, commit b332e1f, [run 53176724752](https://github.com/Srijit6/janus-asic/actions/runs/53176724752). All checks pass, with precheck and the gate-level test. | 525 791 | 1 208 170 | 44 % | +0.14 ns slow, +5.05 ns typical, +6.10 ns fast | +0.49 ns slow, +0.21 ns typical, +0.05 ns fast | 0 / 0 / 0 | 110 min |
| 2027-01-02 | The same with `DELAY 3`, commit 21f33ee, [run 53184185862](https://github.com/Srijit6/janus-asic/actions/runs/53184185862). All checks of the layout pass. | 547 279 | 1 208 170 | 45 % | +0.09 ns slow, +4.98 ns typical, +6.03 ns fast | +0.58 ns slow, +0.25 ns typical, +0.07 ns fast | 0 / 0 / 0 | 88 min |
| 2027-01-02 | **Tag `submittable-2`. Two engines**, latches for the FIFO words, strong memory buffers, free wires (decisions 31 and 32), `AREA 0`, 16.66 ns. [Run 53296288263](https://github.com/Srijit6/janus-asic/actions/runs/53296288263). All checks pass, with precheck and the gate-level test. A trial without the Magic DRC step gave the same netlist. | 785 434 | 1 208 170 | 65 % | +0.41 ns slow, +3.60 ns typical, +5.11 ns fast | +0.58 ns slow, +0.26 ns typical, +0.08 ns fast | 0 / 0 / 0 | 149 min |

Source: `final/metrics.json` in the artifact `GDS_logs` of the `gds` workflow.

## Notes

- Magic DRC used 28.5 of the 34.6 minutes. Place and route of this small design used less than one minute.
- Precheck passed in 26.4 minutes. Most of this time was KLayout DRC. Thus one full run takes about one hour.
- No check is off in a build for submission, and no violation is waived. Trial builds do not run Magic DRC, and they are not
  for submission.
- The slow corner reports 15 warnings for signal transitions (max slew) in the layout of `submittable-1`, and none at the other corners. The flow does not stop for them.
  The limit is a limit of the cell library tables. The timing check uses the real transition times, and it passes.
- The layout with two engines has 2.65 m of wire, no antenna violation, and 41 max slew warnings at the slow corner only.
- Commit 90e124a fails timing mostly because of long detours around crowded regions. On the worst setup path, four
  overloaded gates and buffers cause more than 12 ns of the delay. On the worst hold path, the latch gate signal of
  one memory word arrives approximately 1.7 ns late. The route has 2.62 m of wire.

## How the layout with two engines closed

The worst setup slack at the slow corner (1.08 V, 125 C). Each row is the best trial of its step. The trials are not for submission.

| Step | Worst setup slack | Paths that fail |
|---|---|---|
| First two-engine layout with the new read port | -1.21 ns | 39 |
| Seven weak gates excluded | -0.82 ns | not recorded |
| Shorter longest paths (decision 31) | -1.87 ns (other trials of this step did not fit) | 17 |
| FIFO and log words in latches | -0.63 ns | 4 |
| `GRT_ADJUSTMENT` 0.1: no congestion, no long detours | -0.15 ns | 3 |
| Strong buffer after the memory multiplexer, and a repair of weak drivers after global routing | -0.03 ns | 1 |
| Strong buffer, clock period 16.66 ns, and larger repair margins (without the repair of weak drivers) | **+0.41 ns** | **0** |
