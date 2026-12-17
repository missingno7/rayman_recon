"""Search source forms of a function whose instructions are right and whose stack homes are not.

  python tools/slotsearch.py UNIT FUNC [COPY.c] [--minutes 10] [--jobs 8] [--levers] [--out DIR]

The usual score compares homes as they came out, which mostly measures the luck of the declaration order. Here a form is judged by the
best homes that ANY order of its declarations can reach (tools/slotorder.py): the number of pairs of homes still in the wrong order.
Each round takes the code-neutral edits of the best forms (tools/bsearch.py, plus locals moved into the only block that uses them),
traces each once, computes its best order and keeps the best. An exact body is written to DIR/UNIT.FUNC.c.

  python tools/slotsearch.py UNIT FUNC [COPY.c] --template T
takes the forms from a template of hand-written alternatives instead (tools/choices.py): first its combinations with the right
instructions, then changes of one to three choices. Start here for an open function: an old draft is often one invented local away
from any order that works, and a plain rewrite is not (docs/CAUSES.md H17).
  python tools/slotsearch.py UNIT FUNC [COPY.c] --auto
the same with the template that tools/autotpl.py makes from the body.
"""
import argparse
import os
import random
import re
import sys
import time
from concurrent.futures import as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bsearch as B  # noqa: E402
import bsearch_ops  # noqa: E402
import choices  # noqa: E402
import slotorder as S  # noqa: E402
from common import BUILD, ROOT, background  # noqa: E402
from pipepool import Pool  # noqa: E402


def begin(unit, levers):
    background()
    if levers:
        os.environ['BSEARCH_LEVERS'] = '1'
    B.start(unit)


def scopes(body):
    """Function-scope locals without initialiser moved into an inner block that has all their uses, and inner ones moved out."""
    try:
        tree = bsearch_ops.Parser(body).block()
    except (ValueError, IndexError):
        return
    lead = next((i for i, s in enumerate(tree.c) if s.k != 'decl'), len(tree.c))
    blocks = [n for n in tree.walk() if n.k == 'block' and n is not tree]
    for d in tree.c[:lead]:
        for it in d.c:
            text = body[it.a:it.b]
            m = re.fullmatch(r'[\s*]*(\w+)', text)
            if not m:
                continue
            uses = [x.start() for x in re.finditer(rf'(?<![\w.])(?<!->){m[1]}\b', body) if x.start() > tree.c[lead-1].b]
            rest = [body[o.a:o.b] for o in d.c if o is not it]
            gone = body[:d.a]+(f'{d.op} {", ".join(rest)};' if rest else '')+body[d.b:]
            shift = len(gone)-len(body)
            for n in blocks:
                if uses and all(n.a < x < n.b for x in uses):
                    at = n.a+1+shift
                    yield f'scope in {m[1]}', f'{gone[:at]}\n{d.op} {text};{gone[at:]}'
    for n in blocks:
        for d in (s for s in n.c if s.k == 'decl'):
            if all(not it.c for it in d.c) and '=' not in body[d.a:d.b]:
                names = re.findall(r'(\w+)\s*(?:,|;|\[)', body[d.a:d.b])
                if all(len(re.findall(rf'(?:,|\s|\*){x}\s*[,;=\[]', body[:n.a])) == 0 for x in names):
                    text = body[d.a:d.b]
                    yield 'scope out', body[:tree.a+1]+'\n    '+text+body[tree.a+1:d.a]+body[d.b:]


def neutral(body):
    """[(body, label, object key, score)] of the edits that keep every instruction, apart from stack slots."""
    u = B.UNIT
    kids = dict(B.children(body))
    for label, b in scopes(body):
        kids.setdefault(b, label)
    kids = list(kids.items())
    kids = [k for k in kids if not k[1].startswith('declaration ')]       # the order is computed
    out, seen = [], {}
    for i in range(0, len(kids), B.BATCH):
        part = kids[i:i+B.BATCH]
        for j, v in B.compile_batch([b for b, _ in part]).items():
            if v[2] < 10000 and not B.invalid(part[j][0], u.reference):
                out.append((*part[j], v[0], v[2]))
    res = []
    for r in out:                                                        # two forms of one object: the list of names may still differ
        seen[r[2], r[1]] = seen.get((r[2], r[1]), 0)+1
        if seen[r[2], r[1]] <= 3:
            res.append(r)
    return res


