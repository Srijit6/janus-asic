#!/bin/sh
# Run all tests. A check that needs a tool that is not installed is skipped, and the last lines tell this.
# Tools: Verilator and Yosys (lint), Icarus Verilog and test/requirements.txt (RTL tests), test/outside/requirements.txt and
# sigrok-cli (outside models), OSS CAD Suite (proofs). Layout, precheck, and the gate-level test run in GitHub Actions.
cd "$(dirname "$0")/.." || exit 1
fail=0 skip=""
run() { name=$1; shift; echo "== $name"; "$@" || { fail=1; echo "FAILED: $name"; }; }
have() { command -v "$1" >/dev/null 2>&1; }
pymod() { python3 -c "import $1" >/dev/null 2>&1; }
run "model, assembler, protocols, faults" python3 -m pytest -q sw/tests
if have verilator && have yosys; then run "lint" tools/lint.sh; else skip="$skip lint"; fi
if have iverilog && pymod cocotb; then
  run "RTL against the model" python3 test/lockstep/run.py 4 50 0
  run "chip through its pins" sh -c 'cd test && make clean >/dev/null && make >/dev/null 2>&1; python3 -m cocotb_tools.check_results results.xml'
  if have sigrok-cli && pymod cocotbext.i2c && pymod cocotbext.spi && pymod cocotbext.uart; then
    run "outside bus models and sigrok" python3 test/outside/run.py
  else skip="$skip outside"; fi
else skip="$skip lockstep chip outside"; fi
if have sby && have yices; then run "proofs" python3 formal/run.py; else skip="$skip proofs"; fi
[ -z "$skip" ] || echo "SKIPPED, because a tool is not installed:$skip"
[ $fail = 0 ] && echo "All checks that ran pass."
exit $fail
