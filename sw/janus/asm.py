"""Janus assembler, static checker, and disassembler. Syntax: docs/ISA.md section 9."""
import re
from dataclasses import dataclass, field
from .isa import *

LEVELS = {"low": V_LOW, "high": V_HIGH, "data": V_DATA, "~data": V_NDATA, "ack": V_ACK, "mack": V_MACK,
          "par": V_PAR, "z": V_Z}
EDGES = {"fall": V_LOW, "rise": V_HIGH, "data": V_DATA}
INVERSE = {"rise": "fall", "fall": "rise", "low": "high", "high": "low"}
AS_LEVEL = {"rise": "high", "fall": "low"}
OWNERS = {"A": OWN_A, "B": OWN_B, "AB": OWN_AB}
UNITS = {"ns": 1e-9, "us": 1e-6, "ms": 1e-3, "s": 1.0}
MIN_LATENCY = 5


class AsmError(Exception):
    def __init__(self, line, msg):
        super().__init__(f"line {line}: {msg}")
        self.line = line


@dataclass
class Program:
    words: list = field(default_factory=list)
    times: list = field(default_factory=lambda: [0] * 16)
    names: dict = field(default_factory=dict)       # time name -> table index
    cycles: dict = field(default_factory=dict)      # time name -> cycles
    labels: dict = field(default_factory=dict)
    lines: dict = field(default_factory=dict)       # line name -> index
    src: list = field(default_factory=list)         # source line number of each word
    warnings: list = field(default_factory=list)


