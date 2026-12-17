"""Compute the declaration order that gives the stack homes of DOS, from one traced compile.

  python tools/slotorder.py UNIT FUNC [COPY.c] [--seconds 10] [--jobs 8] [--write OUT.c]

Declarations get descending name ids. The compiler's name list starts in id order; unstable exchange sorts by conflict savings, new
temporaries in front, and a last unstable sort by size give the order of the homes (docs/COMPILER.md "Order of equal stack homes").
Everything except the ids is in one trace (tools/cgtrace.py), so an order is tried without compiling, thousands a second. For bodies
whose instructions are right and whose slots are not. The idea is from mdk_recon (research/stackslots/order.py).
"left" counts pairs of homes in the wrong order under the best declaration order. If it is not 0, no order of these declarations
helps: a variable, a scope or a temporary is different from the original.
"""
import argparse
import difflib
import json
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
from numba import njit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bsearch as B  # noqa: E402
import bsearch_ops  # noqa: E402
import bsearch_try  # noqa: E402
from common import BUILD, ROOT, background  # noqa: E402
from pipepool import Pool  # noqa: E402

NONE = 2147483647


@njit(cache=True)
def rough(a, savings, late, ids):
    """Order by conflict savings (comparator 62ba5)."""
    n = len(a)
    gap, up = n, 0
    while n > 1:
        gap = gap//2+up
        up ^= 1
        if gap == 0:
            gap = 1
        changed = True
        while changed:
            changed = False
            for i in range(n-gap):
                x, y = a[i+gap], a[i]
                if late[x] != late[y]:
                    first = not late[x]
                elif savings[x] < 0:
                    first = savings[y] < 0 and ids[x] > ids[y]
                else:
                    first = savings[y] < 0 or savings[x] > savings[y]
                if first:
                    a[i], a[i+gap] = x, y
                    changed = True
        if gap == 1:
            return


@njit(cache=True)
def final(a, size, first_flag, ids, offset):
    """Order of the homes (comparator 5eb49)."""
    n = len(a)
    gap, up = n, 0
    while n > 1:
        gap = gap//2+up
        up ^= 1
        if gap == 0:
            gap = 1
        changed = True
        while changed:
            changed = False
            for i in range(n-gap):
                x, y = a[i+gap], a[i]
                if first_flag[x] != first_flag[y]:
                    first = first_flag[x]
                elif size[x] != size[y]:
                    first = size[x] < size[y]
                else:
                    first = ids[x] == ids[y] and offset[x] > offset[y]
                if first:
                    a[i], a[i+gap] = x, y
                    changed = True
        if gap == 1:
            return


@njit(cache=True)
def homes(order, names, starts, user, group, ids0, start_list, savings, late, keep, fresh, count, size, first_flag, offset, rank, width):
    """Pairs of homes in the wrong order when the k-th movable declaration stands at place order[k]. names: the movable masters,
    starts: their places in the first list, group: movable number of every record or -1."""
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
        rough(a[:m], savings[p], late[p], ids)
        b = a[:m].copy()
        m = count[p]
        a[:m] = fresh[p, :m]
        for x in b:
            if keep[p, x]:
                a[m] = x
                m += 1
    final(a[:m], size, first_flag, ids, offset)
    seen, k = np.zeros(width, np.int64), 0
    done = np.zeros(width, np.bool_)
    for x in a[:m]:
        r = rank[x]
        if r >= 0 and not done[r]:
            done[r] = True
            seen[k] = r
            k += 1
    bad = 0
    for i in range(k):
        for j in range(i+1, k):
            bad += seen[i] > seen[j]
    return bad


