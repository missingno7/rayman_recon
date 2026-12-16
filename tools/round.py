"""One round of "reason, then search" on a function: score hand-written bodies, search from the best of them, report briefly.

  python tools/round.py UNIT FUNC VARIANTS [VARIANTS ...] --lane DIR [--minutes 2] [--jobs 3] [--top 2] [--lines 40]
  python tools/round.py UNIT FUNC --lane DIR                 only search from the best body so far

VARIANTS: text files with one or more bodies `{ ... }` separated by a line `=====`. The first comment line of a body is its
label. A good batch has 5 to 30 bodies that test different causes (structure, widths, statement shape), not spellings: the
search does the spellings and orders. Bodies already tried in this lane are skipped. The search starts from the --top best
new bodies even when they score worse than the best so far, because a body closer to the original source often does at first.

DIR/state/UNIT.FUNC/ keeps best.c (a unit copy), tried.jsonl and the searches. The first start is the best body known
anywhere (tools/best_bodies.py, build/best) or src. An exact body is checked in the real unit with tools/match.py, put into
DIR/UNIT.c and recorded in DIR/index.jsonl. Diagnostic only, src and config are never written.
"""
import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bsearch as B  # noqa: E402
from bsearch_edits import bounds  # noqa: E402
from bsearch_try import differences  # noqa: E402
from common import BUILD, ROOT, background  # noqa: E402


def read(p):
    return Path(p).read_bytes().decode('latin1').replace('\r\n', '\n')


def sha(body):
    return hashlib.sha1(re.sub(r'\s+', ' ', body).encode('latin1', 'replace')).hexdigest()[:10]


def label(body, i):
    m = re.match(r'\s*\{?\s*/\*(.*?)\*/', body, re.S)
    return ' '.join(m[1].split())[:70] if m else f'#{i}'


