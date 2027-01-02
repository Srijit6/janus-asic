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

// Read port of the program memory: a tree of 4-to-1 multiplexer cells for each bit. A tree needs only the address
// bits, and not 128 decoded select lines that go to each bit.
module janus_read (
    input  wire [4095:0] mem,
    input  wire [6:0] a,
    output wire [31:0] q
);
`ifdef JANUS_SIM
  assign q = mem[{a, 5'd0}+:32];
`else
  genvar b, i;
  generate
    for (b = 0; b < 32; b = b + 1) begin : g_bit
      wire [31:0] m1;
      wire [7:0] m2;
      wire [1:0] m3, m4;
      for (i = 0; i < 32; i = i + 1) begin : g_1
        sg13cmos5l_mux4_1 u (.A0(mem[32*(4*i)+b]), .A1(mem[32*(4*i+1)+b]), .A2(mem[32*(4*i+2)+b]),
                             .A3(mem[32*(4*i+3)+b]), .S0(a[0]), .S1(a[1]), .X(m1[i]));
      end
      for (i = 0; i < 8; i = i + 1) begin : g_2
        sg13cmos5l_mux4_1 u (.A0(m1[4*i]), .A1(m1[4*i+1]), .A2(m1[4*i+2]), .A3(m1[4*i+3]), .S0(a[2]), .S1(a[3]), .X(m2[i]));
      end
      for (i = 0; i < 2; i = i + 1) begin : g_3
        sg13cmos5l_mux4_1 u (.A0(m2[4*i]), .A1(m2[4*i+1]), .A2(m2[4*i+2]), .A3(m2[4*i+3]), .S0(a[4]), .S1(a[5]), .X(m3[i]));
        // The wire to the last gate can cross the chip, and the multiplexer cell has only the weak size
        sg13cmos5l_buf_4 u_buf (.A(m3[i]), .X(m4[i]));
      end
      assign q[b] = a[6] ? m4[1] : m4[0];
    end
  endgenerate
`endif
endmodule
