"""Known-answer audit of the search: can it undo its own steps, and does merging put two good halves together?

  python tools/bsearch_audit.py OUT.json [--jobs N] [--functions N]

A search that has a defect still finds things, so finding things proves little. Here the answer is known: STRICT functions, broken by one edit of
the search itself. 'back' asks whether one more edit can give the exact object again; 'merge' breaks the function twice, gives each parent one of
the two repairs and asks whether merge() returns the original text. Run it after every change of the edit set or of merge().
"""
import argparse
import collections
import json
import random

import bsearch as B
from common import ROOT, background
from pipepool import Pool


def one(job):
    unit, f, seed = job
    rng = random.Random(seed)
    u = B.Unit(unit, ROOT/B.unit_entry(unit)['source'], f)
    B.start(u)
    S = u.src[u.h+len(u.head):u.b]
    base = B.compile_batch([S]).get(0)
    r = dict(unit=unit, f=f, size=u.size, base=base and base[2], back=[], merge=[])
    if not base or base[2]:
        return r
    kids = list(B.children(S).items())
    r['children'] = len(kids)
    res = {}
    for i in range(0, len(kids), B.BATCH):
        for j, v in B.compile_batch([k[0] for k in kids[i:i+B.BATCH]]).items():
            res[i+j] = v
    r['compiled'] = len(res)
    r['neutral'] = sum(v[2] == 0 for v in res.values())
    r['objects'] = len({v[0] for v in res.values()})
    fam = collections.defaultdict(list)
    for i, v in res.items():
        if v[2]:
            fam[B.FAMILY.sub('', kids[i][1])].append(i)
    r['families'] = {k: len(v) for k, v in fam.items()}
    pick = [(k, i) for k, v in fam.items() for i in rng.sample(v, min(2, len(v)))]
    for k, i in pick:                                   # one wrong step: is one step enough to come back?
        body = kids[i][0]
        c = list(B.children(body).items())
        hit, how = False, None
        for a in range(0, len(c), B.BATCH):
            for j, v in B.compile_batch([x[0] for x in c[a:a+B.BATCH]]).items():
                if v[2] == 0:
                    hit, how = True, c[a+j][1]
            if hit:
                break
        r['back'].append((k, res[i][2], hit, how, len(c), kids[i][1]))
    bad = [i for v in fam.values() for i in v]
    for _ in range(60):                                 # two wrong steps, each parent lacks one: does merging give the answer?
        if len(bad) < 2:
            break
        i, j = rng.sample(bad, 2)
        both = B.merge(S, kids[i][0], kids[j][0])
        a, b = kids[i][0], kids[j][0]
        if both in (a, b, S):
            r['merge'].append('conflict')
            continue
        got = B.merge(both, a, b)
        r['merge'].append('ok' if got == S else 'parent' if got in (a, b) else 'other')
    return r


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('out')
    ap.add_argument('--jobs', type=int, default=8)
    ap.add_argument('--functions', type=int, default=24)
    o = ap.parse_args()
    rng, jobs = random.Random(7), []
    every = [(n, f) for n, e in json.loads((ROOT/'config/units.json').read_text())['units'].items() if e['source'].endswith('.c')
             and '/hmi/' not in e['source'] for f, d in e.get('functions', {}).items() if d['status'] == 'STRICT']
    rng.shuffle(every)
    for n, f in every:
        try:
            u = B.Unit(n, ROOT/B.unit_entry(n)['source'], f)
        except ValueError:
            continue
        if 250 <= u.size <= 800:
            jobs.append((n, f, len(jobs)))
        if len(jobs) == o.functions:
            break
    with Pool(o.jobs) as p:
        out = [r for r in p.map(one, jobs) if 'children' in r]
    with open(o.out, 'w') as f:
        json.dump(out, f, indent=1)
    family = collections.defaultdict(lambda: [0, 0])
    for r in out:
        for k, _, hit, *_ in r['back']:
            family[k][0] += hit
            family[k][1] += 1
    print(f'{len(out)} functions, {sum(r["children"] for r in out)} edits, {sum(r["compiled"] for r in out)} compile, '
          f'{sum(r["neutral"] for r in out)} change nothing')
    print(f'one step back: {sum(v[0] for v in family.values())} of {sum(v[1] for v in family.values())}; worst: '
          + ', '.join(f'{k} {v[0]}/{v[1]}' for k, v in sorted(family.items(), key=lambda x: x[1][0]-x[1][1])[:14] if v[0] < v[1]))
    print('merge of two repairs:', dict(collections.Counter(m for r in out for m in r['merge'])))


if __name__ == '__main__':
    background()
    main()
