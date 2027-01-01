// P5. Two versions of the core that differ only in the traffic to engine 1. core.ys proves that all registers of
// engine 0, the program memory, and the global registers are equal in each cycle while loopback is off.
// Engine 1 is completely free: in `gate` it receives other settings, data, and reads than in `gold`, thus its state, its
// violations, and its drivers are different. The pins are an input: a device on the bus is not a part of the proof.
module core_side #(parameter EXTRA = 0) (
    input wire clk, input wire rst_n, input wire we, input wire re, input wire [7:0] addr, input wire [31:0] wdata,
    input wire x_re, input wire x_we, input wire [4:0] x_addr, input wire [31:0] x_wdata,
    input wire [1:0] trig_in, input wire [7:0] pin_in
);
  wire x = (EXTRA != 0) && !(we || re);
  (* keep *) janus_core #(.NENG(2)) u (.clk(clk), .rst_n(rst_n), .we(we || (x && x_we)), .re(re || (x && x_re)),
      .addr(x ? {3'b101, x_addr} : addr), .wdata(x ? x_wdata : wdata), .rdata(), .trig_in(trig_in), .pin_in(pin_in),
      .pin_out(), .pin_oe(), .irq(), .running(), .violated(), .mark());
endmodule
