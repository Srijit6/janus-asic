// SPDX-FileCopyrightText: © 2027 Srijit6
// SPDX-License-Identifier: Apache-2.0
// One word of storage from latches. It is for data that only the host writes.
//
// `we` and `d` come from registers on the rising edge of `clk`. After the edge that sets `we`, they become stable
// while the clock is high. The latches are open in the low half of that cycle, and close at the next rising edge.
// Thus `gate_n` has no glitch: while the clock is high, the OR gate does not pass changes of `we`.
// The word is stable before the edge at which a reader can use it. A latch needs approximately one third of the
// area of a flip-flop with its enable multiplexer and hold buffer.
`default_nettype none

module janus_store #(
    parameter W = 32
) (
    input  wire         clk,
    input  wire         rst_n,
    input  wire         we,
    input  wire [W-1:0] d,
    output wire [W-1:0] q
);
  wire gate_n;
`ifdef JANUS_SIM
  // Behavior of the cells below, for simulation of the RTL
  /* verilator lint_off LATCH */
  reg [W-1:0] store;
  assign gate_n = clk | ~we;
  always @(gate_n or d or rst_n)
    if (!rst_n) store = {W{1'b0}};
    else if (!gate_n) store = d;
  assign q = store;
  /* verilator lint_on LATCH */
`else
  sg13cmos5l_or2_2 u_gate (.A(clk), .B(~we), .X(gate_n));
  genvar b;
  generate
    for (b = 0; b < W; b = b + 1) begin : g_bit
      sg13cmos5l_dllrq_1 u_latch (.GATE_N(gate_n), .RESET_B(rst_n), .D(d[b]), .Q(q[b]));
    end
  endgenerate
`endif
endmodule
