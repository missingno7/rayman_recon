"""Keep bsearch running over many functions, giving time to the ones that improve (from D:/Prog/mdk_recon).

  python tools/bsearch_all.py --hours 2 [--par 4] [--jobs 7] [--slice 4] [--only UNIT[.FUNC],...] [--max-size N] [--rounds N]

Work list: every game function that config/units.json does not call STRICT and whose own code differs from DOS. Full unit
copies dropped into build/bsearch/ready/<unit>.<FUNC>[.tag].c are picked up as additional starting points while it runs.
State is kept in build/bsearch/all (book.json, one directory per start); a stopped run continues. Diagnostic only.
"""
import argparse
import hashlib
import json
import random
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import BUILD, CONFIG, ROOT, background, load_json  # noqa: E402


def worklist(only):
    out = {}
    control = {f"{r['unit']}.{r['function']}": r for r in json.loads((BUILD/'bsearch/control.json').read_text())} \
        if (BUILD/'bsearch/control.json').exists() else {}
    for unit, e in load_json(CONFIG/'units.json')['units'].items():
        if not e['source'].endswith('.c') or '/hmi/' in e['source']:
            continue
        for f, d in e.get('functions', {}).items():
            key = f'{unit}.{f}'
            if d['status'] == 'STRICT' or only and unit not in only and key not in only:
                continue
            c = control.get(key, {})
            if c.get('place') == 0 or 'conditional' in c.get('error', ''):
                continue                                                 # a carrier: its owner has to move
            out[key] = dict(unit=unit, function=f, src=e['source'], score=c.get('place', 2000), size=c.get('size', 0))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--hours', type=float, default=1)
    ap.add_argument('--par', type=int, default=4)
    ap.add_argument('--jobs', type=int, default=7)
    ap.add_argument('--slice', type=float, default=4, help='minutes of the first run of a function')
    ap.add_argument('--only', default='')
    ap.add_argument('--max-score', type=int, default=10**9)
    ap.add_argument('--rounds', type=int, default=10**9, help='runs per start at most')
    ap.add_argument('--out', type=Path, default=BUILD/'bsearch'/'all')
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    ready = BUILD/'bsearch'/'ready'
    ready.mkdir(parents=True, exist_ok=True)
    base = {k: v for k, v in worklist(set(filter(None, a.only.split(',')))).items() if v['score'] <= a.max_score}
    work = dict(base)
    book = a.out/'book.json'
    runs = json.loads(book.read_text()) if book.exists() else {}
    lock, busy, t0 = threading.Lock(), set(), time.time()
    accepted = set()

    def root_of(key):
        return '.'.join(key.split('@')[0].split('.')[:2])

    def done(key):
        r = root_of(key)
        return r in accepted or any(any(d.glob('hit*.c')) or len(list(d.glob('bind?.c'))) >= 3
                                    for d in a.out.glob(r+'*') if d.is_dir() and root_of(d.name) == r)

    def pickup():
        accepted.clear()
        accepted.update(f'{u}.{f}' for u, e in load_json(CONFIG/'units.json')['units'].items()
                        for f, d in e.get('functions', {}).items() if d['status'] == 'STRICT')
        for p in ready.glob('*.c'):
            r = root_of(p.name[:-2])
            if r not in base:
                continue
            key = f'{r}@{hashlib.sha1(p.read_bytes()).hexdigest()[:6]}'
            if key not in work:
                d = a.out/key
                d.mkdir(exist_ok=True)
                (d/'start.c').write_bytes(p.read_bytes())                # the writer may replace its file
                work[key] = dict(base[r], src=str(d/'start.c'), time=p.stat().st_mtime)

    def priority(key):
        """Untried first, then expected relative gain per slice, then small scores."""
        r = runs.get(key, [])
        if len(r) >= a.rounds:
            return -1
        same = [k for k in work if root_of(k) == root_of(key)]
        newest = max(same, key=lambda k: work[k].get('time', 0))
        if '@' not in key and len(same) > 1 and runs.get(newest) and runs[newest][-1]['to'] < (r[-1]['to'] if r else work[key]['score']):
            return 0                                                     # a rebuilt source is ahead
        if not r:
            return 1000-work[key]['score']/100+(500 if '@' in key else 0)
        last = r[-1]
        gain = (last['from']-last['to'])/max(1, last['from'])
        prev = (r[-2]['from']-r[-2]['to'])/max(1, r[-2]['from']) if len(r) > 1 else gain
        near = 60/(60+last['to'])
        return (0.02+max(gain, prev/2))*(0.3+near)*random.uniform(0.7, 1.3)/(1+0.15*len(r))

    def loop():
        while time.time()-t0 < a.hours*3600:
            with lock:
                pickup()
                todo = [(priority(k), k) for k in work if k not in busy and not done(k)]
                todo = [x for x in todo if x[0] >= 0]
                if not todo:
                    break
                key = max(todo)[1]
                busy.add(key)
            w, n = work[key], len(runs.get(key, []))
            r = subprocess.run([sys.executable, str(ROOT/'tools'/'bsearch.py'), w['unit'], w['function'], '--src', str(ROOT/w['src']),
                                '--minutes', str(a.slice*(1+min(n, 3)/2)), '--jobs', str(a.jobs), '--seed', str(n+1),
                                '--out', str(a.out), '--key', key], capture_output=True, text=True, cwd=ROOT)
            with open(a.out/(key+'.log'), 'a', encoding='utf-8') as f:
                f.write(r.stdout+r.stderr[-1500:])
            rep = None
            if not r.returncode:
                rep = json.loads((a.out/key/'report.json').read_text())
            with lock:
                busy.discard(key)
                row = {'from': rep['seeded'], 'to': rep['best'], 'variants': rep['variants'], 'seconds': rep['seconds'],
                       'carriers': rep['carriers']} if rep else \
                    {'from': 1, 'to': 1, 'error': (r.stderr.strip().split('\n') or [''])[-1][:200]}
                runs.setdefault(key, []).append(row)
                book.write_text(json.dumps(runs, indent=1))
                print(time.strftime('%H:%M'), key, f'run {n+1}', row['from'], '->', row['to'],
                      f"{row.get('variants', 0)} variants", 'CARRIER' if row.get('carriers') else '',
                      'DONE' if done(key) else '', row.get('error', ''), flush=True)

    with ThreadPoolExecutor(a.par) as ex:
        for f in [ex.submit(loop) for _ in range(a.par)]:
            f.result()


if __name__ == '__main__':
    background()
    main()
