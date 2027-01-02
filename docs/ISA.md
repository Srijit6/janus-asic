# Janus instruction set

Status: approved by the user on 2027-01-01. The Python model runs all programs of section 9. The RTL of one engine agrees with the model in the lockstep test.

## 1. The idea

A Janus program is a timed contract between two sides, A and B.
Each event tells who changes a line, what the value is, and when the change can occur.
The same binary runs in four roles. One register selects the role.

| Role | Drives | Checks |
|---|---|---|
| A | A events | B events |
| B | B events | A events |
| REFEREE | nothing | all events |
| SABOTEUR (as A or B) | the events of its side, with one fault | the events of the other side |

## 2. Resources

Each engine has these resources:

- Four logical lines. A host register maps each logical line to one of the 8 protocol pins.
- One window slot for each logical line (section 4).
- Three anchor timers: `t0`, `t1`, `t2`. Each has 20 bits, counts clock cycles, and stops at its maximum value.
- A time table, `T0` to `T15` (section 3).
- Two capture registers, `SA` and `SB`, of 8 bits. `SA` holds bits that side A sent. `SB` holds bits that side B sent.
- One acknowledge bit `K`, two parity bits (one for each side), and two loop counters.
- A transmit FIFO, a receive FIFO, and a violation log.

The two engines share one program memory of 128 words of 32 bits.
Each engine has its own read port and start address. Thus both engines can run one copy of a program.

A transmit word has 10 bits: a 2-bit tag and 8 data bits. The tag selects a branch at a choice (section 6).
A receive word has 10 bits: a 2-bit source (A data, B data, or mark) and 8 data bits.

## 3. Time

Times are in clock cycles. At 60 MHz, one cycle is 16.67 ns.

An event does not contain times. It contains three indexes into the time table. Thus the host can change
the speed of a loaded program, or move one edge for a margin sweep, with register writes only.

| Entry | Meaning |
|---|---|
| `T0` | Always 0 |
| `T1` to `T13` | Program times |
| `T14` | Grace time. After `max` + `TOL` + grace, an absent edge becomes a MISSING violation. |
| `T15` | Not a time. As `max` of an edge it means `inf`. As `max` of a level it means `next`. |

An entry has 16 bits. If bit 15 is 0, the time is bits 14:0. If bit 15 is 1, the time is 32 x bits 14:0.
The maximum is 1 048 544 cycles (17.4 ms at 60 MHz). Times of 32768 cycles or more are rounded to
32 cycles, which is an error of 0.05 % or less. The assembler reports the rounding.

**Pin time.** All times refer to the pin, not to the synchronizer output.
If an output register changes at the start of cycle `c`, the engine sees the change in cycle `c+2`.
The engine subtracts these two cycles. An anchor that this edge sets reads `k - c` in each cycle `k > c+2`.
Thus an edge that is programmed 300 cycles after an anchor edge occurs 300 cycles after that edge at the
output register. Pad delay and the phase of an external edge are not known. `TOL` covers them.

**Tolerance.** `TOL` is a host register of 8 bits. The checker accepts a pin time `p` if
`min - TOL <= p <= max + TOL`. `TOL` never changes the time of a driven edge.
Write `TOL` and the time table when the engine is halted, and not in a cycle in which a trigger can start it. If the engine operates, a new `TOL` or `grace` has an effect
one cycle later than a new value of other registers.

**Shortest spacing.** An engine needs 5 cycles between an edge that it sees and the edge that it then drives.
Each other instruction between the two events adds one cycle. The RTL and the model agree on these numbers.
If `at` is too early, the owner drives as soon as it can. The assembler gives a warning if a window ends less than
5 cycles after its anchor.

**First anchor.** The anchors have no value at the start. The first event must be an edge with `max inf`, and it
issues with no delay. The assembler rejects a program in which an event can use an anchor that no event has set.

**Time limit.** A timer stops at 1 048 575 cycles. A window that is open at that time closes.

## 4. Events

Each event has an owner, a line, a value, an anchor, and three times:

- `min` and `max` are the contract. They limit when the line can change.
- `at` is the time when the owner drives. The checker does not use it. `min <= at <= max`.

### 4.1 Edge event: `A: SCL rise ...`

The line must change to the given value in the window. The engine waits at this instruction.
The event is complete when the engine **sees** the change. This is the same for the owner and for the other side.
An edge event can set an anchor. The anchor is then the pin time of the seen edge.

