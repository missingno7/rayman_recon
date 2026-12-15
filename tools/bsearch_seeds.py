"""Collect every earlier body of the open functions as extra starting states for bsearch.

  python tools/bsearch_seeds.py [UNIT[.FUNC] ...]

Sources: all revisions of the unit in Git and the unit copies kept under build/workers and build/bsearch/ready. One JSON
list of distinct bodies per function in build/bsearch/seeds/; tools/bsearch.py loads it. A body that no longer compiles
is dropped there. Most bodies are worse as a whole; selection by instruction and merging can still use their parts.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bsearch_edits import bounds  # noqa: E402
from common import BUILD, CONFIG, ROOT, load_json  # noqa: E402


def git(*args):
    return subprocess.run(['git', *args], cwd=ROOT, capture_output=True).stdout


def main(only):
    out = BUILD/'bsearch'/'seeds'
    out.mkdir(parents=True, exist_ok=True)
    files = {}
    for d in (BUILD/'workers', BUILD/'bsearch'/'ready'):
        for p in d.rglob('*.c') if d.exists() else ():
            try:
                big = p.stat().st_size > 400_000
            except OSError:                                              # a running worker removed it
                continue
            if not big:
                files.setdefault(re.split(r'[.@_]', p.name)[0], []).append(p)
                files.setdefault(p.parent.name, []).append(p)
    for unit, e in load_json(CONFIG/'units.json')['units'].items():
        if not e['source'].endswith('.c') or '/hmi/' in e['source']:
            continue
        names = [f for f, d in e.get('functions', {}).items() if d['status'] != 'STRICT'
                 and (not only or unit in only or f'{unit}.{f}' in only)]
        if not names:
            continue
        texts = [git('show', f'{c}:{e["source"]}') for c in git('log', '--format=%h', '--', e['source']).decode().split()]
        stem = Path(e['source']).stem
        for p in {p for k in {unit, stem, *names} for p in files.get(k, ())}:
            try:
                texts.append(p.read_bytes())
            except OSError:
                pass
        for n in names:
            seen = {}
            now = (ROOT/e['source']).read_bytes()
            for k, raw in enumerate([now, *texts]):
                src = raw.decode('latin1').replace('\r\n', '\n')
                try:
                    a, b = bounds(src, n)
                except ValueError:
                    continue
                seen.setdefault(re.sub(r'\s+', ' ', src[a:b]), src[a:b])
            bodies = list(seen.values())[1:600]
            (out/f'{unit}.{n}.json').write_text(json.dumps(bodies))
            print(unit, n, len(bodies))


if __name__ == '__main__':
    main(set(sys.argv[1:]))