def assemble(text, clock=60e6, grace="20us", **defs):
    """Assemble `text`. `defs` replaces `time`, `let`, and `order` values of the source."""
    p, lets, secs, decl, items, pend = Program(), {}, {"T0": 0.0}, {}, [], []
    order, parity = "msb", "even"
    used = set()

    def seconds(s, ln):
        m = re.fullmatch(r"([\d.]+)\s*(\w+)", s.strip())
        if not m:
            raise AsmError(ln, f"incorrect time '{s}'")
        u = m[2]
        if u in UNITS:
            return float(m[1]) * UNITS[u]
        if u == "cycles":
            return float(m[1]) / clock
        if u in secs:
            return float(m[1]) * secs[u]
        raise AsmError(ln, f"unknown unit or time '{u}'")

    def sub(tok):
        neg = tok.startswith("!")
        t = tok.lstrip("!")
        if t in lets:
            t = sub(lets[t])
        return INVERSE.get(t, t) if neg else t

    choice = None
    for ln, raw in enumerate(text.splitlines(), 1):
        s = raw.split(";")[0].strip()
        if not s:
            continue
        w = s.split()
        if w[0] in ("time", "let"):
            m = re.fullmatch(r"(time|let)\s+(\w+)\s*=\s*(.+)", s)
            if not m:
                raise AsmError(ln, f"incorrect '{w[0]}' line")
            v = str(defs[m[2]]) if m[2] in defs else m[3].strip()
            used.add(m[2])
            if m[1] == "let":
                lets[m[2]] = v
            else:
                secs[m[2]] = seconds(v, ln)
            continue
        if w[0] == "order":
            order = defs.get("order", w[1]); used.add("order")
            continue
        if w[0] == "parity":
            parity = defs.get("parity", w[1]); used.add("parity")
            continue
        if w[0] == "line":
            if len(w) == 5 and w[3] == "none":      # no idle owner: the level is not used
                w.insert(4, "high")
            if len(w) != 6 or w[2] != "idle" or w[3] not in ("A", "B", "none") or \
                    w[5] not in ("pushpull", "opendrain"):
                raise AsmError(ln, "use: line NAME idle A|B|none LEVEL pushpull|opendrain")
            if len(decl) == 4:
                raise AsmError(ln, "a program can have 4 lines only")
            lev = AS_LEVEL.get(sub(w[4]), sub(w[4]))
            if lev not in ("low", "high"):
                raise AsmError(ln, f"incorrect idle level '{w[4]}'")
            decl[w[1]] = dict(owner={"none": 0, "A": 1, "B": 2}[w[3]], level=int(lev == "high"),
                              od=int(w[5] == "opendrain"))
            continue
        m = re.match(r"(\w+):\s*(.*)", s)
        if m and m[1] not in OWNERS and not re.fullmatch(r"\d(A|B)?", m[1]):
            if m[1] in p.labels:
                raise AsmError(ln, f"label '{m[1]}' is used two times")
            p.labels[m[1]] = len(items) + 1
            s = m[2]
            if not s:
                continue
        m = re.fullmatch(r"choice\s+(A|B):", s)
        if m:
            choice = [OWNERS[m[1]], 0]
            continue
        m = re.match(r"(\d)(A|B)?:\s*(.*)", s)
        if m:
            if choice is None or int(m[1]) != choice[1] or choice[1] > 3:
                raise AsmError(ln, "alternatives must follow 'choice' and have the numbers 0, 1, 2, 3")
            choice[1] += 1
            items.append((ln, "alt", (OWNERS[m[2]] if m[2] else choice[0], m[3])))
            continue
        choice = None
        items.append((ln, "ins", s))

    bad = set(defs) - used
    if bad:
        raise AsmError(0, f"the program does not define {sorted(bad)}")
    p.lines = {n: i for i, n in enumerate(decl)}
    cfg = list(decl.values()) + [dict(owner=0, level=1, od=0)] * (4 - len(decl))
    p.words.append(encode(CFG, lines=cfg, lsb=int(order == "lsb"), odd=int(parity == "odd")))
    p.src.append(0)
    p.names["T0"], p.cycles["T0"] = 0, 0

    def tidx(name, ln, kind):
        if name in ("inf", "next"):
            if name != {"edge": "inf", "level": "next"}.get(kind):
                raise AsmError(ln, f"'{name}' is not permitted here")
            return T_INF
        if name not in secs:
            raise AsmError(ln, f"unknown time '{name}'")
        if name not in p.names:
            i = len(p.names)
            if i >= T_GRACE:
                raise AsmError(ln, "a program can use 13 different times only")
            p.names[name] = i
            c = round(secs[name] * clock)
            try:
                p.times[i] = time_encode(c)
            except ValueError as e:
                raise AsmError(ln, str(e))
            p.cycles[name] = time_decode(p.times[i])
            if p.cycles[name] != c:
                p.warnings.append(f"time '{name}' is rounded from {c} to {p.cycles[name]} cycles")
        return p.names[name]

    def window(s, ln, kind):
        m = re.search(r"\bat\s+(\w+)\s+min\s+(\w+)\s+max\s+(\w+)\s+of\s+t([012])\b(.*)$", s)
        if not m:
            raise AsmError(ln, "a window is necessary: at X min X max X of t0|t1|t2")
        rest = m[5]
        st = re.search(r"\bset\s+t([012])\b", rest)
        f = dict(at=tidx(m[1], ln, "at"), min=tidx(m[2], ln, "min"), max=tidx(m[3], ln, kind),
                 ref=int(m[4]), set=int(st[1]) + 1 if st else 0,
                 wtx=int(bool(re.search(r"\bwait tx\b", rest))), wrx=int(bool(re.search(r"\bwait rx\b", rest))))
        left = re.sub(r"\bset t[012]\b|\bwait [tr]x\b|->\s*\w+", "", rest).strip()
        if left:
            raise AsmError(ln, f"unknown text '{left}'")
        lo, at = p.cycles[m[2]], p.cycles[m[1]]
        hi = None if f["max"] == T_INF else p.cycles[m[3]]
        if at < lo or (hi is not None and at > hi):
            raise AsmError(ln, f"impossible window: min {lo}, at {at}, max {hi} cycles")
        if hi is not None and hi < MIN_LATENCY:
            p.warnings.append(f"line {ln}: the window ends {hi} cycles after t{m[4]}; an engine needs "
                              f"{MIN_LATENCY} cycles from an edge to its next edge")
        return s[:m.start()].strip(), f

    def lineno(n, ln):
        if n not in p.lines:
            raise AsmError(ln, f"unknown line '{n}'")
        return p.lines[n]

    def label(s, ln):
        m = re.search(r"->\s*(\w+)\s*$", s)
        if not m or m[1] not in p.labels:
            raise AsmError(ln, f"unknown label '{m[1] if m else ''}'")
        return p.labels[m[1]]

    for i, (ln, kind, s) in enumerate(items):
        if kind == "alt":
            owner, s = s
            last = i + 1 == len(items) or items[i + 1][1] != "alt" or re.match(r"choice", str(items[i + 1][2]))
            q = re.fullmatch(r"quiet on (\w+) max (\w+) of t([012])(?: set t([012]))?\s*->\s*\w+", s)
            if q:
                mx = tidx(q[2], ln, "quiet")
                f = dict(line=int(q[1][1:]) if re.fullmatch(r"L[0-3]", q[1]) else lineno(q[1], ln), value=0,
                         quiet=1, at=0, min=0, max=mx, ref=int(q[3]), set=int(q[4]) + 1 if q[4] else 0)
            else:
                head, f = window(s, ln, "edge")
                h = head.split()
                if len(h) != 2 or sub(h[1]) not in ("rise", "fall"):
                    raise AsmError(ln, "an alternative must be LINE rise|fall")
                if f.pop("wtx") + f.pop("wrx"):
                    raise AsmError(ln, "an alternative cannot have 'wait'")
                f.update(line=lineno(h[0], ln), value=int(sub(h[1]) == "rise"), quiet=0)
            p.words.append(encode(ALT, owner=owner, last=int(bool(last)), target=label(s, ln), **f))
        else:
            p.words.append(_plain(s, ln, window, lineno, label, tidx, sub, cfg))
        p.src.append(ln)
    if len(p.words) > MEM_WORDS:
        raise AsmError(0, f"the program has {len(p.words)} words; the limit is {MEM_WORDS}")
    p.times[T_GRACE] = time_encode(round(seconds(grace, 0) * clock))
    _flow(p, cfg)
    return p


