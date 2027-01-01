/* SPDX-License-Identifier: Apache-2.0 */
`default_nettype none

// Program memory, engines, protocol pins, and the global registers.
//
// Word addresses: 00-7F program memory (write only), 80-9F engine 0, A0-BF engine 1, C0-C2 global.
module janus_core #(
    parameter NENG = 1
) (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        we,
    input  wire        re,
    input  wire [ 7:0] addr,
    input  wire [31:0] wdata,
    output reg  [31:0] rdata,
    input  wire [ 1:0] trig_in,    // synchronized
    input  wire [ 7:0] pin_in,     // asynchronous
    output wire [ 7:0] pin_out,
    output wire [ 7:0] pin_oe,
    output wire        irq,
    output wire [ 1:0] running,
    output wire [ 1:0] violated,
    output wire [ 1:0] mark
);
  wire gsel = addr[7:6] == 2'b11;

  // ---------------------------------------------------------------- global registers
  reg loopback;
  reg [1:0] trig_arm, trig_q;
  reg [5:0] irq_en;
  wire ctrl = we && gsel && addr[1:0] == 2'd0;
  wire [1:0] trig_go = trig_arm & trig_in & ~trig_q;
  wire [1:0] start = ({2{ctrl}} & wdata[1:0]) | trig_go;
  wire [1:0] stop = {2{ctrl}} & wdata[3:2];
  wire [1:0] rx_ready, tx_space;

  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      loopback <= 1'b0;
      trig_arm <= 2'd0;
      trig_q   <= 2'd0;
      irq_en   <= 6'd0;
    end else begin
      trig_q   <= trig_in;
      trig_arm <= trig_arm & ~trig_go;
      if (ctrl) begin
        loopback <= wdata[4];
        trig_arm <= wdata[6:5];
      end
      if (we && gsel && addr[1:0] == 2'd1) irq_en <= wdata[5:0];
    end
  assign irq = |(irq_en & {tx_space, rx_ready, violated});

  // ---------------------------------------------------------------- program memory
  wire [31:0] mem[0:127];
  wire [4095:0] mem_flat;
  genvar w;
  generate
    for (w = 0; w < 128; w = w + 1) begin : g_mem
      janus_store #(.W(32)) u_word (.clk(clk), .rst_n(rst_n), .we(we && addr == w[7:0]), .d(wdata), .q(mem[w]));
      assign mem_flat[32*w+:32] = mem[w];
    end
  endgenerate

  // ---------------------------------------------------------------- engines
  wire [7:0] level;  // levels that the engines read
  wire [7:0] e_low[0:1], e_high[0:1], e_val[0:1];
  wire [31:0] e_rdata[0:1];
  genvar e, p, l;
  generate
    for (e = 0; e < 2; e = e + 1) begin : g_eng
      if (e < NENG) begin : g_on
        wire sel = addr[7:5] == {2'b10, e[0]};
        wire [6:0] pc_next;
        reg [31:0] ir;
        wire [31:0] fetched;
        janus_read u_read (.mem(mem_flat), .a(pc_next), .q(fetched));
        wire [3:0] l_in, l_oe, l_val;
        wire [11:0] pin_sel;
        always @(posedge clk or negedge rst_n)
          if (!rst_n) ir <= 32'd0;
          else ir <= fetched;
        for (l = 0; l < 4; l = l + 1) begin : g_in
          assign l_in[l] = level[pin_sel[3*l+:3]];
        end
        for (p = 0; p < 8; p = p + 1) begin : g_out
          wire [3:0] here = {pin_sel[11:9] == p, pin_sel[8:6] == p, pin_sel[5:3] == p, pin_sel[2:0] == p};
          assign e_low[e][p]  = |(here & l_oe & ~l_val);
          assign e_high[e][p] = |(here & l_oe & l_val);
          assign e_val[e][p]  = &(~here | l_val);
        end
        janus_engine u_engine (
            .clk(clk), .rst_n(rst_n),
            .start(start[e]), .stop(stop[e]),
            .we(we && sel), .re(re && sel), .addr(addr[4:0]), .wdata(wdata), .rdata(e_rdata[e]),
            .pc_next(pc_next), .ir(ir),
            .line_in(l_in), .line_oe(l_oe), .line_val(l_val), .pin_sel(pin_sel),
            .running(running[e]), .violated(violated[e]), .rx_ready(rx_ready[e]), .tx_space(tx_space[e]),
            .mark_pulse(mark[e])
        );
      end else begin : g_off
        assign e_low[e] = 8'd0;
        assign e_high[e] = 8'd0;
        assign e_val[e] = 8'hFF;
        assign e_rdata[e] = 32'd0;
        assign running[e] = 1'b0;
        assign violated[e] = 1'b0;
        assign rx_ready[e] = 1'b0;
        assign tx_space[e] = 1'b0;
        assign mark[e] = 1'b0;
      end
    end
  endgenerate

  // ---------------------------------------------------------------- protocol pins
  // Low has priority. In loopback the pads are released, and a line with no driver reads high.
  wire [7:0] low = e_low[0] | e_low[1];
  wire [7:0] high = e_high[0] | e_high[1];
  // With no driver, the output keeps the last value. Thus the release of an open-drain line cannot give a
  // short high level if the enable signal of the pad is slower than its data.
  assign pin_out = ~low & (high | (e_val[0] & e_val[1]));
  assign pin_oe  = loopback ? 8'd0 : low | high;
  assign level   = loopback ? ~low : pin_in;

  always @*
    case (addr[7:5])
      3'b100:  rdata = e_rdata[0];
      3'b101:  rdata = e_rdata[1];
      3'b110:
      case (addr[1:0])
        2'd0: rdata = {27'd0, loopback, mark, running};
        2'd1: rdata = {26'd0, tx_space, rx_ready, violated};
        default: rdata = 32'h4A4E5531;  // "JNU1"
      endcase
      default: rdata = 32'd0;
    endcase
endmodule
