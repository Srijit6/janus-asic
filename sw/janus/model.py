"""Cycle-accurate golden model of the Janus engine. Source: docs/ISA.md, not the RTL.

Each call of Engine.step() is one clock cycle. It reads the registers of this cycle and the
pin levels of this cycle, and then calculates the registers of the next cycle.
"""
from collections import deque
from .isa import *

A, B, REF = "A", "B", "REF"
EARLY, LATE, MISSING, STRAY, VALUE, CONTEND = "EARLY", "LATE", "MISSING", "STRAY", "VALUE", "CONTEND"
SYNC = 2
GLITCH_WIDTH = 4
SETTLE = 8
LOG_DEPTH = 4
HOLD = 7                # a change is held for this number of cycles before it is a stray change


class Slot:
    def __init__(self):
        self.busy = False
        self.pc = 0
        self.age = 0
        self.force = self.driven = False


class Fault:
    """kind: shift, flip, missing, or glitch. pc and count select the event."""

    def __init__(self, kind, pc, count=0, arg=0):
        self.kind, self.pc, self.count, self.arg, self.seen = kind, pc, count, arg, 0


class Engine:
    def __init__(self, prog, times, role=A, tol=0, match=0, mask=0, on_violation="continue", recover=0,
                 fault=None, self_check=False, start=0, pins=(0, 1, 2, 3), fifo=8, name=""):
        self.mem = list(prog) + [0] * (MEM_WORDS - len(prog))
        self.T = [time_decode(x) for x in times]
        self.T[0] = 0
        self.role, self.tol, self.match, self.mask = role, tol, match, mask
        self.on_violation, self.recover, self.fault, self.self_check = on_violation, recover, fault, self_check
        self.pins, self.fifo, self.name = pins, fifo, name
        self.pc, self.state = start, "RUN"
        self.t = [TIMER_MAX] * 3
        self.slot = [Slot() for _ in range(4)]
        self.s1, self.s2, self.prev = [1] * 4, [1] * 4, [1] * 4
        self.oe, self.val, self.od, self.free = [0] * 4, [1] * 4, [0] * 4, [1] * 4
        self.cap, self.par, self.k, self.ctr = [0, 0], [0, 0], 0, [0, 0]
        self.ptr, self.lsb, self.odd, self.mute = 0, 0, 0, False
        self.wait_line = self.alt_i = 0
        self.glitch = None
        self.pend, self.page = [False] * 4, [0] * 4     # held change, and cycles since it was seen
        self.old = (0, 0)                               # (address, error) if a held change is a stray change,
                                                        # or None after `z`
        self.void = False                               # the word started with an empty transmit FIFO
        self.tx, self.rx, self.log = deque(), deque(), []
        self.record = None                      # violation of the last cycle: the log stores it in this cycle
        self.nviol, self.underflow, self.overflow = 0, False, False
        self.cycle, self.trace = 0, None

    # ---- helpers -------------------------------------------------------
    def active(self, owner):
        if self.role == REF or self.mute or owner == OWN_NONE:
            return False
        return owner == OWN_AB or owner == (OWN_A if self.role == A else OWN_B)

    def checks(self, s):
        return self.self_check or not s.mine

    def violation(self, pc, line, cause, err):
        if not self._violated:                  # one record for each cycle
            self.nviol += 1
            self.record = (pc, line, cause, max(-32768, min(32767, err)))
        self._violated = True

    def push(self, src, data):
        if self.mute:
            return
        if len(self.rx) >= self.fifo:
            self.overflow = True
        else:
            self.rx.append((src, data))

    def send(self, data, tag=0):
        """Host write to the transmit FIFO."""
        assert len(self.tx) < self.fifo, "transmit FIFO full"
        self.tx.append((tag, data))

    def _txbit(self):
        if not self.tx or self.void:
            self.void = self.underflow = True
            return 1
        d = self.tx[0][1]
        return (d >> (self.ptr if self.lsb else 7 - self.ptr)) & 1

    # ---- one clock cycle -----------------------------------------------
    def step(self, pinlevels):
        self._violated = False
        if self.record and len(self.log) < LOG_DEPTH:
            self.log.append(self.record)
        self.record = None
        t0 = list(self.t)                       # timers of this cycle
        tn = [x + 1 if x < TIMER_MAX else x for x in t0]
        lvl, chg = list(self.s2), [a != b for a, b in zip(self.s2, self.prev)]
        was_busy = [s.busy for s in self.slot]
        was_state = self.state
        # A second change in the first cycle of a slot: the slot examines it, and the held change is a stray change
        was_pend, page = list(self.pend), [0 if c else a for c, a in zip(chg, self.page)]
        timed_level = any(s.busy and s.kind == LEVEL and (not s.next or s.force) for s in self.slot)
        pending = {s.set for s in self.slot if s.busy and s.kind == LEVEL and s.set}
        tx_ok, rx_ok = bool(self.tx), len(self.rx) < self.fifo
        oe, val = list(self.oe), list(self.val)
        captured = set()
        done = None                             # slot of a completed edge, choice, or its time limit

        # Output drivers
        for l, s in enumerate(self.slot):
            if not s.busy or s.driven:
                continue
            tr = t0[s.ref]
            if s.kind == ALT and s.act == "set" and not (tx_ok and self.tx[0][0] == s.idx):
                continue
            if tr + 1 >= s.at and (s.act != "set" or ((tx_ok or not s.wtx) and (rx_ok or not s.wrx))):
                s.driven = True
                if s.act == "set" and not s.skip:
                    if self.od[l]:
                        oe[l], val[l] = 1 - s.dv, 0
                    else:
                        oe[l], val[l] = 1, s.dv
                elif s.act == "release":
                    oe[l] = 0
                if s.glitch is not None:
                    self.glitch = [l, s.glitch, GLITCH_WIDTH]

        # Line monitor: edges and choices first, because they close `next` levels
        for l, s in enumerate(self.slot):
            if not was_busy[l] or s.kind == LEVEL or done is not None:
                continue
            p, sat = t0[s.ref] - SYNC, t0[s.ref] == TIMER_MAX
            if s.quiet:
                if p >= s.max + self.tol or sat:
                    done = (l, s, t0[s.ref] - s.max + 1)
                continue
            if (chg[l] or was_pend[l]) and (s.v is None or lvl[l] == s.v):
                p -= page[l]
                self.pend[l] = False
                if chg[l] and was_pend[l] and self.old:
                    self.violation(self.old[0], l, STRAY, self.old[1])
                if self.checks(s):
                    if p + self.tol < s.min:
                        self.violation(s.pc, l, EARLY, p - s.min)
                    elif not s.inf and p > s.max + self.tol:
                        self.violation(s.pc, l, LATE, p - s.max)
                done = (l, s, SYNC + 1 + page[l])
                if not s.driven and s.kind == EDGE and not s.skip:      # the other side was first: join now
                    if s.act == "set":
                        oe[l], val[l] = (1 - s.dv, 0) if self.od[l] else (1, s.dv)
                    elif s.act == "release":
                        oe[l] = 0
                if s.capture is not None:
                    self._capture(s.capture, lvl[l])
                    captured.add(s.capture)
            elif s.skip and s.driven and s.kind != LEVEL:
                done = (l, s, 0)                # fault "missing": go on without the edge
            elif not s.inf and (p > s.max + self.tol + self.T[T_GRACE] or sat):
                if s.kind == ALT:               # this alternative cannot occur now
                    s.busy, s.age = False, 0
                else:
                    self.violation(s.pc, l, MISSING, self.T[T_GRACE])
                    done = (l, s, SYNC + 1)

        # Line monitor: levels and lines with no open window
        for l, s in enumerate(self.slot):
            if was_busy[l] and s.kind == LEVEL:
                p = t0[s.ref] - SYNC
                if was_pend[l]:
                    self.pend[l] = False
                    if (chg[l] or p - page[l] + self.tol < s.min) and self.old:
                        self.violation(self.old[0], l, STRAY, self.old[1])
                if chg[l] and p - page[l] + self.tol < s.min and self.checks(s):
                    self.violation(s.pc, l, EARLY, p - page[l] - s.min)
                if (chg[l] or was_pend[l]) and not s.next and p - page[l] > s.max + self.tol and self.checks(s):
                    self.violation(s.pc, l, LATE, p - page[l] - s.max)
                close = done is not None if s.next else p >= s.max + self.tol or t0[s.ref] == TIMER_MAX
                close = close or s.force
                if close and s.capture in (0, 1) and s.capture in captured:
                    close, s.force = False, True    # one capture for each side in each cycle
                if close:
                    if s.capture is not None:
                        if s.capture == SRC_K:
                            self.k = lvl[l]
                        else:
                            self._capture(s.capture, lvl[l])
                            captured.add(s.capture)
                    if s.expect is not None and lvl[l] != s.expect and self.checks(s):
                        self.violation(s.pc, l, VALUE, 0)
                    if s.mine and s.v is not None and s.owner != OWN_AB and lvl[l] != s.v:
                        self.violation(s.pc, l, CONTEND, 0)
                    if s.set:
                        tn[s.set - 1] = min(max(t0[s.ref] - s.at0 + 1, 0), TIMER_MAX)
                    s.busy, s.age = False, 0
                    self.free[l] = int(s.z)
            elif was_busy[l]:
                if not (done and done[0] == l):
                    if chg[l]:                  # edge in the wrong direction
                        self.violation(s.pc, l, STRAY, 0)
                    elif was_pend[l] and self.old:
                        self.violation(self.old[0], l, STRAY, self.old[1])
                self.pend[l] = False
            elif was_pend[l]:
                if chg[l] and self.free[l]:
                    self.page[l] = 0            # after `z`, only the last change is important
                elif chg[l] or self.page[l] == HOLD: # a second change, or no event for this line
                    if not self.free[l]:
                        self.violation(s.pc, l, STRAY, s.age + 1 - self.page[l])
                    self.pend[l] = False
            elif chg[l] and was_state in ("RUN", "WAIT"):
                self.pend[l], self.page[l] = True, 0
            if self.pend[l]:
                self.page[l] += 1
            else:
                self.page[l] = 0
            if not was_busy[l]:
                s.age = min(s.age + 1, 4095)

        if done:
            l, s, anchor = done
            if s.set:
                tn[s.set - 1] = min(max(anchor, 0), TIMER_MAX)
            for x in self.slot:
                if x.busy and x.kind != LEVEL:
                    x.busy, x.age = False, 0
            self.state = "RUN"
            if s.kind == ALT:
                self.pc = s.target
                self.alt_i = 0

        elif was_state == "WAIT":
            if not any(s.busy and s.kind != LEVEL for s in self.slot):      # no alternative can occur
                self.violation((self.pc - 1) % MEM_WORDS, 0, MISSING, 0)
                self.state, self.alt_i = "RUN", 0
        elif was_state == "SETTLE":             # lines go to their idle levels
            self.settle -= 1
            if self.settle == 0:
                self.state, self.free = "RUN", list(self._idle_free)

        # Instruction
        elif was_state == "RUN":
            self._execute(was_busy, timed_level, pending, t0, tn, lvl, rx_ok, oe, val)

        if self._violated and self.on_violation != "continue":
            self.state = "RUN"
            self.pend, self.page = [False] * 4, [0] * 4
            for s in self.slot:
                s.busy = False
            self.pc, self.alt_i = self.recover, 0
            self.ctr, self.par, self.ptr, self.mute, self.void = [0, 0], [0, 0], 0, False, False
            if self.on_violation == "stop":
                self._halt(oe)

        self.t, self.oe, self.val = tn, oe, val
        self.prev, self.s2, self.s1 = self.s2, self.s1, [pinlevels[p] for p in self.pins]
        self.cycle += 1

    def outputs(self):
        """(line pin, oe, value) for each line in this cycle."""
        out = []
        for l in range(4):
            oe, v = self.oe[l], self.val[l]
            if self.glitch and self.glitch[0] == l and self.glitch[1] == 0 and self.role != REF:
                if self.od[l]:
                    oe = 1 - oe
                else:
                    v = 1 - v
            out.append((self.pins[l], oe, v))
        return out

    def tick_glitch(self):
        g = self.glitch
        if g:
            if g[1]:
                g[1] -= 1
            else:
                g[2] -= 1
                if g[2] == 0:
                    self.glitch = None

    def _halt(self, oe):
        """Release all lines and turn the line monitor off."""
        self.state, self.glitch = "HALT", None
        self.pend, self.page = [False] * 4, [0] * 4
        for l in range(4):
            oe[l], self.slot[l].busy, self.free[l] = 0, False, 1

    def _capture(self, side, bit):
        self.cap[side] = (self.cap[side] << 1 | bit) & 0xFF
        self.par[side] ^= bit

    def _execute(self, was_busy, timed_level, pending, t0, tn, lvl, rx_ok, oe, val):
        d = decode(self.mem[self.pc])
        op, nxt = d["op"], (self.pc + 1) % MEM_WORDS
        if op == HALT:
            if not timed_level and not any(p and not f for p, f in zip(self.pend, self.free)) and not (self._violated and self.on_violation == "jump"):
                self._halt(oe)
            return
        if op == CFG:
            self.lsb, self.odd = d["lsb"], d["odd"]
            for l, c in enumerate(d["lines"]):
                self.od[l] = c["od"]
                own = {1: OWN_A, 2: OWN_B}.get(c["owner"], OWN_NONE)
                drive = self.active(own)
                val[l] = 0 if c["od"] else c["level"]
                oe[l] = int(drive and (not c["od"] or not c["level"]))
                self.free[l] = 1
            self.pend, self.page = [False] * 4, [0] * 4
            self._idle_free = [int(c["owner"] == 0) for c in d["lines"]]
            self.state, self.settle = "SETTLE", SETTLE
            self.pc = nxt
            return
        if op == LOOP:
            if self.ctr[d["ctr"]] == d["n"] - 1:
                self.ctr[d["ctr"]] = 0
                self.pc = nxt
            else:
                self.ctr[d["ctr"]] = (self.ctr[d["ctr"]] + 1) & 0xFF  # 8 bits, as in the RTL
                self.pc = d["target"]
            return
        if op == BR:
            if d["always"]:
                self.pc = d["target"]
            elif not timed_level:
                v = self.k if d["src"] == SRC_K else (self.cap[d["src"]] >> d["bit"]) & 1
                self.pc = d["target"] if v == d["val"] else nxt
            return
        if op == WORD:
            if timed_level:
                return
            self.pc = nxt
            if d["fn"] == W_MARK:
                self.push(2, d["mark"])
                return
            side = d["side"]
            if self.active(side):
                if d["fn"] != W_KEEP and self.tx and not self.void:
                    self.tx.popleft()
                self.ptr, self.void = 0, False
            elif d["fn"] == W_END:
                c = self.cap[side]
                self.push(side, int(f"{c:08b}"[::-1], 2) if self.lsb else c)
            self.par[side] = 0
            return
        # Events
        if d["ref"] + 1 in pending or d["set"] in pending:
            return
        if op == EDGE and d["owner"] == OWN_NONE:
            if t0[d["ref"]] - SYNC >= self.T[d["at"]]:
                if d["set"]:
                    tn[d["set"] - 1] = min(t0[d["ref"]] - self.T[d["at"]] + 1, TIMER_MAX)
                self.pc = nxt
            return
        l = d["line"]
        if was_busy[l]:
            return
        if op == LEVEL and d["value"] in (V_ACK, V_MACK, V_PAR) and timed_level:
            return
        self._arm(d, l, lvl, rx_ok, oe)
        if op == EDGE:
            self.state = "WAIT"
            self.pc = nxt
        elif op == ALT:
            self.alt_i += 1
            if d["last"]:
                self.state = "WAIT"
            self.pc = nxt
        else:
            self.pc = nxt

    def _arm(self, d, l, lvl, rx_ok, oe):
        s = self.slot[l]
        op, owner = d["op"], d["owner"]
        if op == ALT and not d["quiet"] and d["value"] == lvl[l] and not self.pend[l]:
            return                              # cannot occur
        if self.pend[l]:
            self.old = None if self.free[l] else (s.pc, s.age + 1 - self.page[l])
        mine = self.active(owner) and not d.get("quiet")
        s.force = False
        s.kind, s.pc, s.owner, s.ref, s.set = op, self.pc, owner, d["ref"], d["set"]
        s.wtx, s.wrx, s.idx, s.target = d["wtx"], d["wrx"], self.alt_i, d.get("target", 0)
        s.quiet = bool(d.get("quiet", 0))
        s.inf = op != LEVEL and d["max"] == T_INF
        s.next = op == LEVEL and d["max"] == T_INF
        s.at = s.at0 = self.T[d["at"]]
        s.min, s.max = self.T[d["min"]], self.T[d["max"]]
        s.skip, s.glitch, s.driven, s.z = False, None, False, d["value"] == V_Z and op != ALT
        s.capture = s.expect = None
        side = owner & 1 if owner != OWN_AB else 0
        v = None
        if op == ALT or d["value"] in (V_LOW, V_HIGH):
            v = s.expect = d["value"] & 1
        elif d["value"] in (V_DATA, V_NDATA):
            if d["value"] == V_DATA:
                s.capture = side
            if mine:
                v = self._txbit()
                if d["value"] == V_DATA:
                    self.ptr = (self.ptr + 1) % 8
                else:
                    v ^= 1
        elif d["value"] == V_PAR:
            v = s.expect = self.par[side] ^ self.odd
        elif d["value"] in (V_ACK, V_MACK):
            s.capture = SRC_K
            role_owner = self.role != REF and (owner == OWN_AB or owner == (0 if self.role == A else 1))
            if role_owner:
                if d["value"] == V_MACK:
                    c = self.cap[1 - side]
                    c = int(f"{c:08b}"[::-1], 2) if self.lsb else c
                    self.mute = bool((c ^ self.match) & self.mask)
                    mine = not self.mute
                    if self.mute:
                        oe[:], self.glitch = [0] * 4, None      # it drives nothing from now
                        for x in self.slot:
                            x.driven = x.driven or x.busy
                v = 0 if rx_ok else 1
        s.mine = mine
        # An edge to data accepts each change, also for the owner.
        s.v = None if s.z or (op == EDGE and d["value"] == V_DATA) else v
        s.act = None
        drive_v = v
        if mine:
            s.act = "release" if s.z else "set"
            f = self.fault
            if f and f.pc == self.pc:
                if f.seen == f.count:
                    if f.kind == "shift":
                        s.at = min(max(0, s.at + f.arg), TIMER_MAX)
                    elif f.kind == "flip" and op == LEVEL and v is not None:
                        drive_v = v ^ 1
                    elif f.kind == "missing":
                        s.skip = True
                    elif f.kind == "glitch" and not s.z:
                        s.glitch = f.arg
                f.seen += 1
        elif oe[l] and not s.quiet:
            if self.od[l]:
                s.act = "release"
            else:
                oe[l] = 0
        if s.act == "set":
            if s.v is not None:
                s.v = drive_v if op == LEVEL else s.v
            s.dv = drive_v
            if self.od[l] and lvl[l] == 0 and not s.skip and op != ALT:
                hold = drive_v == 0 or (owner == OWN_AB and op == EDGE and drive_v == 1)
                if hold:
                    oe[l] = 1
        s.busy = True
        self.free[l] = 0


class Bus:
    """Engines on shared protocol pins with pull-up resistors. `ext` maps a pin to a function of the cycle
    that returns 0 (pull low), 1 (drive high), or None."""

    def __init__(self, engines, ext=None, npins=8):
        self.engines, self.ext, self.npins, self.cycle = engines, ext or {}, npins, 0
        self.levels, self.fights, self.wave = [1] * npins, 0, None

    def resolve(self):
        low, high = [False] * self.npins, [False] * self.npins
        drv = [o for e in self.engines for o in e.outputs()]
        drv += [(p, 1, v) for p, f in self.ext.items() for v in [f(self.cycle)] if v is not None]
        for p, oe, v in drv:
            if oe:
                (high if v else low)[p] = True
        self.fights += sum(a and b for a, b in zip(low, high))
        return [0 if a else 1 for a in low]

    def step(self, n=1):
        for _ in range(n):
            self.levels = self.resolve()
            if self.wave is not None:
                self.wave.append(tuple(self.levels))
            for e in self.engines:
                e.tick_glitch()
                e.step(self.levels)
            self.cycle += 1