def _plain(s, ln, window, lineno, label, tidx, sub, cfg):
    w = s.split()
    if s == "halt":
        return 0
    if w[0] == "jmp":
        return encode(BR, always=1, src=0, bit=0, val=0, target=label("-> " + w[1], ln))
    m = re.match(r"loop\s+c([01]),\s*(\d+)\s*->", s)
    if m:
        if not 1 <= int(m[2]) <= 256:
            raise AsmError(ln, "a loop count must be 1 to 256")
        return encode(LOOP, ctr=int(m[1]), n=int(m[2]), target=label(s, ln))
    m = re.match(r"br\s+(?:(A|B)\.([0-7])|K)\s*==\s*([01])\s*->", s)
    if m:
        return encode(BR, always=0, src={"A": SRC_A, "B": SRC_B, None: SRC_K}[m[1]], bit=int(m[2] or 0),
                      val=int(m[3]), target=label(s, ln))
    if w[0] == "br":
        raise AsmError(ln, "a branch can use only data that was on the bus: A.0 to A.7, B.0 to B.7, or K")
    if w[0] in ("end", "drop", "keep") and len(w) == 2 and w[1] in ("A", "B"):
        return encode(WORD, fn={"end": W_END, "drop": W_DROP, "keep": W_KEEP}[w[0]], side=OWNERS[w[1]], mark=0)
    if w[0] == "mark" and len(w) == 2 and w[1].isdigit() and int(w[1]) < 256:
        return encode(WORD, fn=W_MARK, side=0, mark=int(w[1]))
    m = re.fullmatch(r"quiet at (\w+) of t([012])(?: set t([012]))?", s)
    if m:
        return encode(EDGE, owner=OWN_NONE, line=0, value=0, ref=int(m[2]), set=int(m[3]) + 1 if m[3] else 0,
                      wrx=0, wtx=0, at=tidx(m[1], ln, "at"), min=0, max=0)
    m = re.match(r"(A|B|AB):\s*(.*)", s)
    if not m:
        raise AsmError(ln, f"unknown instruction '{s}'")
    owner, body = OWNERS[m[1]], m[2]
    level = "=" in body
    head, f = window(body, ln, "level" if level else "edge")
    h = head.replace("=", " ").split()
    if len(h) != 2:
        raise AsmError(ln, "use LINE = LEVEL or LINE rise|fall|data")
    table = LEVELS if level else EDGES
    v = sub(h[1])
    if v not in table:
        raise AsmError(ln, f"incorrect value '{v}' for {'a level' if level else 'an edge'}")
    l = lineno(h[0], ln)
    if level and f["wtx"] + f["wrx"]:
        raise AsmError(ln, "only an edge can wait for the host")
    if level and f["set"] and f["max"] == T_INF:
        raise AsmError(ln, "a level with 'max next' cannot set an anchor")
    if owner == OWN_AB and not cfg[l]["od"]:
        raise AsmError(ln, "an AB event must be on an open-drain line")
    if table[v] == V_DATA and not level and f["wtx"] + f["wrx"]:
        raise AsmError(ln, "an edge to data cannot wait for the host")
    return encode(LEVEL if level else EDGE, owner=owner, line=l, value=table[v], **f)


