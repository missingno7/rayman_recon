"""Try other effect declarations (contracts) of the inline-code pragmas that an open function uses.

  python tools/contracts.py --all [--jobs 6] | UNIT FUNC
  python tools/contracts.py --unproven     assembly routines with a register pragma that no STRICT function calls: their C prototype
                                           (argument order, widths) is our assumption too (docs/COMPILER.md "Prototypes of assembly routines")

The instructions of a `#pragma aux NAME = ...` are read off DOS, but what it declares to the compiler (modify / exact / nomemory) is
our assumption until a function that uses it is STRICT, and it decides how the surrounding code is scheduled and allocated. Found
2026-12-16: "int 3" with `modify exact []` kept load_big_ray and LOAD_ALL_FIX at one misplaced INT3; the plain "int 3" makes both exact.
Single registers matter too: the INT 21h drive check declared EBX changed, but DOS LOAD_CONTINUE_SCREEN saves only ECX and EDX, so the
original declaration left EBX out; with that the function, and InitPcSoundCard behind it, became exact. A declaration enters src only when
DOS shows it (which registers the users save and keep), and one helper keeps ONE contract: check every user with tools/verify.py.
Diagnostic only.
"""
import argparse
import json
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bsearch as B  # noqa: E402
from common import BUILD, ROOT, background  # noqa: E402

PRAGMA = re.compile(r'#pragma aux (\w+)\s*=((?:\s*\\?\n?\s*"[^"\n]*")+)((?:[^\n]*\\\n)*[^\n]*)')


def contracts(tail):
    t = ' '.join(re.sub(r'\\\n', ' ', re.sub(r'/\*.*?\*/', ' ', tail)).replace(';', ' ').split())
    bare = re.sub(r'\bmodify( exact)?( nomemory)?( \[[^\]]*\])?( nomemory)?', '', t)
    regs = re.search(r'modify(?: exact)?(?: nomemory)? (\[[^\]]*\])', t)
    out = {'no modify': bare, 'modify []': bare+' modify []'}
    if regs:
        out['modify '+regs[1]] = f'{bare} modify {regs[1]}'
        out['exact '+regs[1]] = f'{bare} modify exact {regs[1]}'
        out['exact nomemory '+regs[1]] = f'{bare} modify exact nomemory {regs[1]}'
        names = regs[1].strip('[]').split()
        kind = 'modify exact' if re.search(r'modify exact', t) else 'modify'
        for n in names:
            out[f'without {n}'] = f'{bare} {kind} [{" ".join(x for x in names if x != n)}]'
        for n in ('eax', 'ebx', 'ecx', 'edx', 'esi', 'edi'):
            if not any(n[1:] in x or (n[1]+'l') == x or (n[1]+'h') == x for x in names):
                out[f'with {n}'] = f'{bare} {kind} [{" ".join([*names, n])}]'
    return {k: ' '.join(v.split()) for k, v in out.items() if ' '.join(v.split()) != t}


def job(row):
    unit, name = row
    key = f'{unit}.{name}'
    try:
        src = BUILD/'best'/f'{key}.c'
        u = B.Unit(unit, src if src.exists() else ROOT/B.unit_entry(unit)['source'], name)
        B.start(u)
        root, text = u.src[u.h+len(u.head):u.b], u.src[:u.h]+(ROOT/'src'/'include'/'inline_helpers.h').read_text('latin1').replace('\r\n', '\n')
        base = B.compile_batch([root]).get(0)
        used = [(m[1], m[2], m[3]) for m in PRAGMA.finditer(text) if re.search(r'\b'+m[1]+r'\s*\(', root)]
        rows, top = [], u.src[:u.h]
        for n, code, tail in used:
            for label, c in contracts(tail).items():
                u.src = top+f'#pragma aux {n} = {" ".join(re.findall(chr(34)+"[^"+chr(34)+"]*"+chr(34), code))} {c};\n'+u.src[u.h:]
                h, b = u.h, u.b
                shift = u.src.index('\n', len(top))+1-len(top)
                u.h, u.b = h+shift, b+shift
                r = B.compile_batch([root]).get(0)
                u.src, u.h, u.b = top+u.src[len(top)+shift:], h, b
                if r:
                    rows.append((r[2], n, label))
        return dict(key=key, base=base[2], helpers=[n for n, _, _ in used], rows=sorted(rows)[:6])
    except Exception as e:
        return dict(key=key, error=repr(e)[:200])


def unproven():
    """{routine: [callers]} for the routines called only by open functions"""
    from bsearch_edits import bounds
    units = json.loads((ROOT/'config'/'units.json').read_text())['units']
    heads = {p: p.read_text('latin1').replace('\r\n', '\n') for p in (ROOT/'src').rglob('*.[ch]')}
    every = '\n'.join(heads.values())
    names = set(re.findall(r'#pragma aux (\w+)\s+(?:parm|value|modify)', every))
    for n in list(names):                       # the pragma of a typedef covers everything declared with it
        names |= set(re.findall(r'\b'+n+r'\s*\*?\s*\**(\w+)\s*[;,]', every))
    callers = {}
    for e in units.values():
        src = ROOT/e.get('source', '')
        if src.suffix != '.c' or src not in heads:
            continue
        for f, row in e.get('functions', {}).items():
            try:
                a, b = bounds(heads[src], f)
            except Exception:
                continue
            for n in set(re.findall(r'\b(\w+)\)?\s*\(', heads[src][a:b])) & names:
                callers.setdefault(n, []).append((row['status'] == 'STRICT', f'{src.stem}.{f}'))
    return {n: [f for _, f in sorted(c)] for n, c in sorted(callers.items()) if not any(s for s, _ in c)}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('unit', nargs='?')
    ap.add_argument('function', nargs='?')
    ap.add_argument('--all', action='store_true')
    ap.add_argument('--unproven', action='store_true')
    ap.add_argument('--jobs', type=int, default=6)
    a = ap.parse_args()
    if a.unproven:
        for n, c in unproven().items():
            print(f'{n:32} {", ".join(c)}')
        return
    if not a.all:
        print(json.dumps(job((a.unit, a.function)), indent=1))
        return
    todo = [(r['unit'], r['function']) for r in json.loads((BUILD/'best'/'index.json').read_text()) if r['score']]
    with ProcessPoolExecutor(a.jobs) as ex:
        for r in ex.map(job, todo):
            if r.get('error'):
                print(r['key'], r['error'])
            elif r['rows'] and r['rows'][0][0] < r['base']:
                print(r['key'], r['base'], '->', '; '.join(f'{s} {n} {c}' for s, n, c in r['rows'] if s < r['base']), flush=True)
    print(len(todo), 'functions')


if __name__ == '__main__':
    background()
    main()
