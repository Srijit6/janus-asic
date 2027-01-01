`default_nettype none
`timescale 1ns / 1ps
// The chip on a board: 8 protocol lines with pull-up resistors. `ext` is the output of an outside device (1 = released).
module tb_outside ();
  reg clk, rst_n;
  reg [7:0] ui_in;
  wire [7:0] uo_out, uio_out, uio_oe;
  reg ext0, ext1, ext2, ext3;
  wire [3:0] ext = {ext3, ext2, ext1, ext0};
  wire [7:0] bus = (uio_out | ~uio_oe) & {4'hF, ext};
  wire l0 = bus[0], l1 = bus[1], l2 = bus[2], l3 = bus[3];
  tt_um_srijit6_janus chip (.ui_in(ui_in), .uo_out(uo_out), .uio_in(bus), .uio_out(uio_out), .uio_oe(uio_oe),
                            .ena(1'b1), .clk(clk), .rst_n(rst_n));
endmodule
