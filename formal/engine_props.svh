// Properties of one engine. They are inside the module, because they use its registers.
// The instruction input is free: the proof is for all programs, also for programs that the assembler rejects.
// P1, P2, P3, P7, and P8 are in docs/VERIFICATION.md.
// The task `facts` proves the facts about the registers (names `a_...`). Each other task assumes these facts, and proves its
// own properties for one line. This is correct, because the proof of the facts does not use the properties.

  // All state that gives the time and the value of an event (for P4 and P5). The log and its count are not here.
  assign f_state = {f_tx, f_rx, state, pc, settle, t, s1, s2, prev, oe, val, od, free, idle_free, cap, par, k, ctr, ptr, lsb, odd, mute,
                    void_w, alt_i, underflow, overflow, nviol, sb, s_driven, s_force, s_age, pend, page, old_pc, old_err, old_v,
                    f_armed, f_cnt, gl_on, gl_line, gl_delay, gl_width, line_oe, line_val, is_sat, is_due, is_gone, is_close,
                    is_late, is_early, gone_limit, r_cfg, r_addr, r_match, r_fault, r_farg, time_flat,
                    s_level, s_alt, s_quiet, s_inf, s_next, s_skip, s_glitch, s_z, s_mine, s_ab, s_vk, s_v, s_dv, s_xk, s_x,
                    s_capk, s_cap, s_side, s_set_act, s_rel_act, s_wtx, s_wrx, s_fat, s_idx, s_ref, s_set, s_target, s_pc,
                    s_at, s_min, s_max, fault_at};