### 4.2 Level event: `A: SDA = data ...`

The line can change, or not change, in the window. When the window closes, the line must have its value.
The engine does not wait. It arms the window slot of the line and goes to the next instruction.
Thus windows on different lines can be open at the same time. SPI uses this for MOSI and MISO.

- The slot closes at `max + TOL`. The engine samples the line at that time.
- With `max next`, the slot closes when the next edge or choice completes. The sample is from that cycle.
- A level event can set an anchor to its **scheduled** time (`at`), not to a seen edge.
  A UART needs this because a bit cell can have no edge.

### 4.3 Quiet event: `quiet at T of t0`

No line can change until the time `T`. The engine waits until then. The event can set an anchor to the scheduled time.

### 4.4 Values

| Value | Edge | Level | Meaning |
|---|---|---|---|
| `low` / `high` (edge: `fall` / `rise`) | yes | yes | Constant. The checker compares it. |
| `data` | yes | yes | Next bit of the transmit word of the owner. Captured in `SA` or `SB`. |
| `~data` | no | yes | Inverse of that bit. It does not go to the next bit, and is not captured. |
| `par` | no | yes | Parity of the bits that the owner sent in this word. Checked. |
| `ack` | no | yes | Low if the owner has receive FIFO space. Captured in `K`. |
| `mack` | no | yes | Low if there is space and the last byte matches `MATCH`/`MASK`. Captured in `K`. |
| `z` | no | yes | The owner releases the line. The line has no check until its next event. |

An edge to `data` waits for any change of the line. Its new level is the bit. Manchester code uses this.

If `mack` finds no match, its owner becomes **mute**. A mute engine releases all lines, drives nothing, does not wait for the host,
and stores no data. It continues to follow the program. The next `mack` that matches ends this condition.
Thus a target can ignore traffic for other targets and stay in step with the bus.

### 4.5 Owners and line modes

- The owner is `A`, `B`, or `AB`.
- A **push-pull** line has one driver. If an event gives the line to the other side, this side releases it
  when the event issues. The checker requires a `z` event before such a change of owner.
- An **open-drain** line is low if one or more sides pull it low. If an event gives the line to the other side,
  this side releases it at `at`. If the line is low and its next value from this owner is low, the owner pulls it
  immediately. This change cannot be seen on the bus, and it prevents a glitch.
- If the line changes to the correct level before the owner drives it, the event is complete. The owner then
  immediately drives or releases the line. Thus it joins an open-drain edge that another device made first.
- `AB` is for open-drain lines only. For a joint rise, each side holds the line low from the issue of the event.
  Each side releases it at `at`, or later if it waits for its host. The event is complete when the line rises.

### 4.6 Waits for the host

`wait tx` and `wait rx` delay a driven edge until the driving side has a transmit word or receive space.
The time of the edge is then the later of `at` and the ready time.
These are the **only** events that the host can delay, and the program marks them. Use them where the protocol
has no maximum time. A referee does not wait.
A choice also waits for the host: its owner does not drive an alternative until it has a transmit word.

## 5. Rules of the line monitor

1. Each line of the program is always monitored, except after `z`.
2. A change in an open window is permitted. An edge event accepts one change. A level event accepts more than one.
3. Each other change is a violation. But a change at most 7 cycles before an event of its line issues belongs to
   that event. Thus a fast device can answer before the engine opens the next window. If the time of the change is
   before the window of a level event, it is a STRAY change of the event before.
   After `z`, an early change is not a violation, but the next event of the line can use it in the same way.
   The 7 cycles start in the cycle in which the engine sees the change.
   If a second change occurs before the event can examine the first one, the event examines only the second change.
   The first change is then a STRAY change, but not after `z` or on a line that had no idle owner.
4. An instruction that reads `SA`, `SB`, `K`, or parity waits until all timed level slots are closed.
   It does not wait for `max next` slots. But if a `max next` slot has still to store its bit (section 11, rule 7),
   the instruction waits for it.
5. A new event on a line waits until the slot of that line is closed.
6. An instruction that uses or sets an anchor waits if a level event has still to set that anchor.

| Cause | Condition | Time error in the log |
|---|---|---|
| EARLY | Change before `min - TOL` | `p - min` (negative) |
| LATE | Edge or level change after `max + TOL` | `p - max` (positive) |
| MISSING | No edge at `max + TOL + T14`. Or no alternative of a choice can occur. | `T14`. 0 for a choice. |
| STRAY | Change when no window is open, also after rule 3 | Cycles since the last window on that line closed (maximum 4095). 0 if an edge has the wrong direction. |
| VALUE | Wrong constant or parity at the close of a level slot | 0 |
| CONTEND | This side released the line or drove it, and the bus has the other value | 0 |

