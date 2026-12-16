"""Benchmark of search settings on functions whose answer is known.

  python tools/bsearch_bench.py make DIR [--functions N] [--edits K]             broken copies of STRICT functions
  python tools/bsearch_bench.py run DIR NAME [--root TREE] [--seeds N] [--variants N] [--lanes N] [--jobs N] -- BSEARCH OPTIONS
  python tools/bsearch_bench.py show DIR [NAME TO COMPARE WITH]

Every case is a STRICT function broken by K random edits of the search, each of which made the object worse, so an answer exists and the edit set can
reach it. It is easier than a real open function (there the right edit may not exist): use it to compare settings and to notice defects, not to
predict how many open functions will close. --root runs the tools of another checkout on the same cases. All settings get the same number of
compiled variants; results are pairs (case, seed), so compare them pairwise with `show`.
"""
import argparse
import json
import random
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from math import comb
from pathlib import Path

import bsearch as B
from common import ROOT, background


def make(a):
    rng, n = random.Random(11), 0
    a.dir.mkdir(parents=True, exist_ok=True)
    every = [(u, f) for u, e in json.loads((ROOT/'config/units.json').read_text())['units'].items() if e['source'].endswith('.c')
             and '/hmi/' not in e['source'] for f, d in e.get('functions', {}).items() if d['status'] == 'STRICT']
    rng.shuffle(every)
    for unit, f in every:
        try:
            u = B.Unit(unit, ROOT/B.unit_entry(unit)['source'], f)
        except ValueError:
            continue
        if not 200 <= u.size <= 700:
            continue
        B.start(u)
        body = u.src[u.h+len(u.head):u.b]
        at = B.compile_batch([body]).get(0)
        if not at or at[2]:
            continue
        labels = []
        for _ in range(a.edits):                                         # each step must make the object worse
            kids = B.balanced(list(B.family(body)), 120, rng)
            got = B.compile_batch([k[0] for k in kids])
            worse = [(j, v) for j, v in got.items() if v[2] > at[2] and not B.invalid(kids[j][0], u.reference)]
            if not worse:
                break
            j, at = rng.choice(worse)
            body = kids[j][0]
            labels.append(kids[j][1])
        if len(labels) < a.edits:
            continue
        (a.dir/f'{unit}.{f}.c').write_bytes(u.full(body).encode('latin1'))
        n += 1
        print(unit, f, 'size', u.size, 'score', at[2], ' | '.join(labels), flush=True)
        if n == a.functions:
            break


def run(a, options):
    def one(job):
        case, seed = job
        unit, f = case.stem.split('.')
        key = f'{a.name}.{unit}.{f}.{seed}'
        out = a.dir/'out'
        subprocess.run([sys.executable, str(a.root/'tools/bsearch.py'), unit, f, '--src', str(case.resolve()), '--fresh', '--no-seeds', '--seed', str(seed),
                        '--variants', str(a.variants), '--minutes', '20', '--jobs', str(a.jobs), '--key', key, '--out', str(out.resolve()), *options],
                       cwd=a.root, capture_output=True)
        p = out/key/'report.json'
        if not p.exists():
            return dict(case=case.stem, seed=seed, error=True)
        r = json.loads(p.read_text())
        return dict(case=case.stem, seed=seed, solved=bool(r['hits'] or r['binds']), best=r['best'], start=r['baseline'][0], variants=r['variants'],
                    objects=r['objects'], seconds=r['seconds'])
    jobs = [(c, s) for s in range(1, a.seeds+1) for c in sorted(a.dir.glob('*.c'))]
    with ThreadPoolExecutor(a.lanes) as ex:
        rows = list(ex.map(one, jobs))
    (a.dir/f'{a.name}.json').write_text(json.dumps(dict(options=options, rows=rows), indent=1))
    show(a)


def sign(w, v):
    return min(1, 2*sum(comb(w+v, i) for i in range(min(w, v)+1))/2**(w+v)) if w+v else 1


def show(a):
    all_ = {p.stem: {(r['case'], r['seed']): r for r in json.loads(p.read_text())['rows']} for p in sorted(a.dir.glob('*.json'))}
    first = a.name if a.what == 'show' and a.name in all_ else next(iter(all_))
    for name in sorted(all_, key=lambda n: n != first):
        rows, base = all_[name], all_[first]
        good = [r for r in rows.values() if r.get('solved')]
        n = sorted(r['variants'] for r in good)
        line = f'{name:14s} solved {len(good)} of {len(rows)} (median {n[len(n)//2] if n else 0} variants), errors {sum("error" in r for r in rows.values())}'
        if name != first:                                                # sign tests on the pairs that differ; the score sees more than solved or not
            pairs = [(0 if r.get('solved') else r['best'], 0 if q.get('solved') else q['best']) for k, r in rows.items()
                     if (q := base.get(k)) and 'error' not in r and 'error' not in q]
            w, v = sum(not x and y > 0 for x, y in pairs), sum(not y and x > 0 for x, y in pairs)
            b, c = sum(x < y for x, y in pairs), sum(x > y for x, y in pairs)
            line += f'; against {first}: solved {w} more, {v} fewer, p={sign(w, v):.2f}; better score {b}, worse {c}, p={sign(b, c):.3f}'
        print(line)


def main():
    argv, options = sys.argv[1:], []
    if '--' in argv:
        options, argv = argv[argv.index('--')+1:], argv[:argv.index('--')]
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('what', choices=('make', 'run', 'show'))
    ap.add_argument('dir', type=Path)
    ap.add_argument('name', nargs='?')
    ap.add_argument('--functions', type=int, default=20)
    ap.add_argument('--edits', type=int, default=4)
    ap.add_argument('--root', type=Path, default=ROOT)
    ap.add_argument('--seeds', type=int, default=3)
    ap.add_argument('--variants', type=int, default=20000)
    ap.add_argument('--lanes', type=int, default=5)
    ap.add_argument('--jobs', type=int, default=4)
    a = ap.parse_args(argv)
    if a.what == 'make':
        make(a)
    elif a.what == 'run':
        run(a, options)
    else:
        show(a)


if __name__ == '__main__':
    background()
    main()
