# Status

Date: 2027-01-01. Branch: `dev`.

| Gate | Date | Status |
|---|---|---|
| G0 | 2 January | Passed on 2027-01-01. `test`, `gds`, precheck, and `gl_test` pass with 8x4 tiles. See `docs/PPA.md`. |
| G1 | 4 January | Passed in the model. The user approved the ISA. UART, SPI modes 0 to 3, and I2C operate as A, B, and REFEREE. SABOTEUR tests find the faults. |
| G2 | 8 January | In progress. The layout of commit 0b3934b is clean for DRC, LVS, and antenna. It fails only the setup time at the slow corner, by 4.44 ns. Branch `retime` shortens the longest paths. |
| G3 to G6 | | Not started |

## Results (all simulated)

- Model, lockstep, and chip tests: see the CI job `test`.
- Random duality test: 10 000 programs (seeds 1000 to 10999), zero violations without a fault. Where a program has a
  usable event, one shifted edge gave the exact event, cause, and time error in both checking engines.
- Four defects put into the model by hand: the random and fault tests found three. The fourth (parity) was found only
  after a waveform check was added.

## Risks

1. One full CI run (GDS and precheck) takes about one hour for the template. A full design takes longer.
2. The timing at 60 MHz after place and route is not closed. The slow corner fails by 4.44 ns.
3. Two engines: the trial with the old memory read port was not routable. A trial with the new port is necessary.

## Next step

1. Get a clean GDS, precheck, and gate-level test for one engine. Record `docs/PPA.md`. Set the tag `submittable-1`.
2. Connect engine 1 and do the loopback self-test (gate G3).