Each log record has the program address of the event, the line, the cause, and the signed time error.
An engine checks the events of the other side. CONTEND applies to its own level events.
A host bit, `SELF`, also enables the window checks for its own events.

After a violation, a host register selects one action: continue, stop, or jump to a recovery address.
If the action is "continue", a MISSING edge counts as complete at its time limit.
The action "jump" clears the loop counters, the parity, the bit position, and the mute condition. It keeps the
transmit word, thus the word starts again from its first bit.

## 6. Choice

A choice is a group of 2 to 4 alternatives. Each alternative is an edge with its own window and branch address.

```
choice A:
  0: SCL fall ... -> next
  1: SDA rise ... -> stop
  2: SDA fall ... -> restart
```

- The owner drives the alternative whose number is equal to the **tag** of its current transmit word.
- Each side, and the owner also, branches on the first alternative that it **sees**.
- An alternative to the present level of its line cannot occur. The engine does not arm it.
  Thus `SDA rise` and `SDA fall` can be in one group. If a change to the present level is held (section 5, rule 3),
  the engine arms this alternative, and the change completes it.
- An alternative does not join an edge of a different device: if the owner did not drive the edge, it does not
  pull the line after the choice completes.
- An alternative expires at `max + TOL + T14`. If no alternative can occur, the engine records MISSING with the
  address of the last alternative, and continues with the instruction after the group.
- If a tag selects no alternative and a `max` is `inf`, the owner waits until the other side makes an edge or the
  host stops the engine. The host must send correct tags.
- A `quiet` alternative occurs if there is no edge before its `max`. It uses a line that is not in the group.
  A quiet alternative does not drive or release its line.
- Alternatives can have different owners. The static checker then gives a warning, because both sides can
  choose at the same time. This is a mixed choice.

**Why no hidden data is necessary.** Before an I2C stop, SDA must be low. Before a repeated start, it must be high.
The controller must set SDA before the target can know the choice. Janus sends this bit as normal data.
The host sends a stop as the word `tag 1, data 0x00`, and a repeated start as `tag 2, data 0xFF`.
The first data bit puts SDA at the necessary level. The choice then shows its meaning. `drop` deletes the rest.

## 7. Control instructions

| Instruction | Function |
|---|---|
| `loop c, n -> label` | Do the body `n` times (1 to 256). The counter resets itself at the end. A counter has 8 bits: if a jump leaves a loop and another loop with a smaller `n` uses the same counter, the counter continues to 255 and then starts at 0. |
| `br A.i == v -> label` | Branch on a captured bit of side A. `i = 0` is the most recent bit. Also `B.i` and `K`. |
| `jmp label` | Branch always. |
| `end X` | End of the word of side X. X deletes its transmit word. Each other role stores the captured word. |
| `drop X` | X deletes its transmit word. The other roles store nothing. |
| `keep X` | X keeps its transmit word and starts it again later. The other roles store nothing. |
| `mark n` | Store mark `n` in the receive FIFO, and pulse the trigger output. |
| `cfg` | First instruction. Gives the idle owner, idle level, and mode of each line, the bit order, and the parity type. |
| `halt` | Wait until all timed level slots are closed. Then release all lines, turn the monitor off, and stop. The all-zero word is `halt`. |

A branch condition is always data that was on the bus. There is no branch on a host register, a FIFO state,
or a role. Thus both sides always take the same branch.

If a `data` event has no transmit word, the owner sends 1 and sets the sticky flag UNDERFLOW.
It then sends 1 for the remaining bits of that word. A word that arrives in this time is kept for the next word.

## 8. Encoding

All instructions have 32 bits. Bits that are not listed must be 0.

