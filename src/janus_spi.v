/* SPDX-License-Identifier: Apache-2.0 */
`default_nettype none

// Host port: SPI mode 0, most significant bit first. SCK is sampled as data; its maximum is clk / 8.
//
// Frame: command byte (bit 7 = read, bit 6 = address increment), address byte, then
//   write: 32-bit words
//   read:  one dummy byte, then 32-bit words
module janus_spi (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        cs_n,   // asynchronous
    input  wire        sck,    // asynchronous
    input  wire        mosi,   // asynchronous
    output wire        miso,
    output reg         we,
    output reg         re,
    output reg  [ 7:0] addr,
    output reg  [31:0] wdata,
    input  wire [31:0] rdata
);
  reg [1:0] cs_s, mosi_s;
  reg [2:0] sck_s;
  wire rise = sck_s[1] & ~sck_s[2];
  wire fall = ~sck_s[1] & sck_s[2];

  localparam P_CMD = 2'd0, P_ADDR = 2'd1, P_DUMMY = 2'd2, P_DATA = 2'd3;
  reg [1:0] phase;
  reg [4:0] n;
  reg rd, inc, next, step;
  reg [31:0] sh;
  wire [31:0] sh_in = {sh[30:0], mosi_s[1]};
  assign miso = sh[31] & rd;

  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      cs_s <= 2'b11;
      sck_s <= 3'd0;
      mosi_s <= 2'd0;
      phase <= P_CMD;
      n <= 0;
      rd <= 0;
      inc <= 0;
      next <= 0;
      sh <= 0;
      we <= 0;
      re <= 0;
      step <= 0;
      addr <= 0;
      wdata <= 0;
    end else begin
      cs_s <= {cs_s[0], cs_n};
      sck_s <= {sck_s[1:0], sck};
      mosi_s <= {mosi_s[0], mosi};
      we <= 1'b0;
      re <= 1'b0;
      step <= 1'b0;
      if ((we || step) && inc) addr <= addr + 8'd1;
      if (cs_s[1]) begin
        phase <= P_CMD;
        n <= 0;
        rd <= 1'b0;
        next <= 1'b0;
      end else if (rise) begin
        n <= n + 5'd1;
        if (!(phase == P_DATA && rd)) sh <= sh_in;
        case (phase)
          P_CMD:
          if (n == 5'd7) begin
            {rd, inc} <= sh_in[7:6];
            sh <= 32'd0;
            phase <= P_ADDR;
            n <= 0;
          end
          P_ADDR:
          if (n == 5'd7) begin
            addr <= sh_in[7:0];
            phase <= rd ? P_DUMMY : P_DATA;
            sh <= 32'd0;
            n <= 0;
          end
          P_DUMMY:
          if (n == 5'd7) begin
            phase <= P_DATA;
            next <= 1'b1;
            n <= 0;
          end
          default: begin
            // The host reads the first bit: now the word is used.
            // Remove it from its FIFO only if bit 31 told the host that it is valid.
            if (rd && n == 0) begin
              step <= 1'b1;
              re   <= sh[31];
            end
            if (n == 5'd31) begin
              if (rd) next <= 1'b1;
              else begin
                we <= 1'b1;
                wdata <= sh_in;
              end
            end
          end
        endcase
      end else if (fall && phase == P_DATA && rd) begin
        // Load the next word at the edge before its first bit. This does not remove a FIFO word, because the
        // host can stop here.
        if (next) begin
          sh   <= rdata;
          next <= 1'b0;
        end else sh <= {sh[30:0], 1'b0};
      end
    end
endmodule
