"""Values the DOS code reads before every path to them has written them: marks of an uninitialised variable in the original C.

  python tools/unset.py [UNIT [FUNC]] [--strict]

Forward data flow over the original machine code: which bytes of the registers and of the stack frame are written on ALL paths. An
instruction that reads a register or a slot of which no byte is written on some path is reported. Such a function may need an unset
local to match, allowed only as a proven ORIGINAL_BUG (AGENTS.md, config/original_bugs.json), so look here before spending searches on it. A report is a question,
not a proof: the path may be impossible, and a value that is only moved may never be used. --strict runs the control: the same
report for STRICT functions, whose sources have no unset local. Diagnostic only, never touches matching.
"""
import argparse
import bisect
import json
import sys
from pathlib import Path

import capstone
from capstone import x86 as X

sys.path.insert(0, str(Path(__file__).resolve().parent))
import image  # noqa: E402
import match  # noqa: E402
from bsearch_edits import bounds, clean  # noqa: E402
from common import ROOT  # noqa: E402

PART = {}
for letter in 'abcd':
    r = 'e'+letter+'x'
    PART.update({r: (r, 0, 4), letter+'x': (r, 0, 2), letter+'l': (r, 0, 1), letter+'h': (r, 1, 1)})
for r in ('esi', 'edi', 'ebp'):
    PART.update({r: (r, 0, 4), r[1:]: (r, 0, 2)})
PARAMS = ('eax', 'edx', 'ebx', 'ecx')


def cells(name):
    r, at, n = PART[name]
    return {(r, i) for i in range(at, at+n)}


class Function:
    def __init__(self, img, start, end, params):
        self.img, self.start, self.end, self.params = img, start, end, params
        self.md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)
        self.md.detail = True
        self.ins = {}
        self.found = {}

    def at(self, a):
        if a not in self.ins:
            self.ins[a] = next(self.md.disasm(bytes(self.img.code[a:a+16]), a), None)
        return self.ins[a]

    def table(self, i):
        """Targets of `jmp [reg*4+table]`: entries up to the first one that does not point into this function."""
        o = i.operands[0]
        if o.type != X.X86_OP_MEM or o.mem.scale != 4:
            return None
        out, at = [], o.mem.disp & 0xffffffff
        while True:
            fx = self.img.fixups_in(1, at, at+1)
            to = fx[at][2] if at in fx and fx[at][1] == 1 else None
            if to is None or not self.start <= to < self.end:
                return out
            out.append(to)
            at += 4

    def popped(self, a):
        """Bytes of stack arguments the callee removes (`ret n` of the first return found in a straight walk)."""
        for i in self.md.disasm(bytes(self.img.code[a:a+0x3000]), a):
            if i.mnemonic == 'ret':
                return i.operands[0].imm if i.operands else 0
        return 0

    def run(self):
        entry = {c for r in self.params for c in cells(r)} | {('s', k) for k in range(64)}      # return address, stack arguments
        seen, work = {}, [(self.start, 0, frozenset(entry))]
        while work:
            a, sp, ok = work.pop()
            if a in seen:
                if seen[a][0] != sp:                # two stack depths: our model lost track, give up on this path
                    continue
                both = seen[a][1] & ok
                if both == seen[a][1]:
                    continue
                ok = both
            seen[a] = (sp, ok)
            i = self.at(a)
            if i is None or not (self.start <= a < self.end):
                continue
            work += self.step(i, sp, ok)
        # second pass with the final states: reports come from fixed points only
        self.found = {}
        for a, (sp, ok) in seen.items():
            if self.at(a) is not None and self.start <= a < self.end:
                self.step(self.at(a), sp, ok, True)
        return self.found

    def step(self, i, sp, ok, report=False):
        ok, m, ops, nxt = set(ok), i.mnemonic, i.operands, i.address+i.size
        name = i.reg_name

        def slot(o):
            """Stack bytes of a memory operand relative to the entry ESP, None for other memory or an indexed slot."""
            if o.type != X.X86_OP_MEM or name(o.mem.base) != 'esp' or o.mem.index:
                return None
            return {('s', sp+o.mem.disp+k) for k in range(o.size)}

        def need(c, what):
            if report and c and not c & ok:
                self.found[i.address] = f'{m} {i.op_str}', what

        if m == 'push':
            sp -= 4
            o = ops[0]
            if o.type == X.X86_OP_REG and name(o.reg) in PART:
                src = cells(name(o.reg))
                ok -= {('s', sp+k) for k in range(4)}
                ok |= {('s', sp+k) for k in range(4) if (PART[name(o.reg)][0], k) in ok}
            else:
                ok |= {('s', sp+k) for k in range(4)}
            return [(nxt, sp, frozenset(ok))]
        if m == 'pop':
            if ops[0].type == X.X86_OP_REG and name(ops[0].reg) in PART:
                r = PART[name(ops[0].reg)][0]
                ok = {c for c in ok if c[0] != r} | {(r, k) for k in range(4) if ('s', sp+k) in ok}
            return [(nxt, sp+4, frozenset(ok))]
        if m in ('add', 'sub') and ops[0].type == X.X86_OP_REG and name(ops[0].reg) == 'esp':
            if ops[1].type != X.X86_OP_IMM:
                return []
            return [(nxt, sp+(ops[1].imm if m == 'add' else -ops[1].imm), frozenset(ok))]
        if m.startswith('ret'):
            return []
        if m == 'jmp':
            if ops[0].type == X.X86_OP_IMM:
                return [(ops[0].imm, sp, frozenset(ok))]
            for r in (ops[0].mem.base, ops[0].mem.index) if ops[0].type == X.X86_OP_MEM else ():
                if r and name(r) in PART:
                    need(cells(name(r)), name(r))
            return [(t, sp, frozenset(ok)) for t in self.table(i) or []]
        if m == 'call':
            if ops[0].type == X.X86_OP_IMM:
                sp += self.popped(ops[0].imm)
            return [(nxt, sp, frozenset(ok | cells('eax')))]
        same = len(ops) == 2 and all(o.type == X.X86_OP_REG for o in ops) and ops[0].reg == ops[1].reg and m in ('xor', 'sub', 'sbb')
        const = m in ('or', 'and') and ops[1].type == X.X86_OP_IMM and ops[1].imm in (0, -1) and (m == 'or') == (ops[1].imm == -1)
        if not same and not const:
            for o in ops:
                if o.type == X.X86_OP_MEM:
                    for r in (o.mem.base, o.mem.index):
                        if r and name(r) in PART:
                            need(cells(name(r)), name(r))
                if m != 'lea' and o.access & capstone.CS_AC_READ:
                    if o.type == X.X86_OP_REG and name(o.reg) in PART:
                        need(cells(name(o.reg)), name(o.reg))
                    elif slot(o):
                        need(slot(o), f'slot {sp+o.mem.disp:#x}')
            shown = {name(o.reg) for o in ops if o.type == X.X86_OP_REG}
            for r in i.regs_access()[0]:            # implicit reads (string operations, shifts by CL, division)
                if name(r) in PART and name(r) not in shown and not any(o.type == X.X86_OP_MEM and r in (o.mem.base, o.mem.index) for o in ops):
                    need(cells(name(r)), name(r))
        whole = None
        if m == 'mov' and ops[1].type == X.X86_OP_REG and name(ops[1].reg) in PART and ops[0].size == ops[1].size:
            whole = {k for k, c in enumerate(sorted(cells(name(ops[1].reg)))) if c in ok}      # a copy of an unset value stays unset
        elif m == 'mov' and slot(ops[1]):
            whole = {k for k, c in enumerate(sorted(slot(ops[1]))) if c in ok}
        for o in ops:
            if o.access & capstone.CS_AC_WRITE or m == 'lea' and o is ops[0]:
                c = sorted(cells(name(o.reg))) if o.type == X.X86_OP_REG and name(o.reg) in PART else sorted(slot(o) or ())
                if whole is not None and o is ops[0]:
                    ok -= set(c)
                    c = [x for k, x in enumerate(c) if k in whole]
                ok |= set(c)
        for r in i.regs_access()[1]:
            if name(r) in PART:
                if whole is None or not (ops and ops[0].type == X.X86_OP_REG and PART[name(ops[0].reg)][0] == PART[name(r)][0]):
                    ok |= cells(name(r))
        # the address of a slot leaves the model: whatever lies above it counts as written
        if m == 'lea' and name(ops[1].mem.base) == 'esp' or m == 'mov' and ops[1].type == X.X86_OP_REG and name(ops[1].reg) == 'esp':
            low = sp+(ops[1].mem.disp if m == 'lea' else 0)
            ok |= {('s', k) for k in range(low, 0)}
        out = [(nxt, sp, frozenset(ok))]
        if m[0] == 'j' or m.startswith('loop'):
            out.append((ops[0].imm, sp, frozenset(ok)))
        return out