| Instruction | 31:29 | Other fields |
|---|---|---|
| HALT | 0 | |
| EDGE | 1 | owner 28:27, line 26:25, value 24:22, ref 21:20, set 19:18, wait rx 17, wait tx 16, at 15:12, min 11:8, max 7:4 |
| LEVEL | 2 | the same fields as EDGE, and resync 3 (reserved for the bit unit) |
| ALT | 3 | owner 28, line 27:26, value 25, quiet 24, last 23, ref 22:21, set 20:19, at 18:15, min 14:11, max 10:7, target 6:0 |
| LOOP | 4 | counter 28, n-1 27:20, target 6:0 |
| BR | 5 | always 28, source 27:26 (A, B, K), bit 25:23, value 22, target 6:0 |
| WORD | 6 | function 28:27 (end, drop, keep, mark), side 26, mark number 25:18 |
| CFG | 7 | for line i, bits 4i+3:4i = idle owner (none, A, B), level, open-drain. LSB first 16, odd parity 17 |

- `owner`: 0 = A, 1 = B, 2 = AB, 3 = none (EDGE only; this is `quiet`).
- `value`: 0 low, 1 high, 2 data, 3 ~data, 4 ack, 5 mack, 6 par, 7 z.
- `ref`: 0 to 2 = `t0` to `t2`. 3 is illegal.
- `set`: 0 = none, 1 to 3 = `t0` to `t2`.

All anchors are at their maximum value when a program starts. Thus the first event has no delay.

## 9. Programs

Common form: `owner: line value  at X  min X  max X  of anchor  [set anchor]  [wait tx] [wait rx]`.

### 9.1 UART, 8N1

One contract is one direction. Full duplex uses engine 0 for one direction and engine 1 for the other.

```
time bit = 8.681us      ; 115200 baud, 521 cycles
time lo  = 0.75 bit
time hi  = 1.25 bit
line TX idle A high pushpull
order lsb

idle: A: TX fall          at bit min lo max inf of t0 set t0 wait tx
cell: A: TX = data        at bit min lo max hi  of t0 set t0
      loop c0, 8 -> cell
      A: TX = high        at bit min lo max hi  of t0 set t0   ; stop bit
      end A
      jmp idle
```

The start edge sets `t0` from the seen edge. Each bit then moves `t0` forward by exactly one bit time.
A parity bit is one more line before the stop bit: `A: TX = par at bit min lo max hi of t0 set t0`.
The receiver checks that the center half of each cell is stable. A usual UART takes only samples.

### 9.2 SPI, CPHA = 0 (modes 0 and 2)

`lead` and `trail` are `rise` and `fall` for mode 0. They are `fall` and `rise` for mode 2.
Tag 0 is a data byte. Tag 1 ends the transfer.

```
time half  = 500ns      ; SCK = 1 MHz
time halfm = 400ns
time dly   = 100ns
time valid = 200ns
time gap   = 1us
line CS   idle A high pushpull
line SCK  idle A !lead pushpull
line MOSI idle A low  pushpull
line MISO idle none pushpull
let lead  = rise        ; mode 2: fall
let trail = !lead
order msb

idle: A: CS fall          at gap  min half  max inf   of t1 set t0 wait tx
      A: MOSI = data      at dly  min T0    max valid of t0
      B: MISO = data      at dly  min T0    max valid of t0
      A: SCK lead         at half min halfm max inf   of t0 set t1
bits: A: SCK trail        at half min halfm max inf   of t1 set t0
      A: MOSI = data      at dly  min T0    max valid of t0
      B: MISO = data      at dly  min T0    max valid of t0
      A: SCK lead         at half min halfm max inf   of t0 set t1
      loop c0, 7 -> bits
      end A
      end B
      A: SCK trail        at half min halfm max inf   of t1 set t0 wait tx
      A: MOSI = data      at dly  min T0    max valid of t0
      B: MISO = data      at dly  min T0    max valid of t0
      choice A:
        0: SCK lead       at half min halfm max inf   of t0 set t1 -> bits
        1: CS rise        at half min halfm max inf   of t0 set t1 -> stop
stop: drop A
      keep B              ; B sent one bit of a byte that A did not read
      B: MISO = z         at dly  min T0    max valid of t1
      mark 1
      jmp idle
```

### 9.3 SPI, CPHA = 1 (modes 1 and 3)

Times and lines are the same as in 9.2. `lead` is `rise` for mode 1 and `fall` for mode 3.