def judge(job):
    body, label, seconds = job
    u = B.UNIT
    try:
        m = S.Model(u.unit, u.name, u.path, body)
        B.start(u)                                                       # Model sets a plain unit
        (left, order), *_ = S.solve(m, seconds, 1)[0]
        left += m.clash
    except Exception as e:
        B.start(u)
        return body, label, None, repr(e)[:120], []
    best = []
    if left <= 1:
        new = m.reorder(order)
        v = B.compile_batch([new]).get(0)
        if v:
            best = [(v[2], new)]
    return body, label, left, m.now+m.clash, best


def alternatives(job):
    """[(body, label, object key, score, state)] of near combinations of one state that have the instructions of DOS"""
    tpl, state, seed, count, auto = job
    u, rng = B.UNIT, random.Random(seed)
    near = [(k, v) for k in tpl.keys for v in range(tpl.sizes[k]) if v != state[k]]
    todo = [[x] for x in near]
    todo += [rng.sample(near, min(len(near), rng.choice((2, 2, 3)))) for _ in range(count)]
    kids = {}
    versions = []
    for change in todo:
        versions.append((change, {**state, **dict(change)}))
    if auto:                                                             # statement orders too
        mix = choices.Search(tpl, seed)
        for _ in range(count):
            g = dict(state)
            _, used, blocks = tpl.express(g, rng)
            mix.mutate(g, used, [b for b in blocks if b and b[0][0].startswith('s')], 1)
            versions.append(([(k, v) for k, v in g.items() if not isinstance(k, tuple) and v != state.get(k)], g))
    for change, s in versions:
        b = tpl.express(dict(s))[0] if auto else tpl.body(s)
        if b not in kids and not B.invalid(b, u.reference):
            kids[b] = ' + '.join(f'{k}={v}' for k, v in change), s
    kids, out = list(kids.items()), []
    for i in range(0, len(kids), B.BATCH):
        part = kids[i:i+B.BATCH]
        out += [(part[j][0], part[j][1][0], v[0], v[2], part[j][1][1]) for j, v in B.compile_batch([b for b, _ in part]).items() if v[2] < 10000]
    return out