@njit(cache=True)
def climb(seed, rounds, n, args):
    np.random.seed(seed)
    best, top, tried = 1 << 30, np.arange(n), 0
    for r in range(rounds):
        cur = np.arange(n) if r == 0 and seed % 1000 == 1 else np.random.permutation(n)
        score, stale = homes(cur, *args), 0
        while stale < 300 and score:
            x = cur.copy()
            for _ in range(np.random.randint(1, 4)):
                i, j = np.random.randint(n), np.random.randint(n)
                if np.random.random() < .5:
                    x[i], x[j] = x[j], x[i]
                else:
                    v = x[i]
                    if i < j:
                        x[i:j] = x[i+1:j+1].copy()
                    else:
                        x[j+1:i+1] = x[j:i].copy()
                    x[j] = v
            c = homes(x, *args)
            tried += 1
            stale = 0 if c < score else stale+1
            if c <= score:
                score, cur = c, x
        if score < best:
            best, top = score, cur.copy()
        if best == 0:
            break
    return best, top, tried


def trace(unit, name, text):
    """cgtrace of `name` in a private copy of the unit."""
    (BUILD/'cgtrace').mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='so', dir=BUILD/'tmp', ignore_cleanup_errors=True) as d:
        src = Path(d)/Path(B.unit_entry(unit)['source']).name
        src.write_bytes(text.encode('latin1'))
        for h in (ROOT/'src').glob('*.h'):
            shutil.copy(h, d)
        out = BUILD/'cgtrace'/('order_'+Path(d).name)
        try:
            r = subprocess.run([sys.executable, str(ROOT/'tools'/'cgtrace.py'), str(src), '--func', name, '--focus', '--out', str(out)],
                               capture_output=True, text=True)
            p = out/(name+'.json')
            if not p.exists():
                raise RuntimeError((r.stdout+r.stderr)[-600:])
            return json.loads(p.read_text(encoding='latin1'))
        finally:
            shutil.rmtree(out, ignore_errors=True)


def depths(listing):
    """(instruction, stack offset relative to the frame or None) with pushes and argument removal taken out."""
    out, d, on = [], 0, False
    for n, (_, _, x) in enumerate(listing):
        if x.startswith('sub esp') and not on:
            on = True
            out.append((x, None))
            continue
        m = re.search(r'\[esp(?: \+ (0x[0-9a-f]+|\d+))?\]', x)
        out.append((x, (int(m[1], 0) if m[1] else 0)-d if m else None))
        if on:
            if x.startswith('push'):
                d += 4
            elif x.startswith('pop'):
                d -= 4
            elif x.startswith('add esp,'):
                d -= int(x.split(',')[1], 0)
            elif x.startswith('call') and d and not any(y.startswith('add esp,') for _, _, y in listing[n+1:n+6]):
                d = 0                                                    # the callee removes its arguments
            d = 0 if x.startswith('ret') else max(d, 0)
    return out


def declared(body):
    """[(type and name text, start, end)] of plain declarators at function scope, with the text split to one per line first."""
    tree = bsearch_ops.Parser(body).block()
    lead = next((i for i, s in enumerate(tree.c) if s.k != 'decl'), len(tree.c))
    decls = tree.c[:lead]
    if not decls:
        return body, []
    lines = []
    for d in decls:
        if not d.c:
            lines.append(body[d.a:d.b])
        for it in d.c:
            lines.append(f'{d.op} {body[it.a:it.b]};')
    pad = '\n    '
    return body[:decls[0].a]+pad.join(lines)+body[decls[-1].b:], lines