```
idle: A: CS fall          at gap  min half  max inf   of t1 set t0 wait tx
      A: SCK lead         at half min halfm max inf   of t0 set t1
bits: A: MOSI = data      at dly  min T0    max valid of t1
      B: MISO = data      at dly  min T0    max valid of t1
      A: SCK trail        at half min halfm max inf   of t1 set t0
      A: SCK lead         at half min halfm max inf   of t0 set t1
      loop c0, 7 -> bits
      A: MOSI = data      at dly  min T0    max valid of t1
      B: MISO = data      at dly  min T0    max valid of t1
      end A
      end B
      A: SCK trail        at half min halfm max inf   of t1 set t0 wait tx
      choice A:
        0: SCK lead       at half min halfm max inf   of t0 set t1 -> bits
        1: CS rise        at half min halfm max inf   of t0 set t1 -> stop
stop: drop A
      B: MISO = z         at dly  min T0    max valid of t1
      mark 1
      jmp idle
```

### 9.4 I2C, one controller, 100 kHz

Tags: 0 = data byte, 1 = stop (data 0x00), 2 = repeated start (data 0xFF).
For each byte that it reads, the controller sends one token: 0x00 for ACK or 0xFF for NACK.
For 400 kHz, change only the times: tLOW 1.3 us, tHIGH 0.6 us, tVD 0.9 us, tSUSTA 0.6 us, low 1.6 us, high 0.9 us,
dly 300 ns.

```
time tLOW  = 4.7us
time tHIGH = 4.0us      ; also tHD;STA and tSU;STO
time tVD   = 3.45us
time tSUSTA = 4.7us     ; repeated start setup
time low   = 5.0us      ; driven low time
time high  = 5.0us      ; driven high time
time dly   = 500ns      ; driven data delay
line SCL idle A high opendrain
line SDA idle A high opendrain
order msb

idle:  A:  SDA fall       at low  min tLOW  max inf of t2 set t1 wait tx
start: A:  SCL fall       at high min tHIGH max inf of t1 set t0 wait tx
addr:  A:  SDA = data     at dly  min T0    max tVD of t0
       A:  SCL rise       at low  min tLOW  max inf of t0 set t1
       A:  SCL fall       at high min tHIGH max inf of t1 set t0
       loop c0, 8 -> addr
       B:  SDA = mack     at dly  min T0    max tVD of t0
       end A
       br K == 1   -> ack9
       br A.0 == 1 -> rack

ack9:  AB: SCL rise       at low  min tLOW  max inf of t0 set t1 wait rx
       A:  SCL fall       at high min tHIGH max inf of t1 set t0 wait tx
turn:  A:  SDA = data     at dly  min T0    max tVD of t0
       A:  SCL rise       at low  min tLOW  max inf of t0 set t1
       choice A:
         0: SCL fall      at high min tHIGH max inf of t1 set t0 -> wbit
         1: SDA rise      at high min tHIGH max inf of t1 set t2 -> stop
         2: SDA fall      at high min tSUSTA max inf of t1 set t1 -> again
wbit:  A:  SDA = data     at dly  min T0    max tVD of t0
       A:  SCL rise       at low  min tLOW  max inf of t0 set t1
       A:  SCL fall       at high min tHIGH max inf of t1 set t0
       loop c0, 7 -> wbit
       B:  SDA = ack      at dly  min T0    max tVD of t0
       end A
       jmp ack9

rack:  AB: SCL rise       at low  min tLOW  max inf of t0 set t1 wait tx wait rx
       A:  SCL fall       at high min tHIGH max inf of t1 set t0
rbit:  B:  SDA = data     at dly  min T0    max tVD of t0
       A:  SCL rise       at low  min tLOW  max inf of t0 set t1
       A:  SCL fall       at high min tHIGH max inf of t1 set t0
       loop c0, 8 -> rbit
       end B
       A:  SDA = data     at dly  min T0    max tVD of t0   ; ACK or NACK token
       drop A
       br A.0 == 0 -> rack
       A:  SCL rise       at low  min tLOW  max inf of t0 set t1
       A:  SCL fall       at high min tHIGH max inf of t1 set t0 wait tx
       jmp turn

stop:  drop A
       mark 1
       jmp idle
again: drop A
       mark 2
       jmp start
```

**Clock stretching.** There is no special case. `SCL rise` is complete only when the line rises, and `t1` starts then.
If a target holds SCL low, the controller waits. A Janus target stretches in the ninth clock: the event is `AB`,
so the target holds SCL until its host is ready.

## 10. Search for cases that do not fit

The first version had one event at a time, and each event waited for its own edge. These cases broke it:

