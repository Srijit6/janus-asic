// P4 and P6. Two copies of one engine receive the same program words, the same lines, and the same settings.
// The host traffic is different: copy 1 also has reads of each register, and writes to addresses with no register.
// All state that gives the time and the value of an event must stay equal.
module host_miter (
    input wire clk, input wire rst_n,
    input wire start, input wire stop,
    input wire we, input wire [4:0] addr, input wire [31:0] wdata,
    input wire re, input wire extra_re, input wire extra_we, input wire [4:0] extra_addr, input wire [31:0] extra_wdata,
    input wire [31:0] ir, input wire [3:0] line_in
);
  wire [`JANUS_FSTATE-1:0] s0, s1;
  wire [6:0] pc0, pc1;
  wire [3:0] oe0, oe1, val0, val1;
  // The host port does one access at a time: an extra access uses a cycle with no access of copy 0.
  wire x = !(we || re);
  // The receive FIFO is the exception: if it is full, a read gives space, and the program can see this (`ack`, `wait rx`).
  wire xre = x && extra_re && !(extra_addr == 5'h14);
  wire xwe = x && extra_we && extra_addr > 5'h13;
  janus_engine a (.clk(clk), .rst_n(rst_n), .start(start), .stop(stop), .we(we), .re(re), .addr(addr), .wdata(wdata), .rdata(),
      .pc_next(pc0), .ir(ir), .line_in(line_in), .line_oe(oe0), .line_val(val0), .pin_sel(), .running(), .violated(),
      .rx_ready(), .tx_space(), .mark_pulse(), .f_state(s0));
  janus_engine b (.clk(clk), .rst_n(rst_n), .start(start), .stop(stop), .we(we | xwe), .re(re | xre),
      .addr(x ? extra_addr : addr), .wdata(x ? extra_wdata : wdata), .rdata(),
      .pc_next(pc1), .ir(ir), .line_in(line_in), .line_oe(oe1), .line_val(val1), .pin_sel(), .running(), .violated(),
      .rx_ready(), .tx_space(), .mark_pulse(), .f_state(s1));
  reg past;
  initial past = 1'b0;
  always @(posedge clk) past <= 1'b1;
  always @* if (!past) assume (!rst_n);
  always @* if (past) begin
    p4_state: assert (s0 == s1);
    p4_lines: assert (oe0 == oe1 && val0 == val1);
    p4_fetch: assert (!rst_n || pc0 == pc1);
    p6_reset: assert (rst_n || (oe0 == 4'd0 && oe1 == 4'd0));
  end
endmodule
