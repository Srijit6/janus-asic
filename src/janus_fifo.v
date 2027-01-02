/* SPDX-License-Identifier: Apache-2.0 */
`default_nettype none

// Synchronous FIFO. A write to a full FIFO and a read from an empty FIFO have no effect.
// With LATCH = 1, the words are latches (see janus_store). `push` must come from registers with few gates.
// With REG = 1, `dout` is a register that always has the value of `mem[rp]`: it is early in the cycle.
module janus_fifo #(
    parameter W = 10,
    parameter L = 3,
    parameter REG = 0,
    parameter LATCH = 0
) (
    input  wire         clk,
    input  wire         rst_n,
    input  wire         flush,
    input  wire         push,
    input  wire [W-1:0] din,
    input  wire         pop,
    output wire [W-1:0] dout,
    output wire         full,
    output wire         empty,
    output reg  [  L:0] count
`ifdef JANUS_FORMAL
    , output wire [(W<<L)+3*L+W:0] f_state
`endif
);
  wire [W-1:0] mem[0:(1<<L)-1];
  reg [L-1:0] rp, wp;
  wire do_push = push & ~full;
  wire do_pop = pop & ~empty;

  assign full  = count[L];
  assign empty = (count == 0);
  generate
    if (REG) begin : g_reg
      reg [W-1:0] head;
      wire [L-1:0] rp_n = flush ? {L{1'b0}} : rp + {{L - 1{1'b0}}, do_pop};
      always @(posedge clk or negedge rst_n)
        if (!rst_n) head <= {W{1'b0}};
        else head <= (do_push && !flush && wp == rp_n) ? din : mem[rp_n];
      assign dout = head;
    end else begin : g_mem
      assign dout = mem[rp];
    end
  endgenerate

`ifdef JANUS_FORMAL
  localparam USE_LATCH = 0;  // the solver has no latches; the host and core proofs use the latches
`else
  localparam USE_LATCH = LATCH;
`endif
  genvar w;
  generate
    for (w = 0; w < (1 << L); w = w + 1) begin : g_w
      if (USE_LATCH) begin : g_latch
        janus_store #(.W(W)) u_word (.clk(clk), .rst_n(rst_n), .we(do_push && wp == w), .d(din), .q(mem[w]));
      end else begin : g_flop
        reg [W-1:0] q;
        always @(posedge clk or negedge rst_n)
          if (!rst_n) q <= {W{1'b0}};
          else if (do_push && !flush && wp == w) q <= din;
        assign mem[w] = q;
      end
    end
  endgenerate

  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      rp <= 0;
      wp <= 0;
      count <= 0;
    end else if (flush) begin
      rp <= 0;
      wp <= 0;
      count <= 0;
    end else begin
      if (do_push) wp <= wp + 1'b1;
      if (do_pop) rp <= rp + 1'b1;
      count <= count + {{L{1'b0}}, do_push} - {{L{1'b0}}, do_pop};
    end

`ifdef JANUS_FORMAL
  wire [(W<<L)-1:0] f_mem;
  genvar f;
  generate
    for (f = 0; f < (1 << L); f = f + 1) begin : g_f
      assign f_mem[W*f+:W] = mem[f];
    end
  endgenerate
  assign f_state = {dout, f_mem, rp, wp, count};
`endif
endmodule
