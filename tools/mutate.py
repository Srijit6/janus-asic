#!/usr/bin/env python3
"""Put known defects into the RTL, one at a time, and record which test finds each defect: mutate.py [jobs] [first] [last]

The order of the tests is: lockstep (20 seeds), chip tests, proofs. A defect that no test finds is a gap.
"""
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
E, C, S, F = "janus_engine.sv", "janus_core.sv", "janus_spi.v", "janus_fifo.v"
# (file, original text, defect, meaning)
DEFECTS = [
    (E, "compare[0] = held ? x < lo_held : x < lo;", "compare[0] = held ? x <= lo_held : x <= lo;", "EARLY limit is one cycle too strict"),
    (E, "compare[1] = held ? x > hi_held : x > hi;", "compare[1] = held ? x >= hi_held : x >= hi;", "LATE limit is one cycle too strict"),
    (E, "compare[2] = x >= hi;", "compare[2] = x > hi;", "a level closes one cycle late"),
    (E, "compare[3] = x > hi_gone;", "compare[3] = x >= hi_gone;", "MISSING comes one cycle early"),
    (E, "compare[4] = x + 23'sd1 >=", "compare[4] = x >=", "drive one cycle late"),
    (E, "compare[5] = tx == TMAX;", "compare[5] = 1'b0;", "no close at the limit of the timer"),
    (E, "compare[0] = held ? x < lo_held : x < lo;", "compare[0] = x < lo;", "a held change uses the time of now"),
    (E, "- 22'd2 - {19'd0, age[v_line]}", "- 22'd2", "the log ignores the age of a held change"),
    (E, "done_anchor = 20'd3 + {17'd0, age[l]};", "done_anchor = 20'd3;", "the anchor ignores the age of a held change"),
    (E, "? sat16(v_diff) : v_err", "? v_diff[15:0] : v_err", "no saturation of the time error"),
    (E, "page[l] == 3'd7", "page[l] == 3'd6", "a change is held for 6 cycles and not 7"),
    (E, "if (!i_mine && !i_quiet && oe[i_line] && !od[i_line]) oe_n[i_line] = 1'b0;", "", "a push-pull line is not released for the other side"),
    (E, "wire role_owner = role != ROLE_REF &&", "wire role_owner =", "a referee is an owner"),
    (E, "(!i_dv || (i_owner == OWN_AB && op == OP_EDGE))", "!i_dv", "no hold of SCL for a joint rise"),
    (E, "wire i_v = i_par ? par[i_side] ^ odd", "wire i_v = i_par ? par[i_side]", "odd parity is the same as even parity"),
    (E, "if (i_mack && role_owner) mute_n = mack_miss;", "", "a target that is not selected is not mute"),
    (E, "s_idx[l])", "2'd0)", "the tag does not select the alternative"),
    (E, "(s_wrx[l] && !rx_ok)", "1'b0", "`wait rx` does not wait"),
    (E, "if (ctr[ir[28]] == ir[27:20]) begin", "if (ctr[0] == ir[27:20]) begin", "both loops compare counter 0"),
    (E, "x_fault : x_at, x_min", "x_at : x_at, x_min", "a shift fault has no effect in the first cycle of a slot"),
    (E, "{{7{r_farg[15]}}, r_farg}", "{7'd0, r_farg}", "a negative shift is positive"),
    (E, "wire i_dv = i_v ^ f_flip;", "wire i_dv = i_v;", "a flip fault has no effect"),
    (E, "gl_width_n = 2'd3;", "gl_width_n = 2'd2;", "a glitch of 3 cycles"),
    (E, "if (vio && nviol != 8'hFF)", "if (vio)", "the count of violations returns to 0"),
    (E, "tx_pop = ir[28:27] != 2'd2 && !void_w;", "tx_pop = !void_w;", "`keep` deletes the word"),
    (E, "if (s_capk[l]) k_n = lvl[l];", "if (s_capk[l]) k_n = s_x[l];", "K is the expected value, not the value of the bus"),
    (E, "(~s_next | s_force)", "~s_next", "the last of two bits that close together is lost"),
    (E, "age[a] = chg[a] ? 3'd0 : page[a];", "age[a] = page[a];", "a second change has the time of the held change"),
    (E, "i_value[0] == lvl[i_line] && !pend_n[i_line]", "i_value[0] == (lvl[i_line] ^ pend_n[i_line])", "an alternative is not armed after a held change"),
    (E, "oe_n = 4'd0;\n        gl_on_n = 1'b0;", "oe_n = 4'd0;", "a glitch drives a mute engine"),
    (C, "assign pin_oe  = loopback ? 8'd0 : low | high;", "assign pin_oe  = low | high;", "the pins are driven in loopback"),
    (C, "assign level   = loopback ? ~low : pin_in;", "assign level   = pin_in;", "no loopback"),
    (C, "wire [7:0] low = e_low[0] | e_low[1];", "wire [7:0] low = e_low[0];", "engine 1 cannot pull a line low"),
    (C, "wire sel = addr[7:5] == {2'b10, e[0]};", "wire sel = addr[7:6] == 2'b10;", "a write to one engine changes both"),
    (C, "trig_arm & trig_in & ~trig_q", "trig_arm & trig_in", "the trigger is a level and not an edge"),
    (F, "assign full  = count[L];", "assign full  = count[L] | (&count[L-1:0]);", "the FIFO is full with one free word"),
    (F, "wire do_pop = pop & ~empty;", "wire do_pop = pop;", "a read of an empty FIFO changes its count"),
]


def run(i):
    f, old, new, what = DEFECTS[i] if i >= 0 else (E, "endmodule", "endmodule", "no defect")
    d = Path(tempfile.mkdtemp(prefix=f"janus_mut{i}_"))
    for n in ("src", "sw", "programs", "test", "formal"):
        shutil.copytree(ROOT / n, d / n, ignore=shutil.ignore_patterns("sim_build", "__pycache__", "*.fst", "results.xml"))
    p = d / "src" / f
    t = p.read_text()
    if t.count(old) != 1:
        return i, what, f"ERROR: the text occurs {t.count(old)} times"
    p.write_text(t.replace(old, new))
    tb = d / "test" / "tb.v"
    tb.write_text("\n".join(x for x in tb.read_text().splitlines() if "$dump" not in x))
    res = "NOT FOUND"
    for name, cmd in (("lockstep", "python3 test/lockstep/run.py 1 20 0"),
                      ("chip test", "cd test && make && python3 -m cocotb_tools.check_results results.xml"),
                      ("proof", "python3 formal/run.py 2 p12 state early_0 late_0 close_0 due_0 p3_0 p78_0")):
        try:
            bad = subprocess.run(cmd, shell=True, cwd=d, capture_output=True, timeout=900).returncode != 0
        except subprocess.TimeoutExpired:
            bad = True
        if bad:
            res = name
            break
    shutil.rmtree(d, ignore_errors=True)
    return i, what, res


jobs, a, b = [int(x) for x in sys.argv[1:] + [str(os.cpu_count() // 2), "0", str(len(DEFECTS))][len(sys.argv) - 1:]]
found = 0
with ThreadPoolExecutor(jobs) as pool:
    good = pool.submit(run, -1)                 # no defect: all tests must pass
    for i, what, res in pool.map(run, range(a, min(b, len(DEFECTS)))):
        found += not res.startswith(("NOT", "ERROR"))
        print(f"{i:2}  {res:10} {what}", flush=True)
print(f"found: {found} of {min(b, len(DEFECTS)) - a}")
if good.result()[2] != "NOT FOUND":
    sys.exit("this result is not valid: without a defect, this test fails: " + good.result()[2])
