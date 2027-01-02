# Use of AI

| Date | AI work (Claude Code, Claude Opus 5.6) | Human work |
|---|---|---|
| 2027-01-01 | Set up the template for 8x4 tiles. Wrote ISA draft 1 and the decision record. | Supplied the project prompt: the contract idea, the four roles, the mandatory semantics, the gates, and the verification plan. |
| 2027-01-01 | Wrote the model, the assembler, the programs, and their tests. | Reviewed and approved the ISA. Decided to publish the repository. |
| 2027-01-01 | Wrote the RTL, the lockstep test, and the chip tests. A second AI agent reviewed the RTL against the ISA and found 12 defects or unclear rules. | Asked for the GDS. |
| 2027-01-02 | Shortened the longest paths and corrected the wire load of the layout tool. Connected engine 1 and the loopback. Wrote the proofs, the defect test, the margin sweep, the tests with outside bus models and sigrok, and the verification document. A third AI agent reviewed the RTL again and found 6 more defects. | Decided to continue through all gates, and selected the style of the README. |
| 2027-01-02 | Found why the layout with two engines was too slow, and corrected it (`docs/PPA.md`). Froze the RTL. Wrote five new protocols and their tests. Wrote the README and the final documents. | Approved the merge into `main` after all checks pass. Submits the entry. |
