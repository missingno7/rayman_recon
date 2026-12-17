"""Search the combinations of hand-written alternatives for one function: reasoning names the choices, the machine combines them.

  python tools/choices.py UNIT FUNC TEMPLATE [--src COPY.c] [--out BEST.c] [--minutes 3] [--jobs 8] [--seed 1]

TEMPLATE is one body ({ ... }) of plain C with alternatives:
    {|a ~~ b ~~ c|}            one of the three texts (an empty one is allowed)
    {|w: s16 x; ~~ s32 x;|}    named: all groups called w take the alternative with the same number, so a declaration and its uses go together
    {|w? text|}                text only when w is not at its first alternative
    <<                         on lines of their own around declarations: their order is free. The declarations at the top without
    >>                         initialiser are such a block without being marked
    << NAME                    (or <<; NAME) a block whose order is kept when other blocks come and go
    <<;                        the same around assignments, one per line (deeper lines belong to it). One that sets or uses what an earlier one
    >>                         sets stays behind it. Only names are seen: keep calls and stores that may overlap out
Groups nest. Every combination has to be valid C with the meaning of DOS: write alternatives a programmer could have written, not register tricks.
Bodies reading unset locals are refused. Without a hit the instructions of DOS that no version produced are listed: there an alternative is missing.
Give the result to tools/bsearch.py --src (spelling and statement order), or add the alternative that the first difference asks for.

The population is a 4x4 torus, and every declared name has a sort key of its own, so a choice that adds a name does not scramble the order of the
others. From mdk_recon tools/forms.py through ai_decomp matchkit; it replaced a climber with whole shuffled orders (docs/BSEARCH.md "Named choices").
"""
import argparse
import random
import re
import sys
import time
from concurrent.futures import FIRST_COMPLETED, wait
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bsearch as B  # noqa: E402
from common import ROOT, background  # noqa: E402
from pipepool import Pool  # noqa: E402

MARK = re.compile(r'\{\|(?!\})(?:(\w+)([:?])[ ]?)?|\|\}|~~')       # {| .. |} cannot occur in C; in `else {|}` the brace is C
DECL = re.compile(r'((?:(?:const|unsigned|signed|struct)[ \t]+)*(?!(?:return|goto|else|case|break|continue|const|unsigned|signed|struct)\b)[A-Za-z_]\w*)'
                  r'((?:[ \t]|\*).+)', re.S)
STEP, QUIET = 60, 25000                                              # versions in one compile; versions without gain before a new population
LACKS, KEEP = 10**6, 6000                                            # penalty without the instruction a population must keep; its versions without gain


def declarations(text, init):
    """[(declaration, name)] of one line of declarations, or None. init: initialisers are allowed."""
    if not text.rstrip().endswith(';'):
        return None
    out = []
    for part in text.strip()[:-1].split(';'):
        m = DECL.fullmatch(part.strip())
        if not m:
            return None
        depth, at = 0, 0
        pieces = []
        for i, c in enumerate(m[2]+','):
            depth += (c in '([{')-(c in ')]}')
            if c == ',' and not depth:
                pieces.append(m[2][at:i].strip())
                at = i+1
        for d in pieces:
            n = re.fullmatch(r'[\s*]*([A-Za-z_]\w*)(?:\[[^\]]*\])*\s*(=.+)?', d, re.S)
            if not n or n[2] and not init:
                return None
            out.append((f'{m[1]} {d};', n[1]))
    return out


def statements(lines):
    """[(text, key, numbers of the earlier statements it has to follow)] of a block of assignments."""
    texts, margin = [], None
    for line in lines:
        depth = len(line)-len(line.lstrip())
        if margin is None or depth <= margin:
            margin = depth
            texts.append(line)
        else:
            texts[-1] += '\n'+line
    out, sets, words = [], [], []
    for t in texts:
        m = re.match(r'\s*([^=;]+?)\s*(?:[-+*/%&|^]|<<|>>)?=(?!=)', t)
        if not m:
            raise SystemExit(f'not an assignment: {t.strip()}')
        left, use = m[1], re.sub(r'\s+', '', t)
        plain = re.fullmatch(r'\w+', left) is not None
        used = lambda name, is_plain, text: bool(re.search(rf'\b{name}\b', text)) if is_plain else re.sub(r'\s+', '', name) in text
        after = {i for i in range(len(out)) if used(*sets[i], use) or used(left, plain, words[i])}
        out.append((t, f'{left}#{sum(s[0] == left for s in sets)}', after))
        sets.append((left, plain))
        words.append(use)
    return out