def put(target, unit_src, name, body):
    """Replace the body of NAME in the unit copy TARGET (made from src when missing)."""
    t = read(target if target.exists() else unit_src)
    a, b = bounds(t, name)
    target.write_bytes((t[:a]+body+t[b:]).encode('latin1'))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('unit')
    ap.add_argument('function')
    ap.add_argument('variants', nargs='*')
    ap.add_argument('--lane', type=Path, required=True)
    ap.add_argument('--minutes', type=float, default=2)
    ap.add_argument('--jobs', type=int, default=3)
    ap.add_argument('--top', type=int, default=2)
    ap.add_argument('--lines', type=int, default=40)
    ap.add_argument('--quality', default='STEERED', choices=['NATURAL', 'STEERED', 'SYNTHETIC'])
    a = ap.parse_args()
    key, src = f'{a.unit}.{a.function}', ROOT/B.unit_entry(a.unit)['source']
    work = a.lane.resolve()/'state'/key
    if not work.is_relative_to(BUILD.resolve()):
        raise SystemExit('--lane has to be inside build/')
    work.mkdir(parents=True, exist_ok=True)
    best = work/'best.c'
    if not best.exists():
        known = BUILD/'best'/(key+'.c')
        shutil.copyfile(known if known.exists() else src, best)
    u = B.Unit(a.unit, best, a.function)
    B.start(u)
    root = u.src[u.h+len(u.head):u.b]
    if names := B.invalid(root, u.reference):
        print(f'the best body so far reads {", ".join(sorted(names))} on a path that has not set it (not valid C): starting from src again')
        root = u.reference
        best.write_bytes(u.full(root).encode('latin1'))
        u = B.Unit(a.unit, best, a.function)
        B.start(u)
    log = work/'tried.jsonl'
    tried = {json.loads(x)['sha'] for x in log.read_text('utf-8').splitlines()} if log.exists() else set()
    rounds = len(list(work.glob('r[0-9]*')))+1
    base = (B.compile_batch([root]) or {}).get(0)
    if not base:
        raise SystemExit('the best body so far does not compile in the batch')
    print(f'{key} round {rounds}: best so far {base[2]} (distance {base[4]}, size {base[1]}/{u.size}, wrong table entries {base[6]})')
    bodies = []
    for f in a.variants:
        for x in read(f).split('\n=====\n'):
            x = x.strip('\n')
            if x.strip() and sha(x) not in tried:
                i, j = (x.index('{'), len(x)) if x.lstrip()[:1] in '{/' else bounds(x, a.function)
                tried.add(sha(x))
                bodies.append((label(x, len(bodies)), re.sub(r'\A(\s*\{)\s*/\*.*?\*/[ \t]*(?=\n)', r'\1', x[i:j], flags=re.S)))   # without its label
    for n, b in list(bodies):
        if names := B.invalid(b, u.reference):
            print(f'  not valid C, reads {", ".join(sorted(names))} on a path that has not set it: {n}')
            bodies.remove((n, b))
    rows = {}
    for i in range(0, len(bodies), B.BATCH):
        for j, r in B.compile_batch([b for _, b in bodies[i:i+B.BATCH]]).items():
            rows[i+j] = r
    with open(log, 'a', encoding='utf-8') as f:
        for i, (n, b) in enumerate(bodies):
            r = rows.get(i)
            f.write(json.dumps(dict(sha=sha(b), label=n, score=r and r[2], distance=r and r[4], round=rounds))+'\n')
    order = sorted(rows, key=lambda i: rows[i][2])
    for i in order[:15]:
        r = rows[i]
        print(f'  {r[2]:5d} distance {r[4]:4d} size {r[1]} table {r[6]}  {bodies[i][0]}')
    bad = [bodies[i][0] for i in range(len(bodies)) if i not in rows]
    if bad:
        print(f'  rejected (no compile, or reads a local before it is set): {len(bad)}:', '; '.join(bad[:6]))
    starts, seen = [], set()
    for i in order:                                                      # the same object twice is one start
        if rows[i][0] not in seen and len(starts) < a.top:
            seen.add(rows[i][0])
            starts.append((bodies[i][0], bodies[i][1]))
    if not bodies:
        starts = [('best so far', root)]
    top, winner = base[2], root

    def search(job):
        k, (n, body) = job
        d = work/f'r{rounds}_{k}'
        d.mkdir(exist_ok=True)
        (d/'start.c').write_bytes(u.full(body).encode('latin1'))
        p = subprocess.run([sys.executable, str(ROOT/'tools/bsearch.py'), a.unit, a.function, '--src', str(d/'start.c'), '--minutes',
                            str(a.minutes), '--jobs', str(max(1, a.jobs//max(1, len(starts)))), '--out', str(work), '--key', d.name,
                            '--seed', str(rounds)], capture_output=True, text=True, cwd=ROOT,
                           creationflags=getattr(subprocess, 'BELOW_NORMAL_PRIORITY_CLASS', 0))
        if p.returncode:
            return n, None, d, (p.stderr.strip().splitlines() or ['?'])[-1][:160]
        return n, json.loads((d/'report.json').read_text()), d, ''

    if a.minutes > 0 and starts:
        with ThreadPoolExecutor(len(starts)) as ex:
            done = list(ex.map(search, enumerate(starts)))
        for n, rep, d, err in done:
            if not rep:
                print(f'  search from "{n}" failed: {err}')
                continue
            print(f"  search {rep['baseline'][0]} -> {rep['best']} ({rep['variants']} variants) from \"{n}\"; edits:",
                  ' | '.join(rep['top'][0]['edits'])[:260])
            found = next(iter(sorted(d.glob('hit*.c'))), d/'best.c')
            if rep['best'] < top and found.exists():
                top, winner = rep['best'], u.body(read(found))
            (d/'pool.json').unlink(missing_ok=True)
    if order and rows[order[0]][2] < top:
        top, winner = rows[order[0]][2], bodies[order[0]][1]
    if winner != root:
        best.write_bytes(u.full(winner).encode('latin1'))
    if top == 0:
        winner = re.sub(r'\n[ \t]*(?=\n[ \t]*\n)', '', re.sub(r'(?m)[ \t]+$', '', winner))
        copy = a.lane.resolve()/f'{a.unit}.c'
        before = copy.read_bytes() if copy.exists() else None
        put(copy, src, a.function, winner)
        status, lost, gained, _ = B.confirm(B.Unit(a.unit, copy, a.function), read(copy), work/'confirm')
        print(f'  in the unit: {status}, lost {lost}, gained {gained}')
        if status == 'STRICT' and not lost:
            with open(a.lane.resolve()/'index.jsonl', 'a', encoding='utf-8') as f:
                f.write(json.dumps(dict(unit=a.unit, function=a.function, file=copy.name, quality=a.quality, new_score=0,
                                        status='STRICT', rounds=rounds))+'\n')
            print(f'DONE {key} is exact. Take the next function.')
            return
        if before is None:
            copy.unlink()
        else:
            copy.write_bytes(before)
        print('  score 0 but not STRICT in the unit (references, jump table or a neighbour): the body stays in best.c')
    print(f'best now {top}'+(f' (was {base[2]})' if top < base[2] else ', unchanged')+f'. Body: {best.relative_to(ROOT).as_posix()}')
    if a.lines:
        text = differences(B.Unit(a.unit, best, a.function), winner).splitlines()
        print('\n'.join(text[:a.lines]+([f'  ... {len(text)-a.lines} more lines'] if len(text) > a.lines else [])))


if __name__ == '__main__':
    background()
    main()