| Case | Problem | Correction |
|---|---|---|
| Two equal UART bits | There is no edge, so the event is never complete | Level events |
| UART bit clock | There is no edge that can set the anchor | Level events set an anchor to the scheduled time |
| SPI full duplex | MOSI and MISO change at the same time | One window slot for each line; level events do not wait |
| I2C target stretches | Its hold of SCL cannot be seen, and both sides release | `AB` events |
| I2C ACK, then a low data bit | A change of owner makes a glitch | Early pull on a low open-drain line |
| I2C stop and repeated start | SDA must be correct before the choice can be seen | The tag is in the word; the first bit is normal data |
| I2C address of another target | The target must not stretch or answer | `mack` and the mute condition |
| SPI target starts a byte that is not read | The byte is lost | `keep` |
| Target that stretches first, then sets SDA | The `tVD` window is too strict | `max next` |
| SWD and MISO turnaround | A push-pull line changes owner | `z` |
| Manchester code | The edge direction is the data | `edge to data`, and `~data` |
| WS2812 | The data is a pulse width | Rise, then a data level, then a low level |
| 1-Wire presence | No edge is also an answer | `quiet` alternative |

These cases do **not** fit. They are known limits:

1. **10 Mbit Ethernet.** Half a bit is 3 cycles at 60 MHz. An engine needs 5 cycles from edge to edge.
   This needs a dedicated bit unit, not a contract program.
2. **Multiple I2C controllers.** CONTEND finds the loss of arbitration, but the loser must change its role.
   The host must do that. It is not fast enough to continue in the same transfer.
3. **Abort in the middle of a byte**, for example an I2C stop in a byte. The engine reports STRAY and can jump to
   its recovery address. It does not follow the abort as a legal branch.
4. **Both sides start at the same time**, for example PS/2 when host and device start together. See mixed choice.
5. **Length fields.** A program cannot load a loop counter from data. The side that sends ends the transfer with a tag.
6. **More than four lines** in one contract.
7. **CRC, bit stuffing, and NRZI.** These need the bit unit (stretch function).

## 11. Exact cycle rules

The model in `sw/janus/model.py` obeys these rules. The RTL must agree on each cycle.

1. **Input.** Two flip-flops synchronize each line. A change at the pin in cycle `c` is seen in cycle `c+2`.
2. **Issue.** An instruction that does not wait takes one cycle. An event that issues in cycle `k` can change its
   output at the start of cycle `k+2` or later.
3. **Completion.** When an edge is seen in cycle `c+2`, the next instruction issues in cycle `c+3`.
   Thus the next driven edge can occur in cycle `c+5`.
4. **Drive.** The output register changes at the start of the cycle in which the anchor timer is equal to `at`,
   or as soon as rule 2 and the host waits permit.
5. **Start.** `cfg` drives the idle levels and then waits 8 cycles. The line monitor is off in this time.
   Other devices must hold their idle levels before it ends.
6. **Level close.** A timed level closes in the cycle with pin time `max + TOL`. A change in this cycle is permitted,
   and the sample includes it.
7. **Capture.** Each side captures one bit at most in each cycle. If two levels of one side close together, the
   lower line is first, and the other slot closes one cycle later. This also applies to `max next`.
8. **Violations.** The log stores one record at most for each cycle. A completed edge is first, then the lowest line.
   The log stores a record one cycle after the violation. It keeps the first 4 records until the host reads them.
   A counter continues to count.

**Faults.** A fault selects one event address and one occurrence, and acts only when this engine owns the event:

| Fault | Effect |
|---|---|
| shift | Adds a signed number of cycles to `at`. The result stays between 0 and the maximum of the timer. If a level window closes before the new time, the engine does not drive this value. |
| flip | Inverts the driven value of a level |
| missing | Does not drive. The saboteur continues as if the edge occurred at `at`, and the anchor has this time. |
| glitch | Inverts the line for 4 cycles, a given number of cycles after the drive. It has no effect on a `z` event. `halt` and the mute condition cancel it. |

An error in a data value inside its window is not a contract violation. Only constants and parity have a check.

## 12. Map to the mandatory rules

| Rule | Section | Rule | Section |
|---|---|---|---|
| 1 Event fields | 4 | 7 Choice | 6 |
| 2 Two or more anchors | 2 | 8 I2C choice | 9.4 |
| 3 Open windows only | 5 | 9 Time limits | 3 (`inf` is explicit) |
| 4 Complete when seen | 4.1 | 10 Line modes | 4.5 |
| 5 Clock stretching | 9.4 | 11 Tolerance | 3 |
| 6 Branch on visible data | 7 | 12 Host traffic | 4.6 |