class Template:
    """A version is a genome: {choice: number, (block, name): sort key}."""
    def __init__(self, text):
        self.sizes, self.unnamed, self.tests, self.texts = {}, 0, set(), {}
        self.tree, rest = self.parse(text.strip('\n'), 0, None)
        if rest is not None:
            raise SystemExit('|} without {|')
        if self.tests-set(self.sizes):
            raise SystemExit(f'{{|NAME? ..|}} without a group {", ".join(self.tests-set(self.sizes))}')
        self.keys, self.pins = list(self.sizes), {}

    def pin(self, text):
        """'Y=2, w=1' as printed by lacking(): these choices stay, the others are searched."""
        for k, v in (x.strip().rsplit('=', 1) for x in text.split(',') if x.strip()):
            if k not in self.sizes or not int(v) < len(self.texts[k]):
                raise SystemExit(f'--pin: no choice {k}={v}')
            self.pins[k], self.sizes[k], self.texts[k] = int(v), 1, [self.texts[k][int(v)]]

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
                else:
                    self.texts.setdefault(name, [''.join(x if isinstance(x, str) else '..' for x in a).strip() for a in alts])
                cur.append((name, test, alts))

    def render(self, g):
        """(text with its << blocks, choices in use)"""
        used, g = set(), {**g, **self.pins}

        def put(alt):
            s = ''
            for x in alt:
                if isinstance(x, str):
                    s += x
                    continue
                used.add(x[0])
                if x[1]:
                    s += put(x[2][0]) if g[x[0]] else ''
                else:
                    s += put(x[2][g[x[0]]]).strip(' ')
            return s
        return re.sub(r'(?m)^[ \t]*\n', '', put(self.tree[0])+'\n').rstrip('\n'), used

    def express(self, g, rng=None):
        """(body, choices in use, [names per block]). Names without a sort key get one in g: without rng in the order of the text, else often near the
        names of the same type."""
        text, used = self.render(g)
        lines, out, blocks, i = text.split('\n'), [], [], 0

        def key(block, name, kind, near, n):
            if (block, name) not in g:
                other = [v for k, v in g.items() if isinstance(k, tuple) and k[1] == name]
                if rng is None:
                    g[block, name] = n/64
                else:
                    near.setdefault(kind, rng.random())
                    g[block, name] = other[0] if other else near[kind]+rng.random()/50 if rng.random() < .6 else rng.random()
            return g[block, name]

        def order(block, rows, indent):
            near = {}
            keyed = [(key(block, name, d.split(' ')[0], near, n), n, d) for n, (d, name) in enumerate(rows)]
            blocks.append([(block, name) for _, name in rows])
            out.extend(indent+d for _, _, d in sorted(keyed))
        out.append(lines[0])
        i, rows = 1, []
        while i < len(lines) and (d := declarations(lines[i], False)):
            rows += d
            i += 1
        if rows:
            order('top', rows, '    ')
        while i < len(lines):
            mark = lines[i].strip()
            m = re.fullmatch(r'(<<;?)(?: (\w+))?', mark)
            if not m:
                out.append(lines[i])
                i += 1
                continue
            e = next((k for k in range(i, len(lines)) if lines[k].strip() == '>>'), None)
            if e is None:
                raise SystemExit('<< without >>')
            part, block = lines[i+1:e], m[2] or f'block{len(blocks)}'
            i = e+1
            if m[1] == '<<':
                rows = []
                for line in part:
                    d = declarations(line, True)
                    if d is None:
                        raise SystemExit(f'not a declaration: {line.strip()}')
                    rows += d
                if rows:
                    order(block, rows, re.match(r'\s*', part[0])[0])
                continue
            rows, near = statements(part), {}
            place = {n: (key(block, name, '', near, n), n) for n, (_, name, _) in enumerate(rows)}
            blocks.append([(block, name) for _, name, _ in rows])
            left = dict(enumerate(rows))
            while left:                                                  # the lowest key among those that may come now
                n = min((n for n, r in left.items() if not r[2] & left.keys()), key=place.get)
                out.append(left.pop(n)[0])
        return '\n'.join(out), used, blocks

    def body(self, g):
        """The version of these choices with the declarations in the order of the text."""
        return self.express({k: v for k, v in g.items() if not isinstance(k, tuple)})[0]