def template(a, u):
    if a.auto:
        from autotpl import Auto
        tpl = choices.Template(Auto(u.src[u.h+len(u.head):u.b]).template())
    else:
        tpl = choices.Template(a.template.read_text('latin1').replace('\r\n', '\n'))
    plain = {k: 0 for k in tpl.keys}
    first = (plain, tpl.express(plain)[0]) if a.auto else None
    rng, t0, traced = random.Random(a.seed), time.time(), 0
    rows = [r for r in choices.search(u, tpl, a.minutes/5, a.jobs, a.seed, log=lambda s: None, first=first, near=a.auto) if r[0] < 10000]
    print(f'{a.function}: {len(rows)} objects with the instructions of DOS, best score {rows[0][0] if rows else None}', flush=True)
    if not rows:
        raise SystemExit('no combination has the instructions of DOS: choices.py --shape shows what is missing')
    found, state, grown, hit, top = {}, {}, set(), [], 1 << 30
    with Pool(a.jobs, begin, (u, a.levers)) as pool:
        pick = [(r[3], 'start', None, r[0], r[2]) for r in rows[:a.traces]]
        while pick and time.time()-t0 < a.minutes*60 and not hit:
            state.update({k[0]: k[4] for k in pick})
            for f in as_completed([pool.submit(judge, (k[0], k[1], a.seconds)) for k in pick]):
                b, label, left, now, best = f.result()
                traced += 1
                found[b] = 1 << 20 if left is None else left
                if found[b] < top:
                    top = left
                    print(f'  {time.time()-t0:4.0f}s {traced} traced: {left} pairs left <- {label}', flush=True)
                    (a.out/f'{a.unit}.{a.function}.best.c').write_bytes(u.full(b).encode('latin1'))
                hit += [x for s, x in best if s == 0]
            todo = sorted((b for b in found if b not in grown), key=lambda b: (found[b], rng.random()))[:a.beam]
            grown.update(todo)
            pick, seen = [], set(found)
            for f in [pool.submit(alternatives, (tpl, state[b], rng.random(), 300, a.auto)) for b in todo]:
                new = [k for k in f.result() if k[0] not in seen]
                rng.shuffle(new)
                pick += new[:max(1, a.traces//max(1, len(todo)))]
                seen.update(k[0] for k in pick)
    return hit, traced, time.time()-t0, top


def finish(a, u, hit, traced, seconds, left):
    for x in hit[:1]:
        p = a.out/f'{a.unit}.{a.function}.c'
        p.write_bytes(u.full(x).encode('latin1'))
        print(f'EXACT {p} ({traced} traced, {seconds:.0f}s)')
    if not hit:
        print(f'{a.function}: not closed, {traced} traced, {left} pairs left')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('unit')
    ap.add_argument('function')
    ap.add_argument('copy', nargs='?')
    ap.add_argument('--minutes', type=float, default=10)
    ap.add_argument('--jobs', type=int, default=8)
    ap.add_argument('--beam', type=int, default=4)
    ap.add_argument('--traces', type=int, default=80, help='traces per round')
    ap.add_argument('--seconds', type=float, default=2)
    ap.add_argument('--levers', action='store_true')
    ap.add_argument('--template', type=Path)
    ap.add_argument('--auto', action='store_true')
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--out', type=Path, default=BUILD/'slotsearch')
    a = ap.parse_args()
    u = B.Shape(a.unit, a.copy or ROOT/B.unit_entry(a.unit)['source'], a.function)
    B.start(u)
    if a.template or a.auto:
        a.out.mkdir(parents=True, exist_ok=True)
        hit, traced, seconds, top = template(a, u)
        return finish(a, u, hit, traced, seconds, top)
    body = u.src[u.h+len(u.head):u.b]
    v = B.compile_batch([body]).get(0)
    if not v or v[2] >= 10000:
        raise SystemExit(f'{a.function}: {v and v[2]//10000} differences besides slots, not a case for this tool')
    a.out.mkdir(parents=True, exist_ok=True)
    rng, t0, traced, failed = random.Random(1), time.time(), 0, 0
    with Pool(a.jobs, begin, (u, a.levers)) as pool:
        _, _, left, now, best = pool.submit(judge, (body, 'start', 4*a.seconds)).result()
        print(f'{a.function}: score {v[2]}, {now} pairs wrong, best order leaves {left}', flush=True)
        if left is None:
            raise SystemExit('the start cannot be modelled')
        found = {body: (left, '')}
        grown, hit = set(), [x for s, x in best if s == 0]
        while time.time()-t0 < a.minutes*60 and not hit:
            todo = sorted((b for b in found if b not in grown), key=lambda b: (found[b][0], rng.random()))[:a.beam]
            if not todo:
                break
            grown.update(todo)
            kids = []
            for f in [pool.submit(neutral, b) for b in todo]:
                kids.append([k for k in f.result() if k[0] not in found])
            pick = []
            for k in kids:
                fam = {}
                for x in k:
                    fam.setdefault(x[1].split()[0], []).append(x)
                for x in fam.values():
                    rng.shuffle(x)
                while fam and len(pick) < a.traces*(kids.index(k)+1)//len(kids):
                    for n in list(fam):
                        pick.append((fam[n].pop(), todo[kids.index(k)]))
                        if not fam[n]:
                            del fam[n]
            parent = {k[0]: p for k, p in pick}
            top = min(x[0] for x in found.values())
            for f in as_completed([pool.submit(judge, (k[0], k[1], a.seconds)) for k, _ in pick]):
                b, label, left, now, best = f.result()
                traced += 1
                if left is None:
                    failed += 1
                    continue
                found[b] = left, found[parent[b]][1]+' | '+label
                if left < top:
                    top = left
                    print(f'  {time.time()-t0:4.0f}s {traced} traced: {left} pairs left <-{found[b][1]}', flush=True)
                    (a.out/f'{a.unit}.{a.function}.best.c').write_bytes(u.full(b).encode('latin1'))
                hit += [x for s, x in best if s == 0]
            counts = sorted({x[0] for x in found.values()})
            print(f'  {time.time()-t0:4.0f}s {traced} traced, {failed} not modelled, left {counts[:6]}', flush=True)
    finish(a, u, hit, traced, time.time()-t0, min(x[0] for x in found.values()))


if __name__ == '__main__':
    main()
