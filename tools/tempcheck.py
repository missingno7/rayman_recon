"""Would one hidden name more, one less, or one moved give the original stack homes? For a body whose instructions are right.

  python tools/tempcheck.py UNIT FUNC [COPY.c] [--seconds 10] [--jobs 8]

tools/slotorder.py finds the best declaration order with the compiler's own sorts (traced, docs/COMPILER.md "Order of equal stack
homes"). When pairs of homes are still in the wrong order, no order of these declarations helps. The last sort (comparator 5eb49) is an
unstable shell sort over ALL names of the function, temporaries included, so one name more or less anywhere moves the ties. This
replays that sort with one name of 1, 2, 4 or 8 bytes inserted at every place of its input, with every name dropped, and with every
name moved, and lists the changes that leave no pair in the wrong order. Idea: mdk_recon research/stackslots/invert.py (Watcom 11.0).

It says what kind of source change to look for (a temporary of that size, created where its neighbours are: an expression whose
value lives across a call, a split of one variable into two, a cast, `?:` against `if`), never what the source was. Diagnostic only.
Not modelled: a change of the rough sorts before it (conflict savings), and the reuse of homes between names of disjoint lifetimes.
"""
import argparse
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import slotorder as S  # noqa: E402
from common import background  # noqa: E402


def before_final(order, names, starts, user, group, ids0, start_list, savings, late, keep, fresh, count, size, first_flag, offset,
                 rank, width):
    """The input of the last sort and the ids, as slotorder.homes builds them."""
    ids = ids0.copy()
    for r in range(len(ids)):
        if group[r] >= 0:
            ids[r] = ids0[user[order[group[r]]]]
    a = np.empty(len(ids), np.int64)
    m = len(start_list)
    a[:m] = start_list
    for k in range(len(user)):
        a[starts[order[k]]] = names[k]
    for p in range(len(savings)):
        S.rough(a[:m], savings[p], late[p], ids)
        b = a[:m].copy()
        m = count[p]
        a[:m] = fresh[p, :m]
        for x in b:
            if keep[p, x]:
                a[m] = x
                m += 1
    return list(a[:m]), ids


def wrong(lst, ids, size, first_flag, offset, rank, width):
    a = np.array(lst, np.int64)
    S.final(a, size, first_flag, ids, offset)
    seen, done = [], set()
    for x in a:
        r = rank[x]
        if r >= 0 and r not in done:
            done.add(r)
            seen.append(r)
    return sum(seen[i] > seen[j] for i in range(len(seen)) for j in range(i+1, len(seen)))


def who(m, x, ids):
    """Name of a record: the declared variable, or a temporary, with its conflict savings in the last rough sort."""
    i = int(ids[x])
    sym = m.symbols.get(i)
    line = next((m.lines[k] for j, k in m.movable if j == i), None)
    sav = m.args[6][-1][x] if len(m.args[6]) else -1
    return (line.strip(' ;') if line else f'temporary id {i}' if not sym else f'name {sym[0]} id {i}')+(f', savings {sav}' if sav >= 0 else '')


def check(m, order):
    args = m.args
    size, first_flag, offset, rank, width = args[11], args[12], args[13], args[14], args[15]
    lst, ids = before_final(np.array(order, np.int64), *args)
    base = wrong(lst, ids, size, first_flag, offset, rank, width)
    found = []
    new = len(ids)
    for s in (1, 2, 4, 8):                                              # one name more
        ids2, size2 = np.append(ids, 10**9), np.append(size, s)
        flag2, off2, rank2 = np.append(first_flag, False), np.append(offset, 0), np.append(rank, -1)
        for p in range(len(lst)+1):
            if not wrong(lst[:p]+[new]+lst[p:], ids2, size2, flag2, off2, rank2, width):
                found.append(f'insert a {s}-byte name at place {p} of {len(lst)} (before {who(m, lst[p], ids) if p < len(lst) else "the end"})')
    for p in range(len(lst)):                                           # one name less
        if not wrong(lst[:p]+lst[p+1:], ids, size, first_flag, offset, rank, width):
            found.append(f'drop place {p}: {who(m, lst[p], ids)}, {size[lst[p]]} bytes, {"has a home" if rank[lst[p]] >= 0 else "no home in DOS terms"}')
    for p in range(len(lst)):                                           # one name moved
        rest = lst[:p]+lst[p+1:]
        for q in range(len(lst)):
            if q != p and not wrong(rest[:q]+[lst[p]]+rest[q:], ids, size, first_flag, offset, rank, width):
                found.append(f'move place {p} ({who(m, lst[p], ids)}, {size[lst[p]]} bytes) to {q} (after {who(m, rest[q-1], ids) if q else "nothing"})')
    return base, len(lst), found


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('unit')
    ap.add_argument('function')
    ap.add_argument('copy', nargs='?')
    ap.add_argument('--seconds', type=float, default=10)
    ap.add_argument('--jobs', type=int, default=8)
    a = ap.parse_args()
    m = S.Model(a.unit, a.function, a.copy)
    print(f'{a.function}: {m.other} instructions differ besides stack places, {m.clash} uses of one home for two DOS homes, '
          f'{len(m.homes)} homes, {len(m.movable)} movable declarations, {m.now} pairs wrong in the present order')
    if m.other:
        print('  other instructions differ too: the replay below is only a lead')
    r, _ = S.solve(m, a.seconds, a.jobs)
    left, order = r[0]
    print(f'  best declaration order leaves {left} pairs wrong')
    if not left:
        print('  a declaration order is enough: python tools/slotorder.py', a.unit, a.function, a.copy or '', '--write OUT.c')
        return
    base, n, found = check(m, list(order))
    print(f'  replay of the last sort: {base} pairs wrong, {n} names')
    by = {}
    for f in found:
        by.setdefault(f.split()[0], []).append(f)
    for k, v in by.items():
        print(f'  {k}: {len(v)} changes give the original order')
        for x in v[:12]:
            print('    '+x)
    if not found:
        print('  no single name more, less or moved repairs it: two changes, a reuse of a home, or the rough sorts')


if __name__ == '__main__':
    background()
    main()
