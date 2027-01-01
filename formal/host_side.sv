// P4. Two versions of one engine that differ only in the host traffic. host.ys proves that they are equivalent:
// all registers that give the time and the value of an event are equal in each cycle, for each program and each bus.
// `gold` has only the accesses of the host. `gate` also has an extra access in each free cycle of the port:
// a read of any register except the receive FIFO, or a write to any address that has no register.
// The receive FIFO is the exception of docs/ISA.md section 4.6: if it is full, a program can see that the host reads it.
module host_side #(parameter EXTRA = 0) (
    input wire clk, input wire rst_n, input wire start, input wire stop,
    input wire we, input wire re, input wire [4:0] addr, input wire [31:0] wdata,
    input wire x_re, input wire x_we, input wire [4:0] x_addr, input wire [31:0] x_wdata,
    input wire [31:0] ir, input wire [3:0] line_in,
    output wire [6:0] pc_next, output wire [3:0] line_oe, output wire [3:0] line_val
);
  wire x = (EXTRA != 0) && !(we || re);
  wire e_re = re || (x && x_re && x_addr != 5'h14);
  wire e_we = we || (x && x_we && x_addr > 5'h13);
  wire [4:0] e_addr = x ? x_addr : addr;
  wire [31:0] e_wdata = x ? x_wdata : wdata;
  janus_engine u (.clk(clk), .rst_n(rst_n), .start(start), .stop(stop), .we(e_we), .re(e_re), .addr(e_addr), .wdata(e_wdata),
      .rdata(), .pc_next(pc_next), .ir(ir), .line_in(line_in), .line_oe(line_oe), .line_val(line_val), .pin_sel(),
      .running(), .violated(), .rx_ready(), .tx_space(), .mark_pulse());
endmodule
