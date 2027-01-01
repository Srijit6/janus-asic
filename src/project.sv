/*
 * Copyright (c) 2027 Srijit6
 * SPDX-License-Identifier: Apache-2.0
 */
`default_nettype none
`define JANUS_ENGINES 2

module tt_um_srijit6_janus (
    input  wire [7:0] ui_in,    // Dedicated inputs
    output wire [7:0] uo_out,   // Dedicated outputs
    input  wire [7:0] uio_in,   // IOs: Input path
    output wire [7:0] uio_out,  // IOs: Output path
    output wire [7:0] uio_oe,   // IOs: Enable path (active high: 0=input, 1=output)
    input  wire       ena,      // always 1 when the design is powered, so you can ignore it
    input  wire       clk,      // clock
    input  wire       rst_n     // reset_n - low to reset
);
  // Reset: asynchronous start, synchronous end
  reg [1:0] rst_s;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) rst_s <= 2'b00;
    else rst_s <= {rst_s[0], 1'b1};
  wire rst_i = rst_s[1];

  reg [3:0] trig_s;
  always @(posedge clk or negedge rst_i)
    if (!rst_i) trig_s <= 4'd0;
    else trig_s <= {trig_s[1:0], ui_in[4:3]};

  wire we, re, miso, irq;
  wire [7:0] addr;
  wire [31:0] wdata, rdata;
  wire [1:0] running, violated, mark;

  janus_spi u_spi (
      .clk(clk), .rst_n(rst_i), .cs_n(ui_in[0]), .sck(ui_in[1]), .mosi(ui_in[2]), .miso(miso),
      .we(we), .re(re), .addr(addr), .wdata(wdata), .rdata(rdata)
  );
  janus_core #(
      .NENG(`JANUS_ENGINES)
  ) u_core (
      .clk(clk), .rst_n(rst_i), .we(we), .re(re), .addr(addr), .wdata(wdata), .rdata(rdata),
      .trig_in(trig_s[3:2]), .pin_in(uio_in), .pin_out(uio_out), .pin_oe(uio_oe),
      .irq(irq), .running(running), .violated(violated), .mark(mark)
  );
  // The status outputs are registers: they have no short pulses that could start an instrument
  reg [6:0] status;
  always @(posedge clk or negedge rst_i)
    if (!rst_i) status <= 7'd0;
    else status <= {mark, running, violated, irq};
  assign uo_out = {status, miso};

  wire _unused = &{ena, ui_in[7:5], 1'b0};
endmodule
