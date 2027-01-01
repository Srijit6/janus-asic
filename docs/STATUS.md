# Status

Date: 2027-01-01. Branch: `dev`.

| Gate | Date | Status |
|---|---|---|
| G0 | 2 January | Passed on 2027-01-01. `test`, `gds`, precheck, and `gl_test` pass with 8x4 tiles. See `docs/PPA.md`. |
| G1 | 4 January | Passed in the model. The user approved the ISA. UART, SPI modes 0 to 3, and I2C operate as A, B, and REFEREE. SABOTEUR tests find the faults. |
| G2 to G6 | | Not started |

## Results (all simulated, Python model)

- `python3 -m pytest -q sw/tests`: see the CI job `test`.
- Random duality test: 10 000 programs (seeds 1000 to 10999), zero violations without a fault. Where a program has a
  usable event, one shifted edge gave the exact event, cause, and time error in both checking engines.
- Four defects put into the model by hand: the random and fault tests found three. The fourth (parity) was found only
  after a waveform check was added.

## Risks

1. One full CI run (GDS and precheck) takes about one hour for the template. A full design takes longer.
2. The edge-to-edge time of 5 cycles and the area are estimates until the RTL of one engine is hardened.

## Next step

1. Repeat the G0 run on the public repository. The first run was deleted because it showed a private email address.
2. Write the RTL of one engine and its lockstep test against the model.
