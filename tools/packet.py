"""Everything needed to reason about one open function, in one compact text (docs/BSEARCH.md "Reason, then search").

  python tools/packet.py UNIT FUNC [--src COPY.c] [--no-dos] [--max-dos 260]

Best known body (build/best), the declarations it uses, the DOS code with symbol names, the aligned instruction differences, the
first computational difference (semir), STRICT functions with the same code at the first difference, the member probe and what
earlier lanes wrote about it. Read it once, then work with tools/round.py.
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bsearch as B  # noqa: E402
from bsearch_try import differences  # noqa: E402
from common import BUILD, ROOT  # noqa: E402
from like import Corpus  # noqa: E402
from members import closure  # noqa: E402


def tool(*args):
    r = subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True, cwd=ROOT, errors='replace')
    return r.stdout


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('unit')
    ap.add_argument('function')
    ap.add_argument('--src', type=Path)
    ap.add_argument('--no-dos', action='store_true')
    ap.add_argument('--max-dos', type=int, default=260)
    a = ap.parse_args()
    key = f'{a.unit}.{a.function}'
    src = a.src or BUILD/'best'/f'{key}.c'
    if not src.exists():
        src = ROOT/B.unit_entry(a.unit)['source']
    u = B.Unit(a.unit, src, a.function)
    B.start(u)
    body = u.src[u.h+len(u.head):u.b]
    r = B.compile_batch([body]).get(0)
    print(f'## {key}: score {r[2]}, distance {r[4]}, size {r[1]}/{u.size}, wrong table entries {r[6]}\n\n### Best body ({src})')
    print(u.head.strip(), body, sep='\n')
    text, words = closure(u), set(re.findall(r'[A-Za-z_]\w*', re.sub(r'(?s)/\*.*?\*/', ' ', body)))
    seen, lines = set(), []
    for m in re.finditer(r'(?m)^(?:extern\s+)?[A-Za-z_][\w \t*]*?\b(\w+)\s*(?:\([^;{}]*\)|(?:\[[^\]]*\])*)\s*;', text):
        if m[1] in words and m[1] not in seen and m[1] != a.function and not m[0].startswith(('return', 'typedef')):
            seen.add(m[1])
            va = u.names.get(m[1])
            lines.append(' '.join(m[0].split())+(f'  /* {va[0]}:{va[1]:05x} */' if va else ''))
    print('\n### Declarations used\n'+'\n'.join(lines))
    if not a.no_dos:
        out = []
        for x in tool('tools/disasm.py', a.function).splitlines()[1:]:
            m = re.match(r'1:([0-9a-f]+)\s+[0-9a-f]+\s+(.*)', x)
            if m:
                t = re.sub(r'\s+', ' ', re.sub(r'(dword|word|byte) ptr ', lambda k: k[1][0]+' ', m[2])).replace(' ; fix@', ' ;').strip()
                out.append(f'+{int(m[1], 16)-u.va:04x} '+re.sub(r';\+\d+->', ';', t))
        print(f'\n### DOS code ({len(out)} instructions, d/w/b = operand size)\n'+'\n'.join(out[:a.max_dos]))
        if len(out) > a.max_dos:
            print(f'... {len(out)-a.max_dos} more: python tools/disasm.py {a.function}')
    diff = differences(u, body).splitlines()
    print('\n### Differences (aligned)\n'+'\n'.join(diff[:70])+(f'\n... {len(diff)-70} more lines' if len(diff) > 70 else ''))
    print('\n### First computational difference (tools/semir.py)\n'+'\n'.join(
        x[:230] for x in tool('tools/semir.py', a.unit, a.function, '--src', src).splitlines()[:5]))
    first = next((int(m[1], 16) for x in diff if (m := re.match(r'\s*DOS  \+([0-9a-f]+)', x))), None)
    if first is not None:
        c = Corpus()
        for n in (6, 5, 4, 3):
            ins, seq = c.decode(u.va+first, 16*n)
            hits = [h for h in c.search(re.escape('; '.join(seq[:n]))) if h[2] != a.function]
            if hits:
                print(f'\n### {len(hits)} STRICT functions contain the {n} DOS instructions at +{first:04x} ({"; ".join(seq[:n])})\n'
                      + ', '.join(f'{h[1]}.{h[2]} ({h[0]} B)' for h in hits[:6]))
                break
    p = BUILD/'best'/'members.json'
    for m in json.loads(p.read_text()) if p.exists() else []:
        if m['unit'] == a.unit and m['function'] == a.function and m.get('views'):
            print(f"\n### Member probe: {m['start']} -> {m['best']} with {m['views']} (a lead about how these globals are accessed)")
    tried, searches = {}, []
    for d in BUILD.glob(f'workers/*/state/{key}'):                      # the capsule: what any session already tested
        log = d/'tried.jsonl'
        for x in log.read_text('utf-8').splitlines() if log.exists() else []:
            x = json.loads(x)
            n = ' '.join(re.sub(r'\d+', '', x['label']).split())         # numbered variants of one cause count once
            if n not in tried or (x['score'] or 10**9) < (tried[n] or 10**9):
                tried[n] = x['score']
        for p in d.glob('r[0-9]*/report.json'):
            x = json.loads(p.read_text())
            searches.append((x['best'], f"{x['baseline'][0]} -> {x['best']} ({' | '.join(x['top'][0]['edits'])[:90]})"))
    if tried or searches:
        rows = sorted(tried.items(), key=lambda kv: kv[1] if kv[1] is not None else 10**9)
        print(f'\n### Already tried ({len(rows)} causes, score after the plain compile; do not repeat)\n'
              + '; '.join(f'{n}: {s}' for n, s in rows[:30])+f'\nBest searches of {len(searches)}: '+'; '.join(s for _, s in sorted(searches)[:4]))
    notes = []
    for p in sorted(BUILD.glob('workers/*/REPORT.md'), key=lambda p: -p.stat().st_mtime):
        for x in p.read_text('utf-8', 'replace').splitlines():
            if re.search(r'\b'+a.function+r'\b', x) and len(x) > 60 and 'index.jsonl' not in x:
                notes.append(f'{p.parent.name}: {x.strip()[:420]}')
    if notes:
        print('\n### Earlier notes (leads and negative results, check their scope)\n'+'\n'.join(notes[:7]))


if __name__ == '__main__':
    main()
