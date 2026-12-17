"""Collect the best known body of every open function into build/best/UNIT.FUNC.c (unit copies on the current src).

  python tools/best_bodies.py [--jobs 6] [--only UNIT[.FUNC],...]

Looks at src, worker copies (build/workers/*/UNIT.c), round states and the searches in build/bsearch/all. Writes build/best/index.json
with score, distance and origin. Lists exact bodies that are not in src yet. Diagnostic only.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bsearch as B  # noqa: E402
from bsearch_edits import bounds  # noqa: E402
from common import BUILD, CONFIG, ROOT, background, load_json  # noqa: E402
from pipepool import Pool  # noqa: E402


def stored(key, name):
    """Bodies in build/tmp. Its folders may vanish while we look, and a snapshot may link back to build: fixed depths only."""
    out = [*BUILD.glob(f'slotsearch/{key}*.c')]
    for d in (BUILD/'tmp').iterdir():
        if d.name.startswith('bs') or not d.is_dir():
            continue
        try:
            out += [d/key/'best.c', d/'bsearch'/key/'best.c', *d.glob(f'{key}*.c'), *(d.glob(f'{name}.*.c') if d.name == 't2' else ())]
            out += [x/key/'best.c' for x in d.iterdir() if x.is_dir()]
        except OSError:
            continue
    return out


def one(job):
    unit, name, src = job
    try:
        u = B.Unit(unit, ROOT/src, name)
        B.start(u)
        root = u.src[u.h+len(u.head):u.b]
        found, key = {root: 'src'}, f'{unit}.{name}'
        paths = [*BUILD.glob(f'workers/*/{unit}.c'), *BUILD.glob(f'workers/*/state/{key}/best.c')]
        for d in [BUILD/'bsearch'/'all'/key, *BUILD.glob(f'bsearch/all/{key}@*')]:
            paths += [d/'best.c', *sorted(d.glob('hit*.c')), *sorted(d.glob('bind*.c'))[:1]]
        paths += [*BUILD.glob(f'sweep/*/{key}.*/best.c'), *BUILD.glob(f'sweep/starts/{key}.*.c'), *stored(key, name)]
        for p in paths:
            if p.is_file():
                try:
                    t = p.read_bytes().decode('latin1').replace('\r\n', '\n')
                    x, y = bounds(t, name)
                    found.setdefault(t[x:y], p.relative_to(BUILD).as_posix())
                except Exception:                                        # a worker's half-written file
                    continue
        count = len(found)
        bodies, rows = [b for b in found if not B.invalid(b, u.reference)], {}
        for i in range(0, len(bodies), 60):
            for j, r in B.compile_batch(bodies[i:i+60]).items():
                rows[i+j] = r
        k = min(rows, key=lambda i: (rows[i][2], i))
        (BUILD/'best'/f'{key}.c').write_bytes(u.full(bodies[k]).encode('latin1'))
        return dict(unit=unit, function=name, score=rows[k][2], distance=rows[k][4], table=rows[k][6], size=u.size,
                    src=rows.get(0, (0, 0, None))[2], origin=found[bodies[k]], bodies=count, invalid=count-len(bodies))
    except Exception as e:
        return dict(unit=unit, function=name, score=None, error=str(e)[:200])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--jobs', type=int, default=6)
    ap.add_argument('--only', default='')
    a = ap.parse_args()
    only = set(filter(None, a.only.split(',')))
    jobs = [(u, f, e['source']) for u, e in load_json(CONFIG/'units.json')['units'].items()
            if e['source'].endswith('.c') and '/hmi/' not in e['source'] for f, d in e.get('functions', {}).items()
            if d['status'] != 'STRICT' and (not only or u in only or f'{u}.{f}' in only)]
    (BUILD/'best').mkdir(parents=True, exist_ok=True)
    with Pool(a.jobs) as ex:
        rows = list(ex.map(one, jobs))
    index = BUILD/'best'/'index.json'
    if only and index.exists():
        new = {(r['unit'], r['function']) for r in rows}
        rows += [r for r in json.loads(index.read_text()) if (r['unit'], r['function']) not in new]
    rows.sort(key=lambda r: (r['score'] is None, r['score'] or 0))
    index.write_text(json.dumps(rows, indent=1))
    for r in rows:
        print(*(r.get(k) for k in ('score', 'src', 'size', 'table')), f"{r['unit']}.{r['function']}", r.get('origin') or r.get('error'))


if __name__ == '__main__':
    background()
    main()
