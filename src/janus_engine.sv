/* SPDX-License-Identifier: Apache-2.0 */
`default_nettype none

// One Janus engine. The semantics are in docs/ISA.md; the cycle rules are in its section 11.
//
// The program memory is outside. `pc_next` is its read address, and `ir` is the word at `pc`.
module janus_engine (
    input  wire        clk,
    input  wire        rst_n,
    // Host register port
    input  wire        start,
    input  wire        stop,
    input  wire        we,
    input  wire        re,
    input  wire [ 4:0] addr,
    input  wire [31:0] wdata,
    output reg  [31:0] rdata,
    // Program memory
    output wire [ 6:0] pc_next,
    input  wire [31:0] ir,
    // Logical lines. line_in is asynchronous.
    input  wire [ 3:0] line_in,
    output reg  [ 3:0] line_oe,
    output reg  [ 3:0] line_val,
    output wire [11:0] pin_sel,
    // Status
    output wire        running,
    output wire        violated,
    output wire        rx_ready,
    output wire        tx_space,
    output reg         mark_pulse
`ifdef JANUS_FORMAL
    , output wire [`JANUS_FSTATE-1:0] f_state
`endif
);
  // Instruction set (docs/ISA.md section 8)
  localparam OP_HALT = 3'd0, OP_EDGE = 3'd1, OP_LEVEL = 3'd2, OP_ALT = 3'd3;
  localparam OP_LOOP = 3'd4, OP_BR = 3'd5, OP_WORD = 3'd6, OP_CFG = 3'd7;
  localparam V_DATA = 3'd2, V_NDATA = 3'd3, V_ACK = 3'd4, V_MACK = 3'd5, V_PAR = 3'd6, V_Z = 3'd7;
  localparam OWN_AB = 2'd2, OWN_NONE = 2'd3;
  localparam ROLE_REF = 2'd2;  // 0 is A, 1 is B
  localparam C_EARLY = 3'd1, C_LATE = 3'd2, C_MISSING = 3'd3, C_STRAY = 3'd4, C_VALUE = 3'd5, C_CONTEND = 3'd6;
  localparam F_SHIFT = 3'd1, F_FLIP = 3'd2, F_MISSING = 3'd3, F_GLITCH = 3'd4;
  localparam S_HALT = 2'd0, S_SETTLE = 2'd1, S_RUN = 2'd2, S_WAIT = 2'd3;
  localparam [19:0] TMAX = 20'hFFFFF;

  // ---------------------------------------------------------------- host registers
  reg [24:0] r_cfg;
  reg [15:0] r_time[1:14];  // flip-flops: these times are the start of the longest paths
  reg [13:0] r_addr;
  reg [15:0] r_match;
  reg [17:0] r_fault;  // {count, pc, kind}
  reg [15:0] r_farg;

  wire [1:0] role = r_cfg[1:0];
  wire self_check = r_cfg[2];
  wire act_stop = r_cfg[3];  // on a violation: stop
  wire act_jump = r_cfg[4];  // on a violation: jump to the recovery address
  wire [7:0] tol = r_cfg[24:17];
  assign pin_sel = r_cfg[16:5];

  integer i;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      r_cfg   <= {8'd0, 12'o3210, 5'd2};  // REFEREE: drives nothing
      r_addr  <= 0;
      r_match <= 0;
      r_fault <= 0;
      r_farg  <= 0;
      for (i = 1; i < 15; i = i + 1) r_time[i] <= 0;
    end else if (we) begin
      if (addr == 5'h00) r_cfg <= wdata[24:0];
      for (i = 1; i < 15; i = i + 1) if (addr == i[4:0]) r_time[i] <= wdata[15:0];
      if (addr == 5'h0F) r_addr <= wdata[13:0];
      if (addr == 5'h10) r_match <= wdata[15:0];
      if (addr == 5'h11) r_fault <= wdata[17:0];
      if (addr == 5'h12) r_farg <= wdata[15:0];
    end

  function [19:0] expand(input [15:0] e);
    expand = e[15] ? {e[14:0], 5'd0} : {5'd0, e[14:0]};
  endfunction

  wire [255:0] time_flat;
  genvar g;
  generate
    for (g = 1; g < 15; g = g + 1) begin : g_time
      assign time_flat[16*g+:16] = r_time[g];
    end
  endgenerate
  assign time_flat[15:0] = 16'd0;
  assign time_flat[255:240] = 16'd0;
  wire [19:0] grace = expand(r_time[14]);
  reg [21:0] gone_limit;  // grace + tolerance + 2; a register, because it is the start of a long path
  always @(posedge clk or negedge rst_n)
    if (!rst_n) gone_limit <= 22'd2;
    else gone_limit <= {2'b00, grace} + {14'd0, tol} + 22'd2;

  // ---------------------------------------------------------------- FIFOs
  wire [9:0] tx_word, rx_word;
  wire tx_empty, rx_empty, tx_full, rx_full;
  wire [3:0] tx_count, rx_count;
  reg tx_pop, rx_push;
  reg [9:0] rx_din;
  wire tx_ok = ~tx_empty;
  wire rx_ok = ~rx_full;

`ifdef JANUS_FORMAL
  wire [99:0] f_tx, f_rx;
`endif
  janus_fifo #(.W(10), .L(3), .REG(1), .LATCH(1)) u_tx (
      .clk(clk), .rst_n(rst_n), .flush(stop),
      .push(we && addr == 5'h13), .din(wdata[9:0]), .pop(tx_pop),
      .dout(tx_word), .full(tx_full), .empty(tx_empty), .count(tx_count)
`ifdef JANUS_FORMAL
      , .f_state(f_tx)
`endif
  );
  janus_fifo #(.W(10), .L(3)) u_rx (
      .clk(clk), .rst_n(rst_n), .flush(stop),
      .push(rx_push), .din(rx_din), .pop(re && addr == 5'h14),
      .dout(rx_word), .full(rx_full), .empty(rx_empty), .count(rx_count)
`ifdef JANUS_FORMAL
      , .f_state(f_rx)
`endif
  );

  // ---------------------------------------------------------------- engine state
  reg [1:0] state, state_n;
  reg [6:0] pc, pc_n;
  reg [2:0] settle, settle_n;
  reg [2:0][19:0] t, t_n;
  reg [3:0] s1, s2, prev;
  reg [3:0] oe, oe_n, val, val_n, od, od_n, free, free_n, idle_free, idle_free_n;
  reg [1:0][7:0] cap, cap_n;
  reg [1:0] par, par_n;
  reg k, k_n;
  reg [1:0][7:0] ctr, ctr_n;
  reg [2:0] ptr, ptr_n;
  reg lsb, lsb_n, odd, odd_n, mute, mute_n;
  reg void_w, void_n;  // the word started with an empty transmit FIFO: send ones, and keep a later word
  reg [1:0] alt_i, alt_i_n;
  reg underflow, underflow_n, overflow, overflow_n;
  reg [7:0] nviol;

  // Window slots, one for each line
  reg [3:0] sb, sb_n;  // busy
  reg [3:0] s_level, s_alt, s_quiet, s_inf, s_next, s_skip, s_glitch, s_z, s_mine, s_ab;
  reg [3:0] s_driven, s_driven_n;
  reg [3:0] s_force, s_force_n;  // close now: the capture was busy in the cycle of the closing edge
  reg [3:0] s_vk, s_v, s_dv;  // expected level for the edge or own level, and driven level
  reg [3:0] s_xk, s_x;  // checked constant
  reg [3:0] s_capk, s_cap, s_side;
  reg [3:0] s_set_act, s_rel_act, s_wtx, s_wrx, s_fat;
  reg [3:0][1:0] s_idx, s_ref, s_set;
  reg [3:0][6:0] s_target, s_pc;
  reg [3:0][19:0] s_at, s_min, s_max;
  reg [3:0][11:0] s_age, s_age_n;
  reg [19:0] fault_at;
  // A change with no open window is held for 7 cycles. An event that issues in this time examines it.
  reg [3:0] pend, pend_n;
  reg [3:0][2:0] page, page_n;  // cycles since the held change
  reg [6:0] old_pc, old_pc_n;  // log data if the next event does not accept the held change
  reg [12:0] old_err, old_err_n;
  reg old_v, old_v_n;  // 0: the line was free, so the held change is not a stray change

  // Fault unit
  reg f_armed, f_armed_n;
  reg [7:0] f_cnt, f_cnt_n;
  reg gl_on, gl_on_n;
  reg [1:0] gl_line, gl_line_n;
  reg [14:0] gl_delay, gl_delay_n;
  reg [1:0] gl_width, gl_width_n;

  // ---------------------------------------------------------------- slot arithmetic
  wire [3:0] lvl = s2;
  wire [3:0] chg = s2 ^ prev;
  // Age of the change that a slot examines. A second change in the first cycle of a slot replaces the held change.
  reg [3:0][2:0] age;
  always @* begin : change_age
    integer a;
    for (a = 0; a < 4; a = a + 1) age[a] = chg[a] ? 3'd0 : page[a];
  end
  reg [3:0][19:0] tr;  // anchor timer of the slot
  always @* begin : slot_time
    integer a;
    for (a = 0; a < 4; a = a + 1) tr[a] = s_ref[a] == 2'd0 ? t[0] : s_ref[a] == 2'd1 ? t[1] : t[2];
  end

  // Value of an anchor that this slot sets to its scheduled time. `at` of a quiet slot is its `max`.
  reg [3:0][19:0] slot_anchor;
  always @* begin : slot_set
    integer a;
    for (a = 0; a < 4; a = a + 1) slot_anchor[a] = clamp20({3'd0, tr[a]} - {3'd0, s_at[a]} + 23'd1);
  end

  // The comparisons of a slot are registers. They are calculated one cycle before, from the next values of the timers
  // and of the slot. Thus the comparison and the decision are not in the same clock cycle, and the behavior is the same
  // as with comparisons of the present values.
  reg [3:0] is_early, is_late, is_close, is_gone, is_due, is_sat;
  reg arm;
  // Timer `tx` against the limits of a slot. The limits do not use the timer, and `tx` has only one comparison, because
  // `tx` is late in the cycle. `held` tells that a change is held; `pg` is its age.
  function [5:0] compare(input [19:0] tx, input held, input [2:0] pg, input [19:0] at, input [19:0] mn,
                         input [19:0] mx, input [7:0] tl, input [21:0] gone);
    reg signed [22:0] x, lo, lo_held, hi, hi_held, hi_gone;
    begin
      x = $signed({3'd0, tx});
      lo = $signed({3'd0, mn}) - $signed({15'd0, tl}) + 23'sd2;
      lo_held = lo + $signed({20'd0, pg});
      hi = $signed({3'd0, mx}) + $signed({15'd0, tl}) + 23'sd2;
      hi_held = hi + $signed({20'd0, pg});
      hi_gone = $signed({3'd0, mx}) + $signed({1'b0, gone});
      compare[0] = held ? x < lo_held : x < lo;  // early
      compare[1] = held ? x > hi_held : x > hi;  // late
      compare[2] = x >= hi;  // close
      compare[3] = x > hi_gone;  // gone
      compare[4] = x + 23'sd1 >= $signed({3'd0, at});  // due
      compare[5] = tx == TMAX;  // at the limit
    end
  endfunction

  function [15:0] sat16(input signed [21:0] x);
    sat16 = (x > 22'sd32767) ? 16'h7FFF : (x < -22'sd32768) ? 16'h8000 : x[15:0];
  endfunction
  function [19:0] clamp20(input signed [22:0] x);
    clamp20 = x[22] ? 20'd0 : (x[21:20] != 0) ? TMAX : x[19:0];
  endfunction
  function [7:0] rev8(input [7:0] x);
    rev8 = {x[0], x[1], x[2], x[3], x[4], x[5], x[6], x[7]};
  endfunction

  // ---------------------------------------------------------------- instruction fields
  wire [2:0] op = ir[31:29];
  wire is_alt = op == OP_ALT;
  wire is_ev = op == OP_EDGE || op == OP_LEVEL;
  wire [1:0] i_owner = is_alt ? {1'b0, ir[28]} : ir[28:27];
  wire [1:0] i_line = is_alt ? ir[27:26] : ir[26:25];
  wire [2:0] i_value = is_alt ? {2'b00, ir[25]} : ir[24:22];
  wire i_quiet = is_alt & ir[24];
  wire i_last = ir[23];
  wire [1:0] i_ref = is_alt ? ir[22:21] : ir[21:20];
  wire [1:0] i_set = is_alt ? ir[20:19] : ir[19:18];
  wire i_wrx = is_ev & ir[17];
  wire i_wtx = is_ev & ir[16];
  wire [3:0] i_at = is_alt ? ir[18:15] : ir[15:12];
  wire [3:0] i_min = is_alt ? ir[14:11] : ir[11:8];
  wire [3:0] i_max = is_alt ? ir[10:7] : ir[7:4];
  wire [6:0] i_target = ir[6:0];
  wire [19:0] x_at = expand(time_flat[16*i_at+:16]);
  wire [19:0] x_min = expand(time_flat[16*i_min+:16]);
  wire [19:0] x_max = expand(time_flat[16*i_max+:16]);
  wire [19:0] x_tr = i_ref == 2'd0 ? t[0] : i_ref == 2'd1 ? t[1] : t[2];

  wire i_const = is_alt || i_value[2:1] == 2'b00;
  wire i_data = !is_alt && i_value == V_DATA;
  wire i_ndata = !is_alt && i_value == V_NDATA;
  wire i_ack = !is_alt && (i_value == V_ACK || i_value == V_MACK);
  wire i_mack = !is_alt && i_value == V_MACK;
  wire i_par = !is_alt && i_value == V_PAR;
  wire i_z = !is_alt && i_value == V_Z;
  wire i_side = i_owner == OWN_AB ? 1'b0 : i_owner[0];

  // This engine is an owner of the event (without the mute condition)
  wire role_owner = role != ROLE_REF && i_owner != OWN_NONE && (i_owner == OWN_AB || i_owner[0] == role[0]);
  wire word_mine = role != ROLE_REF && !mute && ir[26] == role[0];
  wire [7:0] mack_byte = lsb ? rev8(cap[~i_side]) : cap[~i_side];
  wire [7:0] br_byte = cap[ir[26]];
  wire mack_miss = |((mack_byte ^ r_match[7:0]) & r_match[15:8]);
  wire tx_none = tx_empty | void_w;
  wire tx_bit = tx_word[{1'b0, lsb ? ptr : ~ptr}];
  wire i_mine = role_owner && !i_quiet && (i_mack ? !mack_miss : !mute);
  // Value that the owner gives, and if it is known to this engine
  wire i_vk = i_const || i_par || (i_mine && (i_data || i_ndata)) || (i_ack && role_owner);
  wire i_v = i_par ? par[i_side] ^ odd : i_ack ? !rx_ok : i_data ? (tx_none | tx_bit) :
             i_ndata ? ~(tx_none | tx_bit) : i_value[0];
  // Fault on this event
  wire f_match = f_armed && r_fault[9:3] == pc && i_mine;
  wire f_hit = f_match && f_cnt == 0;
  wire f_flip = f_hit && r_fault[2:0] == F_FLIP && op == OP_LEVEL && i_vk;
  wire f_skip = f_hit && r_fault[2:0] == F_MISSING;
  wire i_dv = i_v ^ f_flip;
  wire act_set = i_mine && !i_z;

  // ---------------------------------------------------------------- next state
  reg [3:0] busy0;
  reg timed_level, set_pending, done, done_alt, halt_now;
  reg [1:0] done_line, done_set;
  reg [19:0] done_anchor;
  reg [6:0] done_target;
  reg [1:0] captured;
  reg vio;
  reg [1:0] v_line;
  reg [2:0] v_cause;
  reg [6:0] v_pc;
  reg [15:0] v_err;
  reg v_time, v_late;  // the time error is not `v_err`, but the pin time of the change minus `min` or `max`
  reg [2:0][19:0] t_inc;
  reg close;
  integer l, m;

  // Record the first violation of this cycle only
  task violation(input [1:0] line, input [2:0] cause, input [15:0] err);
    violation_at(line, cause, err, s_pc[line]);
  endtask
  task violation_at(input [1:0] line, input [2:0] cause, input [15:0] err, input [6:0] at_pc);
    if (!vio) begin
      vio = 1'b1;
      v_line = line;
      v_cause = cause;
      v_pc = at_pc;
      v_err = err;
    end
  endtask
  task violation_time(input [1:0] line, input late);
    if (!vio) begin
      v_time = 1'b1;
      v_late = late;
    end
    violation(line, late ? C_LATE : C_EARLY, 16'd0);
  endtask

  always @* begin
    state_n = state;
    pc_n = pc;
    settle_n = settle;
    oe_n = oe;
    val_n = val;
    od_n = od;
    free_n = free;
    idle_free_n = idle_free;
    cap_n = cap;
    par_n = par;
    k_n = k;
    ctr_n = ctr;
    ptr_n = ptr;
    lsb_n = lsb;
    odd_n = odd;
    mute_n = mute;
    void_n = void_w;
    alt_i_n = alt_i;
    underflow_n = underflow;
    overflow_n = overflow;
    sb_n = sb;
    s_driven_n = s_driven;
    s_force_n = s_force;
    s_age_n = s_age;
    f_armed_n = f_armed;
    f_cnt_n = f_cnt;
    pend_n = pend;
    page_n = page;
    old_pc_n = old_pc;
    old_err_n = old_err;
    old_v_n = old_v;
    tx_pop = 1'b0;
    rx_push = 1'b0;
    rx_din = 10'd0;
    mark_pulse = 1'b0;
    arm = 1'b0;
    halt_now = 1'b0;
    vio = 1'b0;
    v_line = 2'd0;
    v_cause = 3'd0;
    v_pc = 7'd0;
    v_err = 16'd0;
    v_time = 1'b0;
    v_late = 1'b0;
    done = 1'b0;
    done_alt = 1'b0;
    done_line = 2'd0;
    done_set = 2'd0;
    done_anchor = 20'd0;
    done_target = 7'd0;
    captured = 2'b00;
    close = 1'b0;
    busy0 = sb;
    timed_level = |(sb & s_level & (~s_next | s_force));  // `s_force`: the last bit is not in `cap` yet
    set_pending = 1'b0;
    for (l = 0; l < 4; l = l + 1)
      if (sb[l] && s_level[l] && s_set[l] != 0 && (s_set[l] - 2'd1 == i_ref || s_set[l] == i_set)) set_pending = 1'b1;
    for (m = 0; m < 3; m = m + 1) t_inc[m] = (t[m] == TMAX) ? TMAX : t[m] + 20'd1;
    t_n = t_inc;

    // Glitch generator
    gl_on_n = gl_on;
    gl_line_n = gl_line;
    gl_delay_n = gl_delay;
    gl_width_n = gl_width;
    if (gl_on) begin
      if (gl_delay != 0) gl_delay_n = gl_delay - 15'd1;
      else begin
        gl_width_n = gl_width - 2'd1;
        if (gl_width == 0) gl_on_n = 1'b0;
      end
    end

    // Output drivers
    for (l = 0; l < 4; l = l + 1)
      if (sb[l] && !s_driven[l] && is_due[l] &&
          !(s_set_act[l] && ((s_alt[l] && !(tx_ok && tx_word[9:8] == s_idx[l])) ||
                             (s_wtx[l] && !tx_ok) || (s_wrx[l] && !rx_ok)))) begin
        s_driven_n[l] = 1'b1;
        if (s_set_act[l] && !s_skip[l]) begin
          oe_n[l]  = od[l] ? ~s_dv[l] : 1'b1;
          val_n[l] = od[l] ? 1'b0 : s_dv[l];
        end else if (s_rel_act[l]) oe_n[l] = 1'b0;
        if (s_glitch[l]) begin
          gl_on_n = 1'b1;
          gl_line_n = l[1:0];
          gl_delay_n = r_farg[14:0];
          gl_width_n = 2'd3;
        end
      end

    // Edges and choices
    for (l = 0; l < 4; l = l + 1)
      if (sb[l] && !s_level[l] && !done) begin
        if (s_quiet[l]) begin
          if (is_close[l] || is_sat[l]) begin
            done = 1'b1;
            done_line = l[1:0];
            done_anchor = slot_anchor[l];
          end
        end else if ((chg[l] || pend[l]) && (!s_vk[l] || lvl[l] == s_v[l])) begin
          if (chg[l] && pend[l] && old_v) violation_at(l[1:0], C_STRAY, {3'd0, old_err}, old_pc);
          if (self_check || !s_mine[l]) begin
            if (is_early[l]) violation_time(l[1:0], 1'b0);
            else if (!s_inf[l] && is_late[l]) violation_time(l[1:0], 1'b1);
          end
          done = 1'b1;
          done_line = l[1:0];
          done_anchor = 20'd3 + {17'd0, age[l]};
          if (!s_driven_n[l] && !s_alt[l] && !s_skip[l]) begin  // the other side was first: join now
            if (s_set_act[l]) begin
              oe_n[l]  = od[l] ? ~s_dv[l] : 1'b1;
              val_n[l] = od[l] ? 1'b0 : s_dv[l];
            end else if (s_rel_act[l]) oe_n[l] = 1'b0;
          end
          if (s_cap[l]) begin
            cap_n[s_side[l]] = (cap[s_side[l]] << 1) | {7'd0, lvl[l]};
            par_n[s_side[l]] = par[s_side[l]] ^ lvl[l];
            captured[s_side[l]] = 1'b1;
          end
        end else if (s_skip[l] && s_driven_n[l]) begin
          done = 1'b1;
          done_line = l[1:0];
          done_anchor = 20'd0;
        end else if (!s_inf[l] && (is_gone[l] || is_sat[l])) begin
          if (s_alt[l]) begin  // this alternative cannot occur now
            sb_n[l] = 1'b0;
            s_age_n[l] = 12'd0;
          end else begin
            violation(l[1:0], C_MISSING, grace > 20'd32767 ? 16'h7FFF : grace[15:0]);
            done = 1'b1;
            done_line = l[1:0];
            done_anchor = 20'd3;
          end
        end
      end

    // Levels, and changes with no open window
    for (l = 0; l < 4; l = l + 1) begin
      pend_n[l] = 1'b0;
      if (busy0[l] && s_level[l]) begin
        if (pend[l] && (chg[l] || is_early[l]) && old_v) violation_at(l[1:0], C_STRAY, {3'd0, old_err}, old_pc);
        if (chg[l] && is_early[l] && (self_check || !s_mine[l])) violation_time(l[1:0], 1'b0);
        if ((chg[l] || pend[l]) && !s_next[l] && is_late[l] && (self_check || !s_mine[l]))
          violation_time(l[1:0], 1'b1);
        close = (s_next[l] ? done : is_close[l] || is_sat[l]) || s_force[l];
        if (close && s_cap[l] && captured[s_side[l]]) begin
          close = 1'b0;
          s_force_n[l] = 1'b1;
        end
        if (close) begin
          if (s_capk[l]) k_n = lvl[l];
          if (s_cap[l]) begin
            cap_n[s_side[l]] = (cap[s_side[l]] << 1) | {7'd0, lvl[l]};
            par_n[s_side[l]] = par[s_side[l]] ^ lvl[l];
            captured[s_side[l]] = 1'b1;
          end
          if (s_xk[l] && lvl[l] != s_x[l] && (self_check || !s_mine[l])) violation(l[1:0], C_VALUE, 16'd0);
          if (s_mine[l] && s_vk[l] && !s_ab[l] && lvl[l] != s_v[l]) violation(l[1:0], C_CONTEND, 16'd0);
          if (s_set[l] != 0)
            t_n[s_set[l]-2'd1] = slot_anchor[l];
          sb_n[l] = 1'b0;
          s_age_n[l] = 12'd0;
          free_n[l] = s_z[l];
        end
      end else if (busy0[l]) begin
        if (!(done && done_line == l[1:0])) begin
          if (chg[l]) violation(l[1:0], C_STRAY, 16'd0);
          else if (pend[l] && old_v) violation_at(l[1:0], C_STRAY, {3'd0, old_err}, old_pc);
        end
      end else if (pend[l]) begin
        if (chg[l] && free[l]) pend_n[l] = 1'b1;  // after `z`, only the last change is important
        else if (chg[l] || page[l] == 3'd7) begin
          if (!free[l]) violation(l[1:0], C_STRAY, {4'd0, s_age[l]} + 16'd1 - {13'd0, page[l]});
        end else pend_n[l] = 1'b1;
      end else if (chg[l] && (state == S_RUN || state == S_WAIT)) pend_n[l] = 1'b1;
      page_n[l] = !pend_n[l] ? 3'd0 : chg[l] ? 3'd1 : page[l] + 3'd1;
      if (!busy0[l]) s_age_n[l] = (s_age[l] == 12'hFFF) ? 12'hFFF : s_age[l] + 12'd1;
    end

    if (done) begin
      done_alt = s_alt[done_line];
      done_set = s_set[done_line];
      done_target = s_target[done_line];
      if (done_set != 0)
        t_n[done_set-2'd1] = done_anchor;
      for (l = 0; l < 4; l = l + 1)
        if (sb_n[l] && !s_level[l]) begin
          sb_n[l] = 1'b0;
          s_age_n[l] = 12'd0;
        end
      state_n = S_RUN;
      if (done_alt) begin
        pc_n = done_target;
        alt_i_n = 2'd0;
      end
    end else if (state == S_WAIT) begin
      if ((sb_n & ~s_level) == 0) begin  // no alternative can occur
        violation_at(2'd0, C_MISSING, 16'd0, pc - 7'd1);
        state_n = S_RUN;
        alt_i_n = 2'd0;
      end
    end else if (state == S_SETTLE) begin
      settle_n = settle - 3'd1;
      if (settle == 0) begin
        state_n = S_RUN;
        free_n  = idle_free;
      end
    end else if (state == S_RUN) begin
      case (op)
        OP_HALT: halt_now = !timed_level && (pend_n & ~free_n) == 0 && !(vio && act_jump);  // the recovery jump has priority
        OP_CFG: begin
          lsb_n = ir[16];
          odd_n = ir[17];
          for (l = 0; l < 4; l = l + 1) begin
            od_n[l] = ir[4*l];
            val_n[l] = ir[4*l] ? 1'b0 : ir[4*l+1];
            oe_n[l] = role != ROLE_REF && !mute && (role[0] ? ir[4*l+2+:2] == 2'd2 : ir[4*l+2+:2] == 2'd1) &&
                      (!ir[4*l] || !ir[4*l+1]);
            idle_free_n[l] = ir[4*l+2+:2] == 2'd0;
          end
          free_n = 4'hF;
          pend_n = 4'd0;
          page_n = 12'd0;
          state_n = S_SETTLE;
          settle_n = 3'd7;
          pc_n = pc + 7'd1;
        end
        OP_LOOP:
        if (ctr[ir[28]] == ir[27:20]) begin
          ctr_n[ir[28]] = 8'd0;
          pc_n = pc + 7'd1;
        end else begin
          ctr_n[ir[28]] = ctr[ir[28]] + 8'd1;
          pc_n = i_target;
        end
        OP_BR:
        if (ir[28]) pc_n = i_target;
        else if (!timed_level) pc_n = ((ir[27] ? k : br_byte[ir[25:23]]) == ir[22]) ? i_target : pc + 7'd1;
        OP_WORD:
        if (!timed_level) begin
          pc_n = pc + 7'd1;
          if (ir[28:27] == 2'd3) begin
            mark_pulse = 1'b1;
            rx_push = !mute;
            rx_din = {2'd2, ir[25:18]};
          end else begin
            if (word_mine) begin
              tx_pop = ir[28:27] != 2'd2 && !void_w;
              void_n = 1'b0;
              ptr_n  = 3'd0;
            end else if (ir[28:27] == 2'd0) begin
              rx_push = !mute;
              rx_din  = {1'b0, ir[26], lsb ? rev8(cap[ir[26]]) : cap[ir[26]]};
            end
            par_n[ir[26]] = 1'b0;
          end
          if (rx_push && rx_full) overflow_n = 1'b1;
        end
        default:  // EDGE, LEVEL, ALT
        if (!set_pending) begin
          if (op == OP_EDGE && i_owner == OWN_NONE) begin
            if ({2'b00, x_tr} >= {2'b00, x_at} + 22'd2) begin
              if (i_set != 0)
                t_n[i_set-2'd1] = clamp20({3'd0, x_tr} - {3'd0, x_at} + 23'd1);
              pc_n = pc + 7'd1;
            end
          end else if (!sb[i_line] && !(op == OP_LEVEL && (i_ack || i_par) && timed_level)) begin
            pc_n = pc + 7'd1;
            if (op == OP_EDGE || (is_alt && i_last)) state_n = S_WAIT;
            if (is_alt) alt_i_n = alt_i + 2'd1;
            arm = !(is_alt && !i_quiet && i_value[0] == lvl[i_line] && !pend_n[i_line]);
          end
        end
      endcase
    end

    // Arm the window slot of the line
    if (arm) begin
      sb_n[i_line] = 1'b1;
      if (i_mack && role_owner && mack_miss) begin  // a muted engine drives nothing
        oe_n = 4'd0;
        gl_on_n = 1'b0;
        s_driven_n = s_driven_n | sb_n;
      end
      s_driven_n[i_line] = 1'b0;
      s_force_n[i_line] = 1'b0;
      if (pend_n[i_line]) begin
        old_v_n = !free_n[i_line];
        old_pc_n  = s_pc[i_line];
        old_err_n = {1'b0, s_age_n[i_line]} + 13'd1 - {10'd0, page_n[i_line]};
      end
      free_n[i_line] = 1'b0;
      if (i_mack && role_owner) mute_n = mack_miss;
      if (i_mine && (i_data || i_ndata) && tx_none) begin
        underflow_n = 1'b1;
        void_n = 1'b1;
      end
      if (i_mine && i_data) ptr_n = ptr + 3'd1;
      if (f_match) begin
        if (f_cnt == 0) f_armed_n = 1'b0;
        else f_cnt_n = f_cnt - 8'd1;
      end
      if (!i_mine && !i_quiet && oe[i_line] && !od[i_line]) oe_n[i_line] = 1'b0;
      // Pull a low open-drain line early, or hold it low for a joint rise
      if (act_set && !is_alt && od[i_line] && !lvl[i_line] && !f_skip &&
          (!i_dv || (i_owner == OWN_AB && op == OP_EDGE)))
        oe_n[i_line] = 1'b1;
    end

    if (vio && (act_stop || act_jump)) begin
      state_n = S_RUN;
      sb_n = 4'd0;
      pend_n = 4'd0;
      page_n = 12'd0;
      pc_n = r_addr[13:7];
      ctr_n = 16'd0;
      par_n = 2'd0;
      ptr_n = 3'd0;
      mute_n = 1'b0;
      void_n = 1'b0;
      alt_i_n = 2'd0;
      if (act_stop) halt_now = 1'b1;
    end
    if (halt_now) begin
      state_n = S_HALT;
      oe_n = 4'd0;
      sb_n = 4'd0;
      free_n = 4'hF;
      pend_n = 4'd0;
      page_n = 12'd0;
      gl_on_n = 1'b0;
    end

    if (start) begin
      pend_n = 4'd0;
      page_n = 12'd0;
      state_n = S_RUN;
      pc_n = r_addr[6:0];
      for (m = 0; m < 3; m = m + 1) t_n[m] = TMAX;
      sb_n = 4'd0;
      oe_n = 4'd0;
      val_n = 4'hF;
      od_n = 4'd0;
      free_n = 4'hF;
      cap_n = 16'd0;
      par_n = 2'd0;
      k_n = 1'b0;
      ctr_n = 16'd0;
      ptr_n = 3'd0;
      mute_n = 1'b0;
      void_n = 1'b0;
      alt_i_n = 2'd0;
      underflow_n = 1'b0;
      overflow_n = 1'b0;
      s_age_n = 48'd0;
      f_armed_n = r_fault[2:0] != 0;
      f_cnt_n = r_fault[17:10];
      gl_on_n = 1'b0;
    end
    if (stop) begin
      pend_n = 4'd0;
      page_n = 12'd0;
      state_n = S_HALT;
      oe_n = 4'd0;
      sb_n = 4'd0;
      free_n = 4'hF;
      gl_on_n = 1'b0;
    end
  end

  assign pc_next = pc_n;

  // ---------------------------------------------------------------- registers
  integer j;  // each always block has its own loop variable: a shared one has two drivers in synthesis
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      state <= S_HALT;
      pc <= 0;
      settle <= 0;
      t <= {3{TMAX}};
      {s1, s2, prev} <= 12'hFFF;
      oe <= 0;
      val <= 4'hF;
      od <= 0;
      free <= 4'hF;
      idle_free <= 4'hF;
      cap <= 0;
      par <= 0;
      k <= 0;
      ctr <= 0;
      ptr <= 0;
      lsb <= 0;
      odd <= 0;
      mute <= 0;
      void_w <= 0;
      alt_i <= 0;
      underflow <= 0;
      overflow <= 0;
      sb <= 0;
      s_driven <= 0;
      s_force <= 0;
      s_age <= 0;
      pend <= 0;
      page <= 0;
      old_pc <= 0;
      old_err <= 0;
      old_v <= 0;
      f_armed <= 0;
      f_cnt <= 0;
      gl_on <= 0;
      gl_line <= 0;
      gl_delay <= 0;
      gl_width <= 0;
      line_oe <= 0;
      line_val <= 4'hF;
    end else begin
      state <= state_n;
      pc <= pc_n;
      settle <= settle_n;
      t <= t_n;
      s1 <= line_in;
      s2 <= s1;
      prev <= s2;
      oe <= oe_n;
      val <= val_n;
      od <= od_n;
      free <= free_n;
      idle_free <= idle_free_n;
      cap <= cap_n;
      par <= par_n;
      k <= k_n;
      ctr <= ctr_n;
      ptr <= ptr_n;
      lsb <= lsb_n;
      odd <= odd_n;
      mute <= mute_n;
      void_w <= void_n;
      alt_i <= alt_i_n;
      underflow <= underflow_n;
      overflow <= overflow_n;
      sb <= sb_n;
      s_driven <= s_driven_n;
      s_force <= s_force_n;
      s_age <= s_age_n;
      pend <= pend_n;
      page <= page_n;
      old_pc <= old_pc_n;
      old_err <= old_err_n;
      old_v <= old_v_n;
      f_armed <= f_armed_n;
      f_cnt <= f_cnt_n;
      gl_on <= gl_on_n;
      gl_line <= gl_line_n;
      gl_delay <= gl_delay_n;
      gl_width <= gl_width_n;
      // Pin registers: the glitch inverts an open-drain pull or a push-pull level
      for (j = 0; j < 4; j = j + 1) begin
        line_oe[j] <= oe_n[j] ^ (gl_on_n && gl_delay_n == 0 && gl_line_n == j[1:0] && od_n[j]);
        line_val[j] <= val_n[j] ^ (gl_on_n && gl_delay_n == 0 && gl_line_n == j[1:0] && !od_n[j]);
      end
    end

  // Comparisons for the next cycle (see `compare`)
  wire [19:0] x_fault = clamp20({3'd0, x_at} + {{7{r_farg[15]}}, r_farg});
  wire x_fat = f_hit && r_fault[2:0] == F_SHIFT;
  // An instruction does not arm a slot in the cycle that sets its anchor. Thus the timer of a new slot only counts.
  wire [19:0] t_arm = i_ref == 2'd0 ? t_inc[0] : i_ref == 2'd1 ? t_inc[1] : t_inc[2];
  wire [2:0] pg_arm = chg[i_line] ? 3'd1 : page[i_line] + 3'd1;
  wire [5:0] c_arm = compare(t_arm, page_n[i_line] != 3'd0 && s1[i_line] == s2[i_line], pg_arm, x_fat ? x_fault : x_at, x_min, x_max, tol,
                             gone_limit);
  // `s1 != s2` tells that the next cycle has a new change, and its age is 0.
  // Only a new slot can have a held change: a slot that is open examines each change in the cycle of the change.
  reg [3:0][5:0] c_n;
  integer c;
  always @* begin : next_compare
    integer a;
    for (a = 0; a < 4; a = a + 1)
      c_n[a] = (arm && i_line == a[1:0]) ? c_arm :
               compare(s_ref[a] == 2'd0 ? t_n[0] : s_ref[a] == 2'd1 ? t_n[1] : t_n[2], 1'b0, 3'd0, s_fat[a] ? fault_at : s_at[a], s_min[a], s_max[a], tol, gone_limit);
  end
  always @(posedge clk or negedge rst_n)
    if (!rst_n) {is_sat, is_due, is_gone, is_close, is_late, is_early} <= {20'hFFFFF, 4'd0};
    else
      for (c = 0; c < 4; c = c + 1)
        {is_sat[c], is_due[c], is_gone[c], is_close[c], is_late[c], is_early[c]} <= c_n[c];

  // The fields of a slot change only when an instruction arms it
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      {s_level, s_alt, s_quiet, s_inf, s_next, s_skip, s_glitch, s_z, s_mine, s_ab} <= 40'd0;
      {s_vk, s_v, s_dv, s_xk, s_x, s_capk, s_cap, s_side} <= 32'd0;
      {s_set_act, s_rel_act, s_wtx, s_wrx, s_fat} <= 20'd0;
      s_idx <= 0;
      s_ref <= 0;
      s_set <= 0;
      s_target <= 0;
      s_pc <= 0;
      s_at <= 0;
      s_min <= 0;
      s_max <= 0;
      fault_at <= 0;
    end else if (start) s_pc <= 0;  // a stray change before the first event of a line logs address 0
    else if (arm) begin
      s_level[i_line] <= op == OP_LEVEL;
      s_alt[i_line] <= is_alt;
      s_quiet[i_line] <= i_quiet;
      s_inf[i_line] <= op != OP_LEVEL && i_max == 4'd15;
      s_next[i_line] <= op == OP_LEVEL && i_max == 4'd15;
      s_skip[i_line] <= f_skip;
      s_glitch[i_line] <= f_hit && r_fault[2:0] == F_GLITCH && act_set;
      s_z[i_line] <= i_z;
      s_mine[i_line] <= i_mine;
      s_ab[i_line] <= i_owner == OWN_AB;
      s_vk[i_line] <= i_vk && !i_z && !(op == OP_EDGE && i_data);
      s_v[i_line] <= op == OP_LEVEL ? i_dv : i_v;
      s_dv[i_line] <= i_dv;
      s_xk[i_line] <= i_const || i_par;
      s_x[i_line] <= i_v;
      s_capk[i_line] <= i_ack;
      s_cap[i_line] <= i_data;
      s_side[i_line] <= i_side;
      s_set_act[i_line] <= act_set;
      s_rel_act[i_line] <= (i_mine && i_z) || (!i_mine && !i_quiet && oe[i_line] && od[i_line]);
      s_wtx[i_line] <= i_wtx;
      s_wrx[i_line] <= i_wrx;
      s_idx[i_line] <= alt_i;
      s_ref[i_line] <= i_ref;
      s_set[i_line] <= i_set;
      s_target[i_line] <= i_target;
      s_pc[i_line] <= pc;
      s_at[i_line] <= i_quiet ? x_max : x_at;
      s_min[i_line] <= x_min;
      s_max[i_line] <= x_max;
      s_fat[i_line] <= x_fat;
      if (f_hit) fault_at <= x_fault;
    end

  // ---------------------------------------------------------------- violation log and read port
  // Only the first violation of a cycle is stored. Its fields and the operands of its time error are registers: the
  // subtraction and the write to the log are in the next cycle. Thus the decision and the log are not in one long path.
  reg        q_vio, q_time;
  reg [11:0] q_head;  // line, cause, address
  reg [15:0] q_err;
  reg [19:0] q_tr, q_limit;
  reg [ 2:0] q_age;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      q_vio <= 1'b0;
      q_time <= 1'b0;
      q_head <= 0;
      q_err <= 0;
      q_tr <= 0;
      q_limit <= 0;
      q_age <= 0;
    end else begin
      q_vio <= vio && !stop;
      q_time <= v_time;
      q_head <= {v_line, v_cause, v_pc};
      q_err <= v_err;
      q_tr <= tr[v_line];
      q_limit <= v_late ? s_max[v_line] : s_min[v_line];
      q_age <= age[v_line];
    end
  wire [21:0] v_diff = {2'b00, q_tr} - 22'd2 - {19'd0, q_age} - {2'b00, q_limit};
  wire [27:0] log_word;
  wire log_full, log_empty;
  wire [2:0] log_count;
  janus_fifo #(.W(28), .L(2), .LATCH(1)) u_log (
      .clk(clk), .rst_n(rst_n), .flush(stop),
      .push(q_vio), .din({q_head, q_time ? sat16(v_diff) : q_err}), .pop(re && addr == 5'h15),
      .dout(log_word), .full(log_full), .empty(log_empty), .count(log_count)
  );
  always @(posedge clk or negedge rst_n)
    if (!rst_n) nviol <= 8'd0;
    else if (stop) nviol <= 8'd0;
    else if (vio && nviol != 8'hFF) nviol <= nviol + 8'd1;

  assign running  = state != S_HALT;
  assign violated = nviol != 8'd0;
  assign rx_ready = ~rx_empty;
  assign tx_space = ~tx_full;

  always @*
    case (addr)
      5'h14:   rdata = {~rx_empty, 21'd0, rx_word};
      5'h15:   rdata = {~log_empty, 3'd0, log_word};
      5'h16:   rdata = {nviol, 1'b0, pc, tx_count, rx_count, 2'd0, k, mute, overflow, underflow, state};
      default: rdata = 32'd0;
    endcase

  wire _unused = &{log_full, log_count, wdata[31:25], 1'b0};

`ifdef JANUS_FORMAL
`include "engine_props.svh"
`endif
endmodule