`ifdef JANUS_PROPS
  reg f_past;
  initial f_past = 1'b0;
  always @(posedge clk) f_past <= 1'b1;
  always @* if (!f_past) assume (!rst_n);

  // Conditions of use (docs/ISA.md): the settings change only in a halted engine, and a start is a separate write.
  wire f_halted = state == S_HALT;
  always @* begin
    if (we && addr <= 5'h12) assume (f_halted);
    assume (!(we && start));
    if (op == OP_EDGE || op == OP_LEVEL || op == OP_ALT) assume (i_ref != 2'd3);  // encoding 3 is illegal
    if (state == S_RUN && op == OP_CFG) assume (sb == 4'd0);  // `cfg` is the first instruction
    // The alternatives of a choice follow each other, and a group has 4 at most
    if (state == S_RUN && alt_i != 2'd0) assume (op == OP_ALT && (alt_i != 2'd3 || i_last));
  end

  // The owner of the last event of each line, from the instruction only
  reg [3:0][1:0] g_own;
  // The slot is new, or its anchor changed: the drive time can be in the past
  reg [3:0] g_new;
  integer f;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      g_own <= 8'hFF;
      g_new <= 4'hF;
    end else begin
      if (state == S_RUN && op == OP_CFG && !done)
        for (f = 0; f < 4; f = f + 1) g_own[f] <= ir[4*f+2+:2] == 2'd1 ? 2'd0 : ir[4*f+2+:2] == 2'd2 ? 2'd1 : 2'd3;
      if (arm && !i_quiet) g_own[i_line] <= i_owner;
      for (f = 0; f < 4; f = f + 1)
        g_new[f] <= (arm && i_line == f[1:0]) || t_n[s_ref[f] == 2'd3 ? 2'd2 : s_ref[f]] != t_inc[s_ref[f] == 2'd3 ? 2'd2 : s_ref[f]];
    end
  function owns(input [1:0] o, input [1:0] r);  // role `r` is an owner
    owns = r != ROLE_REF && (o == OWN_AB || (o != OWN_NONE && o[0] == r[0]));
  endfunction

  genvar q;
  generate
    for (q = 0; q < 4; q = q + 1) begin : g_prop
      // ------------------------------------------------ reference values with wide numbers, from the slot fields
      wire signed [25:0] T = $signed({6'd0, tr[q]});
      wire signed [25:0] MIN = $signed({6'd0, s_min[q]});
      wire signed [25:0] MAX = $signed({6'd0, s_max[q]});
      wire signed [25:0] TOL = $signed({18'd0, tol});
      wire signed [25:0] GR = $signed({6'd0, grace});
      wire signed [25:0] AT = $signed({6'd0, s_fat[q] ? fault_at : s_at[q]});
      wire signed [25:0] now = T - 26'sd2;  // pin time of this cycle
      wire signed [25:0] pin = chg[q] ? now : now - $signed({23'd0, page[q]});  // pin time of the change: a new change has the age 0
      wire seen = chg[q] | pend[q];
      wire inside = pin >= MIN - TOL && (s_inf[q] || s_next[q] || pin <= MAX + TOL);
      wire checked = self_check || !s_mine[q];
      wire match = !s_vk[q] || lvl[q] == s_v[q];

      // Facts about the registers. The proof of one fact uses all facts of the cycle before (induction), and not the other
      // facts of the same cycle. The proofs of the properties use all facts.
      wire on = rst_n && f_past;
      wire act = on && sb[q];
      wire [15:0] fact;
      assign fact[0] = !on || (pend[q] == (page[q] != 3'd0));  // page
      assign fact[1] = !on || (f_halted || gone_limit == GR + TOL + 26'sd2);  // gone
      assign fact[2] = !act || (is_early[q] == (pin < MIN - TOL));  // early
      assign fact[3] = !act || (is_late[q] == (pin > MAX + TOL));  // late
      assign fact[4] = !act || (is_close[q] == (now >= MAX + TOL));  // close
      assign fact[5] = !act || (is_gone[q] == (T > MAX + $signed({4'd0, gone_limit})));  // exp
      assign fact[6] = !act || (s_quiet[q] || is_due[q] == (T + 26'sd1 >= AT));  // due (not used in a quiet slot)
      assign fact[7] = !act || (is_sat[q] == (tr[q] == TMAX));  // sat
      assign fact[8] = !act || (s_ref[q] != 2'd3);  // ref
      assign fact[9] = !act || (!(s_next[q] && !s_level[q]) && !(s_inf[q] && s_level[q]) && !(s_quiet[q] && !s_alt[q]));  // kind
      assign fact[10] = !act || (!s_mine[q] || owns(g_own[q], role));  // mine
      assign fact[11] = !act || (s_level[q] || s_alt[q] || (state == S_WAIT && (sb & ~s_level) == (4'd1 << q)));  // one
      assign fact[12] = !act || (s_level[q] || state == S_WAIT || (state == S_RUN && alt_i != 2'd0));  // group
      assign fact[13] = !act || (!(s_fat[q] && f_armed));  // fat
      assign fact[14] = !act || (!(s_set_act[q] || s_glitch[q]) || s_mine[q]);  // act
      assign fact[15] = !on || (!f_halted || (oe == 4'd0 && line_oe == 4'd0 && sb == 4'd0 && pend == 4'd0 && !gl_on));  // idle
`ifdef TASK_FACTS
      reg [15:0] g_ok;
      always @(posedge clk or negedge rst_n) if (!rst_n) g_ok <= ~0; else g_ok <= fact;
      always @* assume (&g_ok);
      always @* if (q == `LINE) a_fact: assert (&(fact | ~(`SEL)));
`else
      always @* assume (&fact);
`endif
      always @* if (rst_n && f_past) begin
`ifdef TASK_P12
        // P1. A push-pull line has a driver only while the last event of the line belongs to this side.
        p1_hold: assert (!(oe[q] && !od[q]) || owns(g_own[q], role));
        // P2. A referee drives nothing, also with a fault.
        p2_ref:  assert (role != ROLE_REF || (!line_oe[q] && !oe[q] && !gl_on));
`endif
      end

