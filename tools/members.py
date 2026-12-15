"""Does reading a global as a structure member instead of a separate variable (or the reverse) change a function for the better?

  python tools/members.py UNIT FUNC [--src COPY.c] [--out FILE]
  python tools/members.py --all [--jobs 6] [--max-score N]        every open function, from build/best (tools/best_bodies.py)

From D:/Prog/mdk_recon tools/members.py: Watcom schedules and reuses loads differently for `state.seconds` and for a separate
variable at the same address. The search edits bodies, not declarations, so it cannot find this. Every global scalar or pointer
is tried as member of its own structure and grouped with its neighbours, every member of a global object as a separate variable
('sep'). The best change is kept and the step repeated. The output is a LEAD: the real parent structure needs evidence
(layout, block copies, PS1/Android symbols) before it may enter src.
"""
import argparse
import json
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bsearch as B  # noqa: E402
from common import BUILD, ROOT, background  # noqa: E402

DECL = re.compile(r'(?m)^[ \t]*extern\s+((?:(?:const|unsigned|signed|struct|volatile)\s+)*[A-Za-z_]\w*)\s+([^;(){}]+);')
SIZE = {'u8': 1, 's8': 1, 'char': 1, 'u16': 2, 's16': 2, 'short': 2}


def closure(u):
    texts, seen, todo = [], set(), [u.src]
    while todo:
        t = todo.pop()
        texts.append(re.sub(r'(?s)/\*.*?\*/', ' ', t))
        for h in re.findall(r'#\s*include\s+"([^"]+)"', t):
            for p in (ROOT/'src'/'include'/h, ROOT/'src'/h):
                if h not in seen and p.exists():
                    seen.add(h)
                    todo.append(p.read_text('latin1').replace('\r\n', '\n'))
    return '\n'.join(texts)


def declarations(text):
    out = {}
    for m in DECL.finditer(text):
        for d in m[2].split(','):
            n = re.fullmatch(r'\s*(\**)\s*(\w+)\s*', d)
            if n:
                out[n[2]] = (m[1], n[1])
    return out


def fields(u, body, text):
    """{'object.field': (type, stars, dimensions)} for the members of global objects that body names."""
    out = {}
    for g, f in sorted(set(re.findall(r'(?<![\w.>])([A-Za-z_]\w*)\.([A-Za-z_]\w*)', body))):
        m = re.search(r'extern\s+(?:struct\s+)?(\w+)\s+(?:[^;]*,\s*)?'+g+r'\s*[;,]', text) if g in u.names else None
        ends = [x.start() for x in re.finditer(r'\}\s*'+m[1]+r'\s*;', text)] if m else []
        if not ends:
            continue
        depth, i = 1, ends[-1]-1
        while depth and i > 0:
            depth += (text[i] == '}')-(text[i] == '{')
            i -= 1
        for d in re.finditer(r'([A-Za-z_][\w ]*?)\s+([^;{}()]*);', text[i:ends[-1]]):
            for x in d[2].split(','):
                n = re.fullmatch(r'\s*(\**)\s*'+f+r'\s*((?:\[[^\]]*\])*)\s*', x)
                if n:
                    out[g+'.'+f] = (d[1], n[1], n[2])
    return out


def apply(u, body, views):
    """views: {name: ('own' | 'sep' | group number)}"""
    head, groups = '', {}
    for n, v in sorted(views.items()):
        if v == 'sep':
            ty, st, dim = u.fields[n]
            z = 'zs_'+n.replace('.', '_')
            head += f'\n    extern {ty} {st}{z}{dim};'
            body = re.sub(r'(?<![\w.>])'+re.escape(n)+r'\b', z, body)
            continue
        ty, st = u.decl[n]
        if v == 'own':
            head += f'\n    extern struct {{ {ty} {st}v; }} zm_{n};'
            new = f'zm_{n}.v'
        else:
            groups.setdefault(v, []).append(n)
            new = f'zg_{v}.{n}'
        body = re.sub(r'(?<![\w.])(?<!->)'+n+r'\b', lambda m: new, body)
    for g, names in groups.items():
        at, inside = None, ''
        for k, n in enumerate(sorted(names, key=lambda n: u.names[n])):
            va = u.names[n][1]
            if at is not None and va > at:
                inside += f' char pad{k}[{va-at}];'
            inside += f' {u.decl[n][0]} {u.decl[n][1]}{n};'
            at = va+(4 if u.decl[n][1] else SIZE.get(u.decl[n][0].split()[-1], 4))
        head += f'\n    extern struct {{{inside} }} zg_{g};'
    i = body.index('{')+1
    return body[:i]+head+body[i:]