class Model:
    def __init__(self, unit, name, path=None, body=None):
        self.u = u = B.Unit(unit, path or ROOT/B.unit_entry(unit)['source'], name)
        B.start(u)
        self.body, self.lines = declared(body or u.src[u.h+len(u.head):u.b])
        d = trace(unit, name, u.full(self.body))
        events = d['events']
        passes = [e for e in events if e['event'] == 'sort' and e['comparator'] == '0x62ba5']
        last = [e for e in events if e['event'] == 'sort' and e['comparator'] == '0x5eb49'][-1]

        def key(n):
            return n['id'], n['size'], n['offset']
        lists = [p['input'] for p in passes]+[last['input']]
        index = {}
        for names in lists:
            for n in names:
                index.setdefault(key(n), len(index))
        total, steps = len(index), len(passes)
        arr = np.zeros
        savings, late = np.full((steps, total), -1, np.int64), arr((steps, total), np.bool_)
        fresh, count, keep = arr((steps, total), np.int64), arr(steps, np.int64), arr((steps, total), np.bool_)
        for p, names in enumerate(lists[:-1]):
            for n in names:
                i = index[key(n)]
                savings[p, i] = -1 if n['conflict_savings'] is None else n['conflict_savings']
                late[p, i] = bool(n['flags'] & 256)
            old = {key(n) for n in names}
            keep[p, [index[key(n)] for n in lists[p+1] if key(n) in old]] = True                                # unused names drop out
            new = [index[key(n)] for n in lists[p+1] if key(n) not in old]
            fresh[p, :len(new)], count[p] = new, len(new)
        ids, size, offset, flag = (arr(total, np.int64) for _ in range(4))
        for names in lists:
            for n in names:
                i = index[key(n)]
                ids[i], size[i], offset[i], flag[i] = n['id'], n['size'], n['offset'], bool(n['flags'] & 512)
        self.symbols = {e['name']['id']: (e['name']['symbol'], e['name']['size']) for e in events if e['event'] == 'user_temp_created'}
        self.movable = self.assign()
        first = [index[key(n)] for n in lists[0]]
        where = {n['id']: i for i, n in enumerate(lists[0])}
        self.movable = [m for m in self.movable if m[0] in where]
        group = np.full(total, -1, np.int64)
        for k, (i, _) in enumerate(self.movable):
            group[ids == i] = k
        starts = np.array([where[i] for i, _ in self.movable], np.int64)
        masters = np.array([first[s] for s in starts], np.int64)
        rank, width = self.wanted(events, index, key, last)
        self.args = (masters, starts, masters, group, ids, np.array(first, np.int64), savings, late, keep, fresh, count, size,
                     flag.astype(np.bool_), offset, rank, width)
        self.now = homes(np.arange(len(self.movable)), *self.args)

    def assign(self):
        """[(name id, line number)] of the function-scope declarations, from symbol numbers; widths must agree."""
        params = self.u.head[self.u.head.index('(')+1:self.u.head.rindex(')')].strip()
        count = 0 if params in ('', 'void') else len(re.findall(r',(?![^()]*\))', params))+1
        by = {s: (i, w) for i, (s, w) in self.symbols.items()}
        bits = {'u8': 1, 's8': 1, 'u16': 2, 's16': 2, 'char': 1, 'short': 2, 'u32': 4, 's32': 4, 'int': 4, 'long': 4}

        def fits(base):
            good = 0
            for k, line in enumerate(self.lines):
                if base+k in by:
                    w = None if '[' in line else 4 if '*' in line else bits.get(line.split()[0])
                    if w and w != by[base+k][1]:
                        return -1
                    good += 1
            return good
        low = min(by, default=0)
        tries = sorted(range(low-len(self.lines)-count, max(by, default=0)+1), key=lambda b: (-fits(b), abs(b-low-count)))
        if not tries or fits(tries[0]) <= 0:
            return []
        base = low+count if fits(low+count) == fits(tries[0]) else tries[0]
        return [(by[base+k][0], k) for k in range(len(self.lines)) if base+k in by]

    def wanted(self, events, index, key, last):
        """rank of every record whose DOS home is known (0 = allocated first), and their number."""
        u = self.u
        with B.scratch() as td:
            mod, err = B.CC.run(u.flags, u.full(self.body).encode('latin1'), Path(td))
        ex = B.Extents(mod, u)
        k = next(i for i, (o, n) in enumerate(ex.pubs) if B.match.demangle(n) == u.name)
        _, got, _, _, _ = ex.result(k)
        a, b = depths(bsearch_try.listing(u.want)), depths(bsearch_try.listing(got))

        def shape(x):
            return re.sub(r'\[esp[^\]]*\]', '[S]', x)
        self.other, votes = 0, {}
        for op, i, j, p, q in difflib.SequenceMatcher(None, [shape(x) for x, _ in a], [shape(x) for x, _ in b], autojunk=False).get_opcodes():
            if op != 'equal':
                self.other += max(j-i, q-p)
                continue
            for (_, s), (_, t) in zip(a[i:j], b[p:q]):
                if s is not None:
                    votes.setdefault(t, {}).setdefault(s, 0)
                    votes[t][s] += 1
        # one home here for two in DOS: variables were merged that the original keeps apart, no order repairs that
        self.clash = sum(sum(m.values())-max(m.values()) for m in votes.values())
        frame = max([int(re.search(r', (\S+)', x)[1], 0) for x, _ in b if x.startswith('sub esp')]+[0])
        placed = {}
        for x in [e for e in events if e['event'] == 'homes_return'][-1]['names']:
            if x['location'] != NONE:
                placed.setdefault(x['id'], (x['location']-2**32 if x['location'] > 2**31 else x['location'], x['size']))
        low = min([v for v, _ in placed.values()]+[-frame])
        want = {}
        for i, (v, s) in placed.items():
            o, m = v-low, {}
            for shift in range(4):                                       # a short may be read as the upper half of a dword
                m = m or {t+shift: c for t, c in votes.get(o-shift, {}).items()}
            if m:
                want[i] = (o, max(m, key=m.get))
        self.homes = want
        rank = np.full(len(index), -1, np.int64)
        places = sorted({t for _, t in want.values()}, reverse=True)
        for x in last['input']:
            if x['id'] in want and not x['flags'] & 2:                       # an alias never gets a home of its own
                rank[index[key(x)]] = places.index(want[x['id']][1])
        return rank, max(len(places), 1)

    def reorder(self, order):
        new = list(self.lines)
        for k, (_, line) in enumerate(self.movable):
            new[self.movable[order[k]][1]] = self.lines[line]
        old = '\n    '.join(self.lines)
        return self.body.replace(old, '\n    '.join(new), 1)


