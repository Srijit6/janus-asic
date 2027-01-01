# Area, timing, and run time

All numbers are from the Tiny Tapeout flow (LibreLane, IHP CMOS5L) in GitHub Actions. They are not silicon results.

| Date | Design | Cell area (um2) | Core area (um2) | Utilization | Worst setup slack | Worst hold slack | Route DRC / Magic DRC / LVS errors | GDS job time |
|---|---|---|---|---|---|---|---|---|
| 2027-01-01 | Template adder, 8x4 tiles, 16.6 ns | 875 | 1 208 170 | 0.07 % | 8.29 ns | 6.51 ns | 0 / 0 / 0 | 34.6 min |
| 2027-01-01 | One engine, flip-flop memory, commit 436d95b. Detailed routing FAILED. | 835 840 | 1 208 170 | 69 % | (4.27 ns, typical corner, before routing) | (0.27 ns) | No result | 42.8 min |
| 2027-01-01 | One engine, latch memory, `DELAY 3`, commit 90e124a. Routing, Magic DRC, LVS, and antenna checks are clean. Timing FAILED: setup violations at the slow and typical corners, hold violations at all corners. | See note | 1 208 170 | See note | Negative | Negative | 0 / 0 / 0 | 258 min |

Source: `final/metrics.json` in the artifact `GDS_logs` of the `gds` workflow.

## Notes

- Magic DRC used 28.5 of the 34.6 minutes. Place and route of this small design used less than one minute.
- Precheck passed in 26.4 minutes. Most of this time was KLayout DRC. Thus one full run takes about one hour.
- No check is off, and no violation is waived.