def probe(unit, name, src, rounds=3):
    u = B.Unit(unit, src, name)
    B.start(u)
    text = closure(u)
    u.known = set(re.findall(r'\w+', u.src))                             # the views add no locals
    root = u.src[u.h+len(u.head):u.b]
    u.unset = B.unset(root, u.known)
    u.decl = declarations(text)
    plain = re.sub(r'(?s)/\*.*?\*/|"(?:\\.|[^"\\])*"', ' ', root)
    local = set(re.findall(r'(?m)^\s+(?:[a-z_]\w*\s+)+\**(\w+)\s*(?:=[^;]*)?;', plain))
    used = sorted((n for n in u.decl if n in u.names and n not in local and re.search(r'(?<![\w.])(?<!->)'+n+r'\b', plain)
                   and not re.search(r'(?<![\w.>])'+n+r'\s*(\.|\()', plain)), key=lambda n: u.names[n])
    groups, last = [], None
    for n in used:
        v = u.names[n]
        if last is None or v[0] != last[0] or v[1]-last[1] > 64:
            groups.append([])
        groups[-1].append(n)
        last = v
    moves = [{n: 'own'} for n in used]
    for k, g in enumerate(groups):
        if len(g) > 1:
            moves.append({n: k for n in g})
            moves += [{g[i]: k, g[i+1]: k} for i in range(len(g)-1) if len(g) > 2]
    moves.append({n: 'own' for n in used})
    u.fields = fields(u, plain, text)
    moves += [{n: 'sep'} for n in u.fields]
    for g in {n.split('.')[0] for n in u.fields}:
        moves.append({n: 'sep' for n in u.fields if n.startswith(g+'.')})
    moves = [m for m in moves if m]

    def scores(views):
        bodies, out = [apply(u, root, v) for v in views], {}
        for i in range(0, len(bodies), 60):
            for j, r in B.compile_batch(bodies[i:i+60]).items():
                out[i+j] = r[2]
        return out
    best, state = scores([{}]).get(0, 10**9), {}
    first, step = best, 0
    for _ in range(rounds):
        tries = [dict(state, **m) for m in moves if any(state.get(n) != v for n, v in m.items())]
        res = scores(tries) if tries else {}
        step += len(res)
        if not res or min(res.values()) >= best:
            break
        k = min(res, key=res.get)
        best, state = res[k], tries[k]
        if not best:
            break
    return dict(unit=unit, function=name, start=first, best=best, views=state, globals=len(used), fields=len(u.fields), compiled=step), \
        u.full(apply(u, root, state)) if state else None


def job(row):
    try:
        r, text = probe(row['unit'], row['function'], BUILD/'best'/f"{row['unit']}.{row['function']}.c")
        if text:
            (BUILD/'best'/'members').mkdir(exist_ok=True)
            (BUILD/'best'/'members'/f"{row['unit']}.{row['function']}.c").write_bytes(text.encode('latin1'))
        return r
    except Exception as e:
        return dict(unit=row['unit'], function=row['function'], error=repr(e)[:200])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('unit', nargs='?')
    ap.add_argument('function', nargs='?')
    ap.add_argument('--src', type=Path)
    ap.add_argument('--out', type=Path)
    ap.add_argument('--all', action='store_true')
    ap.add_argument('--jobs', type=int, default=6)
    ap.add_argument('--max-score', type=int, default=10**9)
    a = ap.parse_args()
    if not a.all:
        r, text = probe(a.unit, a.function, a.src or ROOT/B.unit_entry(a.unit)['source'])
        print(r)
        if a.out and text:
            a.out.write_bytes(text.encode('latin1'))
        return
    rows = [r for r in json.loads((BUILD/'best'/'index.json').read_text()) if r['score'] and r['score'] <= a.max_score]
    out = []
    with ProcessPoolExecutor(a.jobs) as ex:
        for r in ex.map(job, rows):
            out.append(r)
            if r.get('error') or r['best'] < r['start']:
                print(f"{r['unit']}.{r['function']}", r.get('error') or f"{r['start']} -> {r['best']} {r['views']}", flush=True)
    (BUILD/'best'/'members.json').write_text(json.dumps(out, indent=1))
    print(len(out), 'functions,', sum(r.get('compiled', 0) for r in out), 'views compiled,',
          sum(1 for r in out if r.get('best') == 0), 'exact')


if __name__ == '__main__':
    background()
    main()
