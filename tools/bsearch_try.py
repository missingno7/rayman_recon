"""Score hand-written spellings of one function, many per compile (the fast inner loop for a person or an agent).

  python tools/bsearch_try.py UNIT FUNC FILE [FILE ...] [--src UNIT_COPY.c] [--asm N]

FILE: a unit copy or a file with one or more bodies `{ ... }` separated by a line of `=====`. Prints for every variant:
score, differing bytes, aligned instruction distance, wrong jump-table entries, size; 0 0 0 0 = exact in the batch.
--asm N prints the aligned instruction differences of the N best variants. --inplace also compiles them in the real unit
and reports tools/match.py's verdict (status, lost and gained functions). Diagnostic only.
"""
import argparse
import difflib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bsearch as B  # noqa: E402
from bsearch_edits import bounds  # noqa: E402
from common import BUILD, ROOT, background  # noqa: E402


def listing(code):
    return [(a, code[a:a+n], f'{m} {op}') for a, n, m, op in B.MD.disasm_lite(code, 0)]


def differences(u, body):
    with B.scratch() as td:
        mod, err = B.CC.run(u.flags, u.full(body).encode('latin1'), Path(td))
    if mod is None:
        return err[:500]
    ex = B.Extents(mod, u)
    k = next(i for i, (o, n) in enumerate(ex.pubs) if B.match.demangle(n) == u.name)
    _, got, names, table, _ = ex.result(k)
    a, b, out = listing(u.want), listing(got), []
    keys = [[x[0] for x in B.decode(c)[0]] for c in (u.want, got)]
    for op, l, r, s, t in difflib.SequenceMatcher(None, *keys, autojunk=False).get_opcodes():
        if op != 'equal':
            out += [f'  DOS  +{o:04x} {x}' for o, _, x in a[l:r]]+[f'  ours +{o:04x} {x}' for o, _, x in b[s:t]]+['']
    refs = dict(names)
    if len(got) == len(u.want):
        out += [f'  reference +{x:04x}: DOS {g[0]}:{g[1]:05x} ours {refs[x]}' for x, g in u.goal.items() if x in refs and refs[x] != g]
    bad = [i for i, (x, y) in enumerate(zip(u.table, table)) if x != y]
    return '\n'.join(out+([f'  wrong table entries {bad}'] if bad else []))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('unit')
    ap.add_argument('function')
    ap.add_argument('files', nargs='*')
    ap.add_argument('--src')
    ap.add_argument('--asm', type=int, default=0)
    ap.add_argument('--inplace', action='store_true')
    a = ap.parse_args()
    u = B.Unit(a.unit, a.src or ROOT/B.unit_entry(a.unit)['source'], a.function)
    B.start(u)
    bodies = [('source', u.src[u.h+len(u.head):u.b])]
    for f in a.files:
        t = Path(f).read_bytes().decode('latin1').replace('\r\n', '\n')
        if t.lstrip().startswith('{'):
            bodies += [(f'{Path(f).name}#{i}', x.strip('\n')) for i, x in enumerate(t.split('\n=====\n'))]
        else:
            x, y = bounds(t, a.function)
            bodies.append((f, t[x:y]))
    out = []
    for i in range(0, len(bodies), B.BATCH):
        part = B.compile_batch([b for _, b in bodies[i:i+B.BATCH]])
        for j, (n, b) in enumerate(bodies[i:i+B.BATCH]):
            r = part.get(j)
            print(f'{n}: '+(f'score {r[2]} bytes {r[3]} dist {r[4]} table {r[6]} size {r[1]}/{u.size}' if r else
                            'rejected (does not compile, or reads a local before it is set)'))
            if r:
                out.append((r[2], len(out), n, b))
    for s, _, n, b in sorted(out)[:max(a.asm, 1 if a.inplace else 0)]:
        print(f'--- {n}')
        if a.asm:
            print(differences(u, b))
        if a.inplace:
            print('in the unit:', *B.confirm(u, u.full(b), BUILD/'bsearch'/'try'/f'{a.unit}.{a.function}')[:3])


if __name__ == '__main__':
    background()
    main()
