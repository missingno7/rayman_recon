"""Move function definitions from unit copies into src/, one function at a time, protecting every accepted function.

  python tools/adopt.py [--dry] [--quality STEERED|SYNTHETIC|NATURAL] UNIT COPY.c [FUNC ...]

Several lanes improve different functions of one unit; whole-file copies would undo each other. This takes only the bodies
(and headers) of FUNC (default: every function whose text differs) and writes src only if the unchanged match.py loses no
STRICT function of the unit. Statuses in config/units.json are raised by `tools/verify.py --accept` afterwards.
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bsearch as B  # noqa: E402
import bsearch_ops  # noqa: E402
from bsearch_edits import bounds  # noqa: E402
from common import BUILD, CONFIG, ROOT, dump_json, load_json  # noqa: E402


def span(src, name):
    a, b = bounds(src, name)
    text = re.sub(r'(?m)^[ \t]*#(?:[^\n]*\\\n)*[^\n]*', lambda m: re.sub(r'[^\n]', ' ', m[0]), bsearch_ops.strip_comments(src[:a]))
    i = max(text.rfind(c, 0, text.rfind(name)) for c in ';}')+1
    return i+re.match(r'\s*', text[i:]).end(), b


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--dry', action='store_true')
    ap.add_argument('--quality', default='STEERED', choices=['STEERED', 'SYNTHETIC', 'NATURAL'])
    ap.add_argument('unit')
    ap.add_argument('copy')
    ap.add_argument('functions', nargs='*')
    a = ap.parse_args()
    cfg = load_json(CONFIG/'units.json')
    ent = cfg['units'][a.unit]
    path = ROOT/ent['source']
    raw = path.read_bytes().decode('latin1')
    eol = '\r\n' if '\r\n' in raw else '\n'
    src = raw.replace('\r\n', '\n')
    new = Path(a.copy).read_bytes().decode('latin1').replace('\r\n', '\n')
    taken = []
    for f in a.functions or list(ent['functions']):
        try:
            x, y, u, v = *span(src, f), *span(new, f)
        except ValueError as e:
            if a.functions:
                raise SystemExit(f'{f}: {e}')
            continue
        if src[x:y] != new[u:v]:
            src = src[:x]+new[u:v]+src[y:]
            taken.append(f)
    if not taken:
        raise SystemExit('nothing differs')
    u = B.Unit(a.unit, path, next(f for f in taken))
    status, lost, gained, _ = B.confirm(u, src, BUILD/'bsearch'/'adopt')
    print(f'{a.unit}: took {taken}; gained {gained}; lost {lost}')
    if lost:
        raise SystemExit('STRICT functions lost; src not changed')
    if a.dry:
        return
    path.write_bytes(src.replace('\n', eol).encode('latin1'))
    for f in set(taken) & set(gained) | {f for f in taken if ent['functions'][f].get('quality')}:
        d = ent['functions'][f]
        if a.quality == 'NATURAL':
            d.pop('quality', None)
        elif f in gained:
            d['quality'] = {'STEERED': 'COMPILER_STEERED', 'SYNTHETIC': 'SYNTHETIC'}[a.quality]
    dump_json(CONFIG/'units.json', cfg)


if __name__ == '__main__':
    main()