class Search:
    """ask() for versions, tell() their scores. Cells compete and mate with their four neighbours only. Lower is better."""
    def __init__(self, template, seed=1, side=4, cross=.6, moves=1.5, near=False):
        self.T, self.rng, self.side, self.p, self.moves, self.near = template, random.Random(seed), side, cross, moves, near
        self.seen, self.queue = set(), []
        self.restart()

    def restart(self):
        self.cells = [None]*self.side**2

    def parent(self, i):
        n = self.side
        x, y = i % n, i//n
        near = [c for a, b in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)) if (c := self.cells[(y+b) % n*n+(x+a) % n])]
        return min(self.rng.choices(near, k=2), key=lambda c: c[0])[1] if near else None

    def cross(self, a, b):
        """Every choice from one of the parents, the order of each block from one of them."""
        side, g = {}, {}
        for k in {**a, **b}:
            s = side.setdefault(k[0], self.rng.random() < .5) if isinstance(k, tuple) else self.rng.random() < .5
            g[k] = (a if k in a and (s or k not in b) else b)[k]
        return g

    def count(self, mean):
        n = 0
        while self.rng.random() < mean/(1+mean):
            n += 1
        return n

    def mutate(self, g, used, blocks, least):
        rng, live, many = self.rng, sorted(k for k in used if self.T.sizes[k] > 1), [b for b in blocks if len(b) > 1]
        c, m = self.count(1.) if live else 0, self.count(self.moves) if many else 0
        if c+m < least:
            c, m = (least, 0) if live and (not many or rng.random() < 1/(1+self.moves)) else (0, least if many else 0)
        for k in rng.sample(live, min(c, len(live))):
            g[k] = (g[k]+rng.randrange(1, self.T.sizes[k])) % self.T.sizes[k]
        for _ in range(m):
            b = rng.choices(many, weights=[len(b) for b in many])[0]
            o = sorted(b, key=g.get)
            keys, n, r = [g[k] for k in o], len(o), rng.random()
            i = rng.randrange(n)
            if r < .55:                                                  # one name elsewhere
                x = o.pop(i)
                o.insert((i+rng.randrange(1, n)) % n, x)
            elif r < .8:                                                 # two names exchanged
                j = (i+rng.randrange(1, n)) % n
                o[i], o[j] = o[j], o[i]
            else:                                                        # a run elsewhere
                w = rng.randint(1, max(1, n//2))
                run = o[i:i+w]
                del o[i:i+w]
                j = rng.randint(0, len(o))
                o[j:j] = run
            if len(set(keys)) < n:
                keys = sorted(rng.random() for _ in o)
            g.update(zip(o, keys))

    def child(self, i):
        a = self.parent(i)
        if a is None and self.near:                                      # the first version and a few changes, or with near < 1 that share of it
            g = {k: self.rng.randrange(n) if self.near < 1 and self.rng.random() > self.near else 0 for k, n in self.T.sizes.items()}
            self.T.express(g)
            for _ in range(self.rng.randint(1, 8) if self.near >= 1 else 2*len(g)//3):
                _, used, blocks = self.T.express(g, self.rng)
                self.mutate(g, used, blocks, 1)
            return g, self.T.express(g, self.rng)[0]
        if a is None:
            g = {k: self.rng.randrange(n) for k, n in self.T.sizes.items()}
            return g, self.T.express(g, self.rng)[0]
        b = self.parent(i) if self.rng.random() < self.p else None
        mixed = b is not None and b is not a
        g = self.cross(a, b) if mixed else dict(a)
        _, used, blocks = self.T.express(g, self.rng)
        self.mutate(g, used, blocks, 0 if mixed else 1)
        return g, self.T.express(g, self.rng)[0]

    def ask(self, n):
        """[(cell, genome, body)] that were never asked before; empty when everything in reach has been tried."""
        out, dull = [], 0
        while len(out) < n and dull < 40*n:
            if not self.queue:
                self.queue = self.rng.sample(range(len(self.cells)), len(self.cells))
            i = self.queue.pop()
            for _ in range(6):
                g, t = self.child(i)
                if hash(t) not in self.seen:
                    self.seen.add(hash(t))
                    out.append((i, g, t))
                    break
                dull += 1
        return out

    def tell(self, rows):
        """(cell, genome, score). An equal score replaces too: drifting over equal versions is how a plateau is crossed."""
        for i, g, s in rows:
            if not self.cells[i] or s <= self.cells[i][0]:
                self.cells[i] = s, g


class Result(list):
    """[(score, distance, genome, body, mask of reproduced instructions)], best first, one per distinct object"""
    versions, masks, lowest = 0, 0, None


def missing(objects, rng):
    """(one instruction the best object lacks, the objects that have it, best first): the goal of the next population. (0, []) if there is none.

    The choice that gives a missing instruction often costs more elsewhere than it gains, so no population that looks at the score alone
    keeps it; the rest has to be searched again around it (moskito.prepareNewMoskitoAttack: 30 -> 147 with the right condition -> 0)."""
    rows = sorted(objects.values(), key=lambda x: x[:2])
    lacks, have = ~rows[0][4], 0
    for r in rows:
        have |= r[4]
    bits = [k for k in range(have.bit_length()) if (have & lacks) >> k & 1]
    if not bits:
        return 0, []
    need = 1 << rng.choice(bits)
    return need, [r for r in rows if r[4] & need]


def search(u, tpl, minutes, jobs, seed=1, log=print, length=False, versions=None, first=None, near=False):
    S, t0, out, objects, flight = Search(tpl, seed, near=near), time.time(), Result(), {}, {}
    low, since, shown, dry = None, 0, 0., False                          # low: best of this population
    need, starts = 0, 0                                                  # need: instruction this population must keep
    out.lowest = {k: [None]*n for k, n in tpl.sizes.items()}
    done = False
    with Pool(jobs, B.start, (u,)) as ex:
        if first:
            flight[ex.submit(B.compile_batch, [first[1]])] = [(0, *first)]
        while not done:
            while len(flight) < jobs+2 and not dry:
                batch = S.ask(STEP)
                dry = not batch
                out.versions += len(batch)
                batch = [x for x in batch if not B.invalid(x[2], u.reference)]
                if batch:
                    flight[ex.submit(B.compile_batch, [t for *_, t in batch])] = batch
            if not flight:
                break
            for f in wait(flight, return_when=FIRST_COMPLETED).done:
                batch, rows = flight.pop(f), []
                for j, v in f.result().items():
                    i, g, t = batch[j]
                    s = v[2]+(10000 if length and v[1] != u.size else 0)  # another length moves the neighbours and shared tails
                    rows.append((i, g, s if v[5] & need == need else s+LACKS))
                    out.masks |= v[5]
                    if v[0] not in objects or (s, v[4], len(t)) < (*objects[v[0]][:2], len(objects[v[0]][3])):
                        objects[v[0]] = s, v[4], g, t, v[5]
                    for k in tpl.render(g)[1]:
                        old = out.lowest[k][g[k]]
                        out.lowest[k][g[k]] = s if old is None else min(s, old)
                    if low is None or rows[-1][2] < low:
                        low, since = rows[-1][2], out.versions
                S.tell(rows)
            best = min((o[0] for o in objects.values()), default=None)
            if time.time()-shown > 10 or best == 0:
                shown = time.time()
                log(f'  {time.time()-t0:4.0f}s {out.versions} versions, {len(objects)} objects, best {best}, this population {low}')
            if out.versions-since > (KEEP if need else QUIET//2 if near else QUIET):
                S.restart()
                low, since, need, starts = None, out.versions, 0, starts+1
                if starts % 2 and objects:                               # every second one keeps an instruction the best lacks
                    need, rows = missing(objects, S.rng)
                    S.cells[:len(rows)] = [(r[0], r[2]) for r in rows[:len(S.cells)]]
                    low = rows[0][0] if rows else None
            done = best == 0 or time.time()-t0 > minutes*60 or bool(versions) and out.versions >= versions
        for f in flight:
            f.cancel()
    if not objects:
        raise SystemExit('no combination compiles')
    out.extend(sorted(objects.values(), key=lambda x: x[:2]))
    return out


def lacking(u, tpl, top):
    """Lines about the instructions of DOS that the best version lacks: never seen, or in which closest version and by which choices."""
    (_, _, g, _, mask), never, seen = top[0], [], {}
    for k, (a, n, m, op) in enumerate(B.MD.disasm_lite(u.want, 0)):
        if mask >> k & 1:
            continue
        if not top.masks >> k & 1:
            never.append(f'{a:x} {m} {op}')
            continue
        other = next((r for r in top if r[4] >> k & 1), None)
        if other:
            seen.setdefault(other[3], (other, []))[1].append(f'{a:x} {m} {op}')
    out = [f'{len(never)} instructions that no version had: '+'; '.join(never)] if never else []
    for (s, _, o, _, _), had in seen.values():
        used = tpl.render(o)[1]
        out.append(f'score {s:g} had '+'; '.join(had)+'  WITH '+', '.join(f'{k}={o[k]}' for k in tpl.keys if k in used and o[k] != g[k]))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('unit')
    ap.add_argument('function')
    ap.add_argument('template', type=Path)
    ap.add_argument('--src', type=Path, help='unit copy whose declarations are used (default: src)')
    ap.add_argument('--out', type=Path, help='unit copy with the best body')
    ap.add_argument('--minutes', type=float, default=3)
    ap.add_argument('--versions', type=int, help='stop after this many')
    ap.add_argument('--jobs', type=int, default=8)
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--near', type=float, nargs='?', const=1, default=0,
                    help='start from the first alternatives (tools/autotpl.py), not from random versions; below 1: keep that share of them')
    ap.add_argument('--length', action='store_true', help='prefer bodies with exactly the length of DOS (neighbours, shared tails and constants keep their place)')
    ap.add_argument('--pin', default='', help="keep choices while the rest is searched: 'Y=2, w=1', as in the lines \"score .. had .. WITH ..\" of an earlier run")
    ap.add_argument('--shape', action='store_true', help='structure first: score = 10000 * (differences besides stack slots) + score')
    ap.add_argument('--lines', type=int, default=40, help='instruction differences to print')
    a = ap.parse_args()
    u = (B.Shape if a.shape else B.Unit)(a.unit, a.src or ROOT/B.unit_entry(a.unit)['source'], a.function)
    tpl = Template(a.template.read_text('latin1').replace('\r\n', '\n'))
    tpl.pin(a.pin)
    plain = {k: 0 for k in tpl.keys}
    top = search(u, tpl, a.minutes, a.jobs, a.seed, length=a.length, versions=a.versions, first=(plain, tpl.express(plain)[0]), near=a.near)
    score, dist, g, body, _ = top[0]
    print(f'{a.unit}.{a.function} best {score} distance {dist}, {top.versions} versions, {len(top)} objects')
    print(body)
    for k in tpl.keys:
        rows = sorted((s, i) for i, s in enumerate(top.lowest[k]) if s is not None)
        print(f'  {k}: '+' | '.join(f'{s:g} {"*" if i == g[k] else ""}{(tpl.texts[k][i] or "(empty)")[:60]!r}' for s, i in rows))
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_bytes(u.full(body).encode('latin1'))
    if score and a.lines:
        from bsearch_try import differences
        B.start(u)
        print('\n'.join(differences(u, body).splitlines()[:a.lines]))
        print('\n'.join(x[:600] for x in lacking(u, tpl, top)[:a.lines]))


if __name__ == '__main__':
    background()
    main()
