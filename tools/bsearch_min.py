"""Reduce a bsearch hit to the smallest change from the starting source that still matches.

  python tools/bsearch_min.py UNIT FUNC build/bsearch/UNIT.FUNC/hit1.c [--src START.c] [--out DIR]

Token-level hunks between the two bodies are reverted one at a time, then in pairs, while the batch
object stays exact. The result is confirmed by the unchanged match.py in the real unit (--carrier: the same functions must be gained).
"""
import argparse
import difflib
import itertools
import re
import sys
from pathlib import Path

import bsearch as B

BLIND = False


def hunks(a, b):
    """Opcodes of the non-space tokens, with whitespace glued to the following token."""
    s = lambda t: re.findall(r'\s*(?:\w+|->|\+\+|--|&&|\|\||[-+*/%&|^<>=!]=|\S)|\s+$', t)
    x, y = s(a), s(b)
    kx, ky = [w.strip() for w in x], [w.strip() for w in y]
    return x, y, [o for o in difflib.SequenceMatcher(None, kx, ky, autojunk=False).get_opcodes()]


def build(x, y, ops, keep):
    out = []
    for n, (op, l, r, u, v) in enumerate(ops):
        out += x[l:r] if op == 'equal' or n not in keep else y[u:v]
    return ''.join(out)


def exact(bodies, table=False):
    """Bodies whose object has no difference (table: only the function's own jump table counts, for its carrier)."""
    good = set()
    for i in range(0, len(bodies), B.BATCH):
        for j, r in B.compile_batch(bodies[i:i+B.BATCH]).items():
            if r[6] == 0 if table else r[2] == 0:
                good.add(i+j)
    if not good and not table and BLIND:                                 # this function compiles differently at the end
        for i, b in enumerate(bodies[:300]):
            r = B.inplace(b)
            if r and r[2] == 0:
                return {i}
    return good


def reduce(root, hit, table=False):
    best, cost = hit, None
    while True:
        x, y, ops = hunks(root, best)
        live = [n for n, o in enumerate(ops) if o[0] != 'equal']
        size = lambda keep: sum(ops[n][2]-ops[n][1]+ops[n][4]-ops[n][3] for n in keep)
        tries = []
        for k in (1, 2, 3):
            if k == 3 and len(live) > 18:
                break
            tries += [tuple(n for n in live if n not in c) for c in itertools.combinations(live, k)]
        # contiguous runs, for moved blocks
        tries += [tuple(live[:i]+live[j:]) for i in range(len(live)) for j in range(i+4, len(live)+1)]
        tries = sorted(set(tries), key=size)[:20000]
        bodies = [build(x, y, ops, set(t)) for t in tries]
        found = None
        for i in range(0, len(bodies), 2400):
            g = exact(bodies[i:i+2400], table)
            if g:
                found = i+min(g)
                break
        if found is None or bodies[found] == best:
            return best, size(live)
        if cost is not None and size(tries[found]) >= cost:
            return best, cost
        best, cost = bodies[found], size(tries[found])


def main():
    global BLIND
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('unit')
    ap.add_argument('function')
    ap.add_argument('hits', nargs='+')
    ap.add_argument('--src')
    ap.add_argument('--carrier', action='store_true')
    ap.add_argument('--out', type=Path)
    a = ap.parse_args()
    B.start(B.Unit(a.unit, a.src or B.ROOT/B.unit_entry(a.unit)['source'], a.function))
    u = B.UNIT
    root = u.src[u.h+len(u.head):u.b]
    res = []
    for h in a.hits:
        body = u.body(Path(h).read_bytes().decode('latin1').replace('\r\n', '\n'))
        BLIND = not a.carrier and not exact([body])
        b, cost = reduce(root, body, a.carrier)
        res.append((cost, b, h))
    res.sort(key=lambda r: r[0])
    work = a.out or Path(a.hits[0]).parent
    for i, (cost, b, h) in enumerate(res[:4], 1):
        status, lost, gained, _ = B.confirm(u, u.full(b), work)
        p = work/f'min{i}.c'
        p.write_bytes(u.full(b).encode('latin1'))
        print(f'## {p.as_posix()} cost {cost} {status} lost {lost} gained {gained} (from {h})')
        print('\n'.join(difflib.unified_diff(root.split('\n'), b.split('\n'), lineterm='', n=1))[:6000])


if __name__ == '__main__':
    main()
