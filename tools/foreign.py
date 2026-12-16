"""Instructions in open functions that no STRICT plain-C function of the game contains: marks of original inline code.

  python tools/foreign.py [--unit UNIT] [--pairs]

Every instruction is reduced to its form (mnemonic, operand kinds, immediate 0/1/other, opcode bytes before the operands). Forms seen in STRICT
functions that use no inline helper are what Watcom 10.6 C selects; a form that only open functions have is either inline code or a C
construct we have not found. --pairs also compares neighbouring instructions with their registers. Diagnostic only.
"""
import argparse
import bisect
import collections
import json
import re
import sys
from pathlib import Path

import capstone

sys.path.insert(0, str(Path(__file__).resolve().parent))
import image  # noqa: E402
import match  # noqa: E402
from bsearch_edits import bounds  # noqa: E402
from common import ROOT  # noqa: E402

PRAGMA = re.compile(r'#pragma aux (\w+)\s*=')


def forms(md, code, base):
    out = []
    for i in md.disasm(code, base):
        ops = []
        for o in i.operands:
            if o.type == capstone.x86.X86_OP_REG:
                ops.append(f'r{o.size*8}')
            elif o.type == capstone.x86.X86_OP_IMM:
                ops.append(str(o.imm) if o.imm in (0, 1) and i.mnemonic[0] != 'j' else 'imm')
            else:
                ops.append(f'm{o.size*8}')
        out.append((i.address, i.mnemonic+' '+','.join(ops)+' /'+bytes(i.opcode).rstrip(b'\0').hex(), f'{i.mnemonic} {i.op_str}'))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--unit')
    ap.add_argument('--pairs', action='store_true')
    a = ap.parse_args()
    img = image.Image(None)
    names = match.Bindings(img).game
    code = bytes(img.obj[1])
    starts = sorted(o for s, o in names.values() if s == 1)
    md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)
    md.detail = True
    shared = set(PRAGMA.findall((ROOT/'src/include/inline_helpers.h').read_text('latin1')))
    known, pairs, opened = collections.Counter(), collections.Counter(), []
    for unit, u in json.loads((ROOT/'config/units.json').read_text())['units'].items():
        if not u['source'].endswith('.c') or 'hmi' in u['source']:
            continue
        text = (ROOT/u['source']).read_text('latin1')
        helpers = shared | set(PRAGMA.findall(text))
        for h in re.findall(r'#include "(\w+_inline\.h)"', text):
            helpers |= set(PRAGMA.findall((ROOT/'src'/h).read_text('latin1')))
        for f, d in u.get('functions', {}).items():
            if f not in names or names[f][0] != 1:
                continue
            at = names[f][1]
            rows = forms(md, code[at:starts[bisect.bisect_right(starts, at)]], at)
            two = [(x[2]+' ; '+y[2]) for x, y in zip(rows, rows[1:])]
            if d['status'] == 'STRICT':
                try:
                    s, e = bounds(text, f)
                except Exception:
                    continue
                if not helpers & set(re.findall(r'\b(\w+)\s*\(', text[s:e])):
                    known.update(r[1] for r in rows)
                    pairs.update(two)
            elif not a.unit or a.unit == unit:
                opened.append((unit, f, rows, two))
    for unit, f, rows, two in opened:
        new = [(hex(at), text) for at, form, text in rows if not known[form]]
        if new:
            print(f'{unit}.{f}: '+'; '.join(f'{at} {text}' for at, text in new[:14])+(f' ... {len(new)}' if len(new) > 14 else ''))
        if a.pairs:
            print('   pairs: '+' | '.join(p for p in two if not pairs[p])[:1500])


if __name__ == '__main__':
    main()
