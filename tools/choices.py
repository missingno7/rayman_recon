"""Climb over combinations of hand-written alternatives for one function: reasoning names the choices, the machine combines them.

  python tools/choices.py UNIT FUNC TEMPLATE [--src COPY.c] [--out BEST.c] [--minutes 3] [--jobs 8] [--seed 1] [--orders 12]

TEMPLATE is one body ({ ... }) of plain C with alternatives:
    {|a ~~ b ~~ c|}            one of the three texts (an empty one is allowed)
    {|w: s16 x; ~~ s32 x;|}    named: all groups called w take the alternative with the same number, so a declaration and its uses go together
    {|w? text|}                text only when w is not at its first alternative
Groups nest. The order of the declarations at the top (lines without initialiser) is a choice too (--orders). Every combination has to be valid C with the
meaning of DOS: write alternatives a programmer could have written, not register tricks. Bodies reading unset locals are refused.
A coordinate climb with crossover keeps one state per distinct object. 2026-12-16: display2 867 -> 108 in a minute, from plain C only.
Give the result to tools/bsearch.py --src (spelling and statement order), or add the alternative that the first difference asks for.
"""
import argparse
import random
import re
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bsearch as B  # noqa: E402
from common import ROOT, background  # noqa: E402

MARK = re.compile(r'\{\|(?:(\w+)([:?])[ ]?)?|\|\}|~~')              # {| .. |} cannot occur in C
DECL = re.compile(r'[ \t]+(?:struct[ \t]+)?[A-Za-z_]\w*[ \t*]+\w+(?:\[[^\]]*\])*;[ \t]*')


class Template:
    def __init__(self, text, orders):
        self.sizes, self.unnamed, self.tests = {}, 0, set()
        self.tree, rest = self.parse(text.strip('\n'), 0, None)
        if rest is not None:
            raise SystemExit('|} without {|')
        if self.tests-set(self.sizes):
            raise SystemExit(f'{{|NAME? ..|}} without a group {", ".join(self.tests-set(self.sizes))}')
        self.sizes['order'] = max(1, orders)
        self.keys = list(self.sizes)

    def parse(self, text, at, kind):
        """[alternatives], each a list of strings and (name, is a test, alternatives)"""
        out, cur = [], []
        while True:
            m = MARK.search(text, at)
            cur.append(text[at:m.start() if m else len(text)])
            if not m:
                if kind is not None:
                    raise SystemExit('{| without |}')
                return [*out, cur], None
            at = m.end()
            if m[0] == '~~' and kind is not None:
                out.append(cur)
                cur = []
            elif m[0] == '|}':
                return [*out, cur], at
            elif m[0] != '~~':
                name, test = m[1], m[2] == '?'
                if not name:
                    self.unnamed += 1
                    name = f'#{self.unnamed}'
                alts, at = self.parse(text, at, name)
                if at is None:
                    raise SystemExit('{| without |}')
                if test:
                    self.tests.add(name)
                elif self.sizes.setdefault(name, len(alts)) != len(alts):
                    raise SystemExit(f'the groups named {name} have different numbers of alternatives')
                cur.append((name, test, alts))

    def body(self, state):
        c = dict(zip(self.keys, state))

        def put(alt):
            s = ''
            for x in alt:
                if isinstance(x, str):
                    s += x
                elif x[1]:
                    s += put(x[2][0]) if c[x[0]] else ''
                else:
                    s += put(x[2][c[x[0]]]).strip(' ')
            return s
        t = re.sub(r'(?m)^[ \t]*\n', '', put(self.tree[0])+'\n')
        if c['order']:
            lines = t.split('\n')
            e = 1
            while e < len(lines) and DECL.fullmatch(lines[e]):
                e += 1
            head = lines[1:e]
            random.Random(c['order']).shuffle(head)
            t = '\n'.join([lines[0], *head, *lines[e:]])
        return t.rstrip('\n')