`ifdef TASK_P12
      // P1. The driver of a line starts only for an event (or an idle level) of this side.
      reg g_oe;
      always @(posedge clk or negedge rst_n) if (!rst_n) g_oe <= 1'b0; else g_oe <= oe[q];
      always @* if (rst_n && f_past) p1_start: assert (!(oe[q] && !g_oe) || owns(g_own[q], role));

`endif
`ifdef TASK_P3
      // P3. An edge that waits for nothing: no change before the programmed cycle, and the change in that cycle.
      wire pure = q == `LINE && sb[q] && s_set_act[q] && !s_alt[q] && !s_wtx[q] && !s_wrx[q] && !s_skip[q] && !s_driven[q];
      wire override = start || stop || halt_now || (vio && (act_stop || act_jump)) || (arm && i_mack) ||
                      (done && done_line == q);  // the other side was first, and this side joins
      always @* if (rst_n && f_past && pure) begin
        p3_first: assert (g_new[q] || T < AT);
        if (!override) begin
          if (T + 26'sd1 < AT) p3_before: assert (oe_n[q] == oe[q] && val_n[q] == val[q]);
          if (T + 26'sd1 == AT) p3_at: assert (oe_n[q] == (od[q] ? !s_dv[q] : 1'b1) && val_n[q] == (od[q] ? 1'b0 : s_dv[q]));
        end
      end

`endif
`ifdef TASK_P78
      // P7. A change of the other side that is out of its window sets a violation in the same cycle.
      // P8. A change in its window does not. The timer must not be at its limit (docs/ISA.md section 3).
      always @* if (q == `LINE && rst_n && f_past && tr[q] != TMAX && !start && !stop) begin
        if (sb[q] && !s_level[q] && !s_quiet[q] && !s_alt[q] && seen && match && checked) begin
          p7_edge: assert (inside || vio);
          p8_edge: assert (!inside || !(vio && v_line == q && (v_cause == C_EARLY || v_cause == C_LATE || v_cause == C_MISSING) && v_pc == s_pc[q]) );
        end
        if (sb[q] && s_level[q] && chg[q] && checked) begin
          p7_level: assert (inside || vio);
          p8_level: assert (!inside || !(vio && v_line == q && (v_cause == C_EARLY || v_cause == C_LATE || (v_cause == C_STRAY && !pend[q]))));
        end
        // A held change that is too early for the event is a stray change, if the line was not free. If a second change
        // occurs in the first cycle of the slot, the first change is always a stray change.
        if (sb[q] && s_level[q] && pend[q] && old_v && (chg[q] || !inside) && checked) p7_old: assert (vio);
        if (sb[q] && !s_level[q] && !s_quiet[q] && !s_alt[q] && !s_skip[q] && chg[q] && pend[q] && old_v) p7_two: assert (vio);
        if (sb[q] && !s_level[q] && !s_quiet[q] && chg[q] && !match && !done) p7_wrong: assert (vio);
      end
      // P7. A change with no window: an event must accept it in 7 cycles, or it sets a violation.
      always @* if (q == `LINE && rst_n && f_past && !start && !stop && !halt_now) begin
        if (chg[q] && !sb[q] && !pend[q] && (state == S_RUN || state == S_WAIT) && !vio && !(state == S_RUN && op == OP_CFG && !done))
          p7_held: assert (pend_n[q]);
        if (pend[q] && !sb[q] && page[q] == 3'd7 && !free[q]) p7_stray: assert (vio);
      end
`endif
    end
  endgenerate
`ifdef TASK_P12
  // A violation always counts, and the log stores it if it has space.
  reg [7:0] g_nv;
  reg g_vio;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) {g_nv, g_vio} <= 9'd0;
    else {g_nv, g_vio} <= {nviol, vio && !stop};
  always @* if (rst_n && f_past) p7_log: assert (q_vio == g_vio);
  always @* if (rst_n && f_past && g_vio) p7_count: assert (nviol != 8'd0 && (nviol == g_nv + 8'd1 || g_nv == 8'hFF));

`endif
`ifdef TASK_COVER
  always @(posedge clk) if (rst_n && f_past) begin
    c_early: cover (vio && v_cause == C_EARLY);
    c_late:  cover (vio && v_cause == C_LATE);
    c_stray: cover (vio && v_cause == C_STRAY && !sb[0] && !sb[1] && !sb[2] && !sb[3]);
    c_drive: cover (sb[0] && s_set_act[0] && !s_driven[0] && !g_new[0] && s_driven_n[0]);
  end
`endif
`endif
