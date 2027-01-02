# Janus

Protocol emulator ASIC for the Jane Street competition (Tiny Tapeout, IHP CMOS5L, 8x4 tiles, 60 MHz).
Start each session from `docs/STATUS.md`. The semantics are in `docs/ISA.md`. Reasons are in `docs/DECISIONS.md`.

## Commands

- Model and assembler tests: `python3 -m pytest -q sw/tests`
- More random programs: `JANUS_SEED0=1000 JANUS_SEEDS=1250 python3 -m pytest -q sw/tests/test_duality.py` (run shards in parallel)
- Lockstep test, RTL against model: `python3 test/lockstep/run.py 8 50 0` (shards, programs for each shard, first seed)
- Chip test through the host port: `cd test && make clean && make && python3 -m cocotb_tools.check_results results.xml`
- Lint and synthesis check: `tools/lint.sh`
- All tests that the installed tools permit: `tools/check.sh`. All plots: `tools/plots.py --measure`
- Proofs: `python3 formal/run.py`. Outside bus models and sigrok: `python3 test/outside/run.py`. Defect test: `python3 tools/mutate.py`
- GDS, precheck, gate-level test: push to GitHub, then `gh run list -b dev`

## Rules

- The RTL is frozen (tag `rtl-freeze`). Do not change `src/` without a decision of the user.
- Write documents in ASD-STE100 Simplified Technical English style.
- Write the test before the RTL. Do not make a test weaker to get a pass.
- Show only results that a command in this repository can reproduce. Identify simulated results as simulated.
- RTL: one clock domain, reset all state with `rst_n`, no `initial` blocks, two-stage synchronizers.
- Ask the user before you make the repository public, submit, delete a tag, rewrite history, or spend money.
- Do not write the email address of the user in the repository.

## Current gate

See `docs/STATUS.md`.
