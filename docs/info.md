## How it works

Janus is a protocol emulator. A Janus program is a timed contract between two sides, A and B.
Each event tells who changes a line, what the value is, and when the change can occur.
The same program runs in four roles:

- **A** drives the A events and checks the B events.
- **B** drives the B events and checks the A events.
- **REFEREE** drives nothing and checks all events.
- **SABOTEUR** is A or B with one specified fault.

The chip has two engines. Each engine has its own role and time table, and both can run the same copy of a program.
In loopback, one engine is A and the other is B, the pins are released, and the chip examines itself.

The chip records each violation with the event address, the line, the cause, and the time error in clock cycles.
The program memory has 128 words of 32 bits. The instruction set is in `docs/ISA.md`.

## How to test

Use a 60 MHz clock. The host port is SPI mode 0, most significant bit first, with SCK at 7.5 MHz or less.
A frame has a command byte (bit 7 = read, bit 6 = address increment), an address byte, one dummy byte for a read,
and then 32-bit words.

| Address | Function |
|---|---|
| 0x00 to 0x7F | Program memory (write only) |
| 0x80 | Role, self check, violation action, line-to-pin map, tolerance |
| 0x81 to 0x8E | Time table T1 to T14 |
| 0x8F | Start address (bits 6:0), recovery address (bits 13:7) |
| 0x90 | Address match (bits 7:0) and mask (bits 15:8) |
| 0x91, 0x92 | Fault: kind, event address, occurrence; signed argument |
| 0x93 | Transmit FIFO: tag (bits 9:8), data (bits 7:0) |
| 0x94 | Receive FIFO: valid (bit 31), source (bits 9:8), data (bits 7:0) |
| 0x95 | Violation log: valid, line (27:26), cause (25:23), event address (22:16), time error (15:0) |
| 0x96 | Status |
| 0xA0 to 0xB6 | The same registers for engine 1 |
| 0xC0 | Control: start (1:0), stop (3:2), loopback (4), start on trigger (6:5) |
| 0xC1 | Interrupt enable |
| 0xC2 | Identification: 0x4A4E5531 |

1. Read address 0xC2 and compare it with the identification.
2. Assemble a program from `programs/` and load it with `sw/janus/host.py`.
   Programs: UART, SPI (4 modes), I2C, WS2812, Manchester code, PS/2, 1-Wire, and SWD.
3. Write the role and the time table. Start the engine with address 0xC0.
4. Read the receive FIFO and the violation log.

### Self-test with no external hardware

1. Load `programs/spi_cpha0.jan`. Give engine 0 the role A and engine 1 the role B, with the same time table.
2. Write words to both transmit FIFOs, for example 0x9F (tag 0) and then tag 1 for engine 0, and 0x5C and 0xFF for engine 1.
3. Write 0x13 to address 0xC0: loopback, and start both engines in the same cycle.
4. Engine 0 must receive 0x5C, and engine 1 must receive 0x9F. Both violation logs must be empty.
5. Then write a fault to address 0x91 and do the test again. Engine 1 must record the violation.

`sw/janus/sweep.py` does this test for a range of times. `sw/janus/rp2350.py` is a host port for the demo board. It has no
hardware test yet.

## External hardware

Open-drain protocols, for example I2C, need pull-up resistors on the protocol lines (3.3 V).
