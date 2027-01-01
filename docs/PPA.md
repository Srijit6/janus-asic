# Area, timing, and run time

All numbers are from the Tiny Tapeout flow (LibreLane, IHP CMOS5L) in GitHub Actions. They are not silicon results.

| Date | Design | Cell area (um2) | Core area (um2) | Utilization | Worst setup slack | Worst hold slack | Route DRC / Magic DRC / LVS errors | GDS job time |
|---|---|---|---|---|---|---|---|---|
| 2027-01-01 | Template adder, 8x4 tiles, 16.6 ns | 875 | 1 208 170 | 0.07 % | 8.29 ns | 6.51 ns | 0 / 0 / 0 | 34.6 min |
| 2027-01-01 | One engine, flip-flop memory, commit 436d95b. Detailed routing FAILED. | 835 840 | 1 208 170 | 69 % | (4.27 ns, typical corner, before routing) | (0.27 ns) | No result | 42.8 min |
| 2027-01-01 | One engine, latch memory, `DELAY 3`, commit 90e124a. Complete layout, timing FAILED. | 491 610 | 1 208 170 | 41 % | -16.73 ns slow, -4.32 ns typical, +2.61 ns fast | -1.11 ns slow, -1.52 ns typical, -1.70 ns fast | 0 / 0 / 0 | 258 min |

Source: `final/metrics.json` in the artifact `GDS_logs` of the `gds` workflow.

## Notes

- Magic DRC used 28.5 of the 34.6 minutes. Place and route of this small design used less than one minute.
- Precheck passed in 26.4 minutes. Most of this time was KLayout DRC. Thus one full run takes about one hour.
- No check is off, and no violation is waived.
- Commit 90e124a fails timing mostly because of long detours around crowded regions. On the worst setup path, four
  overloaded gates and buffers cause more than 12 ns of the delay. On the worst hold path, the latch gate signal of
  one memory word arrives approximately 1.7 ns late. The route has 2.62 m of wire.