def _flow(p, cfg):
    """Examine all paths: owner changes on push-pull lines, anchors without a value, and the end of memory."""
    n = len(p.words)
    holder0 = tuple({0: None, 1: 0, 2: 1}[c["owner"]] for c in cfg)
    seen, todo = set(), [(1, holder0, frozenset())]
    while todo:
        pc, hold, anch = todo.pop()
        if (pc, hold, anch) in seen:
            continue
        seen.add((pc, hold, anch))
        if pc >= n:
            raise AsmError(p.src[-1], "the program continues after its last instruction")
        d = decode(p.words[pc])
        op, ln = d["op"], p.src[pc]
        if op == HALT:
            continue
        if op in (EDGE, LEVEL, ALT):
            if d["ref"] not in anch and not (op == EDGE and d["owner"] != OWN_NONE and d["max"] == T_INF):
                raise AsmError(ln, f"no event has set the anchor t{d['ref']}; the first event must be an edge "
                                   "with 'max inf'")
            before = anch
            if d["set"]:
                anch = anch | {d["set"] - 1}
        if op in (EDGE, LEVEL, ALT) and not (op == EDGE and d["owner"] == OWN_NONE) and not d.get("quiet"):
            l, o = d["line"], d["owner"]
            if not cfg[l]["od"]:
                if hold[l] is not None and hold[l] != o:
                    raise AsmError(ln, "incorrect owner: the other side still drives this push-pull line; "
                                       "use a 'z' event first")
                new = None if op == LEVEL and d["value"] == V_Z else o
                h = list(hold); h[l] = new
                if op != ALT:
                    hold = tuple(h)
                elif op == ALT:
                    todo.append((d["target"], tuple(h), anch))
        if op == ALT:
            if cfg[d["line"]]["od"] or d["quiet"]:
                todo.append((d["target"], hold, anch))
            # After the last alternative, the engine continues here if no alternative can occur.
            todo.append((pc + 1, hold, before))
        elif op == LOOP:
            todo += [(d["target"], hold, anch), (pc + 1, hold, anch)]
        elif op == BR:
            todo.append((d["target"], hold, anch))
            if not d["always"]:
                todo.append((pc + 1, hold, anch))
        else:
            todo.append((pc + 1, hold, anch))


def disassemble(words, times):
    """Return source that assembles to the same words and times."""
    out, ds = [], [decode(w) for w in words]
    c = ds[0]
    for i in range(1, 14):
        out.append(f"time X{i} = {time_decode(times[i])} cycles")
    inv_l, inv_e = {v: k for k, v in LEVELS.items()}, {v: k for k, v in EDGES.items()}
    own = {v: k for k, v in OWNERS.items()}
    for i, l in enumerate(c["lines"]):
        out.append(f"line L{i} idle {['none', 'A', 'B'][l['owner']]} {['low', 'high'][l['level']]} "
                   f"{['pushpull', 'opendrain'][l['od']]}")
    out += [f"order {['msb', 'lsb'][c['lsb']]}", f"parity {['even', 'odd'][c['odd']]}"]
    # Use each time once, in index order, so that the assembler gives the same indexes.
    tn = lambda i: "T0" if i == 0 else f"X{i}"
    group = 0
    for pc, d in enumerate(ds[1:], 1):
        op = d["op"]
        st = f" set t{d['set'] - 1}" if d.get("set") else ""
        if op == ALT:
            if group == 0:
                out.append((pc, f"choice {own[d['owner']]}:"))
            o = own[d["owner"]]
            if d["quiet"]:
                t = f"quiet on L{d['line']} max {tn(d['max'])} of t{d['ref']}{st} -> n{d['target']}"
            else:
                mx = "inf" if d["max"] == T_INF else tn(d["max"])
                t = (f"L{d['line']} {['fall', 'rise'][d['value']]} at {tn(d['at'])} min {tn(d['min'])} "
                     f"max {mx} of t{d['ref']}{st} -> n{d['target']}")
            out.append((pc, f"{group}{o}: {t}"))
            group = 0 if d["last"] else group + 1
            continue
        if op == HALT:
            t = "halt"
        elif op == LOOP:
            t = f"loop c{d['ctr']}, {d['n']} -> n{d['target']}"
        elif op == BR:
            src = "K" if d["src"] == SRC_K else f"{'AB'[d['src'] & 1]}.{d['bit']}"
            t = f"jmp n{d['target']}" if d["always"] else f"br {src} == {d['val']} -> n{d['target']}"
        elif op == WORD:
            t = f"mark {d['mark']}" if d["fn"] == W_MARK else f"{['end', 'drop', 'keep'][d['fn']]} {'AB'[d['side']]}"
        elif d["owner"] == OWN_NONE:
            t = f"quiet at {tn(d['at'])} of t{d['ref']}{st}"
        else:
            lev = op == LEVEL
            mx = ("next" if lev else "inf") if d["max"] == T_INF else tn(d["max"])
            val = f"= {inv_l[d['value']]}" if lev else inv_e[d["value"]]
            t = (f"{own[d['owner']]}: L{d['line']} {val} at {tn(d['at'])} min {tn(d['min'])} max {mx} "
                 f"of t{d['ref']}{st}{' wait tx' if d['wtx'] else ''}{' wait rx' if d['wrx'] else ''}")
        out.append((pc, t))
    res, targets = [], {d["target"] for d in ds if "target" in d}
    for x in out:
        if isinstance(x, str):
            res.append(x)
            continue
        pc, t = x
        if pc in targets and not re.match(r"\d[AB]:", t):
            res.append(f"n{pc}:")
        res.append("    " + t)
    return "\n".join(res) + "\n"
