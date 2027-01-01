# Status

Date: 2027-01-01. Branch: `dev`.

| Gate | Date | Status |
|---|---|---|
| G0 | 2 January | In progress. `test` and `docs` pass with 8x4 tiles. `gds`, precheck, and `gl_test` run in GitHub Actions run 53109275516. |
| G1 | 4 January | ISA draft 1 is written and waits for the user review. The model is not started. |
| G2 to G6 | | Not started |

## Results

- Template RTL test: 1 of 1 passes (simulated).
- ISA programs: examined as text only. No model has run them.

## Risks

1. CI minutes. A private repository has a monthly limit. Hardening a full 8x4 design can use hours for each run.
2. The edge-to-edge time of 5 cycles and the area are estimates until the RTL of one engine is hardened.

## Next step

1. Record the G0 result and the template PPA in `docs/PPA.md`.
2. Apply the user review to `docs/ISA.md`.
3. Write the Python model and the assembler. Run UART, SPI, and I2C in all roles.