def climb(u, tpl, minutes, jobs, seed, pop=60, batch=1200, log=print, length=False):
    """[(score, distance, state, body)] best first, one per distinct object."""
    rng, t0 = random.Random(seed), time.time()
    seen, objects, pool, quiet, last, total = set(), {}, {}, 0, None, 1
    for k in tpl.keys:
        total *= tpl.sizes[k]
    log(f'{len(tpl.keys)} choices, {total} combinations')

    def fresh():
        return tuple(rng.randrange(tpl.sizes[k]) for k in tpl.keys)
    gen = [tuple(0 for _ in tpl.keys)]+[fresh() for _ in range(batch)]
    with ProcessPoolExecutor(jobs, initializer=B.start, initargs=(u,)) as ex:
        r = 0
        while time.time()-t0 < minutes*60 and len(seen) < total:
            todo = {}
            for s in gen:
                if s not in seen:
                    seen.add(s)
                    b = tpl.body(s)
                    if not B.invalid(b, u.reference):
                        todo.setdefault(b, s)
            items = list(todo.items())
            parts = [items[i:i+75] for i in range(0, len(items), 75)]
            for part, got in zip(parts, ex.map(B.compile_batch, [[b for b, _ in p] for p in parts])):
                for j, v in got.items():
                    off = 10000 if length and v[1] != u.size else 0    # another length moves the neighbours and shared tails
                    row = v[2]+off, v[4], part[j][1], part[j][0]
                    for d in (objects, pool):
                        if v[0] not in d or row[:2] < d[v[0]][:2]:
                            d[v[0]] = row
            if not objects:
                raise SystemExit('no combination compiles')
            if not pool:
                gen = [fresh() for _ in range(batch)]
                continue
            top = sorted(pool.values(), key=lambda x: x[:2])[:pop]
            r += 1
            log(f'  round {r} {time.time()-t0:4.0f}s {len(seen)} tried, {len(objects)} objects, best {[x[0] for x in top[:5]]}')
            if top[0][0] == 0:
                break
            quiet = quiet+1 if top[0][:2] == last else 0
            last = top[0][:2]
            if quiet == 3:                                               # stuck: a new population, the best object stays recorded
                pool, quiet, last, gen = {}, 0, None, [fresh() for _ in range(batch)]
                continue
            gen = []
            for rank, (_, _, s, _) in enumerate(top):
                near = [s[:i]+(v,)+s[i+1:] for i, k in enumerate(tpl.keys) for v in range(tpl.sizes[k]) if v != s[i]]
                gen += near if rank < 8 else rng.sample(near, min(len(near), 15))
            for _ in range(batch//3):                                    # two parents, and sometimes a stranger
                a, b = rng.choice(top)[2], rng.choice(top)[2] if rng.random() < .8 else fresh()
                gen.append(tuple(x if rng.random() < .5 else y for x, y in zip(a, b)))
            for _ in range(batch//3):                                    # two changes at once
                s = list(rng.choice(top[:20])[2])
                for i in rng.sample(range(len(s)), min(2, len(s))):
                    s[i] = rng.randrange(tpl.sizes[tpl.keys[i]])
                gen.append(tuple(s))
    return sorted(objects.values(), key=lambda x: x[:2])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('unit')
    ap.add_argument('function')
    ap.add_argument('template', type=Path)
    ap.add_argument('--src', type=Path, help='unit copy whose declarations are used (default: src)')
    ap.add_argument('--out', type=Path, help='unit copy with the best body')
    ap.add_argument('--minutes', type=float, default=3)
    ap.add_argument('--jobs', type=int, default=8)
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--orders', type=int, default=12)
    ap.add_argument('--length', action='store_true', help='prefer bodies with exactly the length of DOS (neighbours, shared tails and constants keep their place)')
    ap.add_argument('--shape', action='store_true', help='structure first: score = 10000 * (differences besides stack slots) + score')
    ap.add_argument('--lines', type=int, default=40, help='instruction differences to print')
    a = ap.parse_args()
    u = (B.Shape if a.shape else B.Unit)(a.unit, a.src or ROOT/B.unit_entry(a.unit)['source'], a.function)
    tpl = Template(a.template.read_text('latin1').replace('\r\n', '\n'), a.orders)
    top = climb(u, tpl, a.minutes, a.jobs, a.seed, length=a.length)
    score, dist, state, body = top[0]
    print(f'{a.unit}.{a.function} best {score} distance {dist}')
    print(body)
    free = {k for i, k in enumerate(tpl.keys) if len({t[2][i] for t in top if t[:2] == top[0][:2]}) > 1}
    print('choices:', ' '.join(f'{k}={v}'+('*' if k in free else '') for k, v in zip(tpl.keys, state)), '(* = another value scores the same)')
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_bytes(u.full(body).encode('latin1'))
    if score and a.lines:
        from bsearch_try import differences
        B.start(u)
        print('\n'.join(differences(u, body).splitlines()[:a.lines]))


if __name__ == '__main__':
    background()
    main()
