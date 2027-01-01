`default_nettype none
`timescale 1ns / 1ps
module tb_sweep ();      // the chip with no connection to the protocol pins
  reg clk, rst_n;
  reg [7:0] ui_in, uio_in;
  wire [7:0] uo_out, uio_out, uio_oe;
  tt_um_srijit6_janus chip (.ui_in(ui_in), .uo_out(uo_out), .uio_in(uio_in), .uio_out(uio_out), .uio_oe(uio_oe),
                            .ena(1'b1), .clk(clk), .rst_n(rst_n));
endmodule