def work(job):
    args, n, seed, seconds = job
    t, best, tried = time.time(), None, 0
    while time.time()-t < seconds:
        b, o, c = climb(seed, 4, n, args)
        tried += c
        seed += 1000
        if best is None or b < best[0]:
            best = b, [int(x) for x in o]
        if not b:
            break
    return best, tried


def solve(m, seconds=10, jobs=8, pool=None):
    """[(pairs left, order)] best first, orders tried."""
    n = len(m.movable)
    if n < 2:
        return [(m.now, list(range(n)))], 0
    todo = [(m.args, n, s+1, seconds) for s in range(jobs)]
    if pool:
        r = list(pool.map(work, todo))
    elif jobs == 1:
        r = [work(todo[0])]
    else:
        with Pool(jobs, background) as p:
            r = list(p.map(work, todo))
    return sorted({(b, tuple(o)) for (b, o), _ in r}), sum(c for _, c in r)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('unit')
    ap.add_argument('function')
    ap.add_argument('copy', nargs='?')
    ap.add_argument('--seconds', type=float, default=10)
    ap.add_argument('--jobs', type=int, default=8)
    ap.add_argument('--write')
    a = ap.parse_args()
    m = Model(a.unit, a.function, a.copy)
    v = B.compile_batch([m.body]).get(0)
    print(f'{a.function}: score {v and v[2]}, {m.other} instructions differ besides slots, {len(m.homes)} homes, {len(m.movable)} movable '
          f'declarations of {len(m.lines)}, {m.now} pairs in the wrong order')
    r, tried = solve(m, a.seconds, a.jobs)
    print(f'{tried} orders, left: {r[0][0]}')
    best = None
    for left, order in r[:20]:
        b = m.reorder(order)
        v = B.compile_batch([b]).get(0)
        print(f'  left {left}: compiled score {v and v[2]}')
        if v and not B.invalid(b, m.u.reference) and (best is None or v[2] < best[0]):
            best = v[2], b
    if a.write and best:
        Path(a.write).write_bytes(m.u.full(best[1]).encode('latin1'))


if __name__ == '__main__':
    background()
    main()
