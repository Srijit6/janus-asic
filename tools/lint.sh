#!/bin/sh
# Lint, and the synthesis check that the GDS flow makes. Both must be clean.
set -e
cd "$(dirname "$0")/../src"
F=$(sed -n 's/^    - "\(.*v\)"$/\1/p' ../info.yaml | tr '\n' ' ')
verilator --lint-only -DJANUS_SIM -Wno-LATCH -Wall -Wno-DECLFILENAME -Wno-UNUSEDSIGNAL -Wno-SYNCASYNCNET --top-module tt_um_srijit6_janus $F
yosys -q -p "read_verilog -sv -lib ../tools/cells.v; read_verilog -sv $F; hierarchy -check -top tt_um_srijit6_janus; proc; check -assert; select -assert-none t:\$dlatch" >/dev/null
echo "lint: clean"