def parameters(text, func):
    """Registers that can carry arguments: none for (void), all four otherwise."""
    masked = clean(text)
    start, _ = bounds(text, func)
    head = masked[:start].rstrip()
    at = head.rindex(func)
    inside = head[at+len(func):].strip()[1:-1].strip()
    return () if inside in ('', 'void') else PARAMS


def scan(img, names, starts, text, func):
    """{address: (instruction, what)} of the reads of something unset in one function of the original."""
    at = names[func][1]
    try:
        params = parameters(text, func)
    except ValueError:
        params = PARAMS
    return Function(img, at, starts[bisect.bisect_right(starts, at)], params).run()


def tables():
    img = image.Image(None)
    names = match.Bindings(img).game
    return img, names, sorted({o for s, o in names.values() if s == 1})


def report(unit, func):
    u = json.loads((ROOT/'config/units.json').read_text())['units'][unit]
    return scan(*tables(), (ROOT/u['source']).read_text('latin1'), func)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('unit', nargs='?')
    ap.add_argument('func', nargs='?')
    ap.add_argument('--strict', action='store_true')
    a = ap.parse_args()
    img, names, starts = tables()
    total = hits = 0
    for unit, u in json.loads((ROOT/'config/units.json').read_text())['units'].items():
        if not u['source'].endswith('.c') or 'hmi' in u['source'] or a.unit and unit != a.unit:
            continue
        text = (ROOT/u['source']).read_text('latin1')
        for f, d in u.get('functions', {}).items():
            if f not in names or names[f][0] != 1 or a.func and f != a.func or not a.func and (d['status'] == 'STRICT') != a.strict:
                continue
            found = scan(img, names, starts, text, f)
            total += 1
            if found:
                hits += 1
                print(f'{unit}.{f}: '+'; '.join(f'{x:x} {t} ({w})' for x, (t, w) in sorted(found.items())[:6])+(f' ... {len(found)}' if len(found) > 6 else ''))
    print(f'{hits} of {total} functions read something unset on some path')


if __name__ == '__main__':
    main()
