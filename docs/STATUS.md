# Status

Date: 2027-01-02. Branch: `dev`.

| Gate | Date | Status |
|---|---|---|
| G0 | 2 January | Passed on 2027-01-01. `test`, `gds`, precheck, and `gl_test` pass with 8x4 tiles. See `docs/PPA.md`. |
| G1 | 4 January | Passed in the model. The user approved the ISA. UART, SPI modes 0 to 3, and I2C operate as A, B, and REFEREE. SABOTEUR tests find the faults. |
| G2 | 8 January | Passed on 2027-01-02 (tag `submittable-1`, commit b332e1f). One engine: GDS, DRC, LVS, precheck, and the gate-level test pass in [run 53176724752](https://github.com/Srijit6/janus-asic/actions/runs/53176724752). The timing passes at all three corners. |
| G3 | | In progress on branch `two` |
| G4 to G6 | | Not started |

## Results (all simulated)

- Model, lockstep, and chip tests: see the CI job `test`.
- Random duality test: 10 000 programs (seeds 1000 to 10999), zero violations without a fault. Where a program has a
  usable event, one shifted edge gave the exact event, cause, and time error in both checking engines.
- Four defects put into the model by hand: the random and fault tests found three. The fourth (parity) was found only
  after a waveform check was added.

## Risks

1. One full CI run (GDS and precheck) takes about one hour for the template. A full design takes longer.
2. The slack at the slow corner is small: 0.14 ns of 16.6 ns.
   `submittable-1` also has six defects that a later review found (branch `two`, decision 29). Use it only if the layout with two engines fails.
3. Two engines: the trial with the old memory read port was not routable. A trial with the new port is necessary.

## Next step

1. Get a clean layout with two engines and the corrected RTL (branch `two`, gate G3).
