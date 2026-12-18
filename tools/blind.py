"""A blind start for an open function: the unit without its body, the original code, and tries that count.

  python tools/blind.py make UNIT FUNC LANE [--tries 30] [--draft]   writes build/blind/LANE/UNIT.FUNC/, the folder of one worker
                                                     (--draft [COPY.c] adds the body of src/ or of COPY.c as draft.txt, for a worker told to simplify it)
  python tools/blind.py asm                          in that folder: the original instructions with the names they refer to
  python tools/blind.py try BODY.c                   in that folder: compile the body in its unit, score it, count the try
  python tools/blind.py left                         in that folder: tries left and the best score
  python tools/blind.py audit LANE [--sessions DIR]  paths outside their folder that the Codex workers of LANE named

Method from ai_decomp (docs/research.md, "Start over or go on") and its MDK layout (mdk_recon@27c1b97:tools/blind.py). The earlier
body is in src/, in git and in build/, so the folder holds a copy of src/ in which this body is empty (and the macros only that body
used are removed: an earlier draft wrote them), and the audit reads the worker's commands afterwards. A result whose audit names a
forbidden path is void. Every scored text is kept in attempts.jsonl. Diagnostic only: nothing here accepts a match; score 0 still
has to pass tools/adopt.py and tools/verify.py.
"""
import argparse
import collections
import datetime
import difflib
import json
import os
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'tools'))
FORBID = re.compile(r'(?i)(?<![\w])(?:src[/\\](?=[\w.])|build[/\\](?!blind)(?=[\w.])|scratch[/\\](?=[\w.])|docs[/\\](?=[\w.])|config[/\\](?=[\w.])|external[/\\](?=[\w.])|\.git\b|'
                    r'git\s+(?:log|show|diff|blame|grep|cat-file|archive)|packet\.py|best_bodies|bsearch_try|attempts\.jsonl\.)')


def task():
    p = Path('task.json')
    if not p.exists():
        raise SystemExit('run this from the folder that blind.py make wrote')
    return json.loads(p.read_text('utf-8'))


def listing(u, code, refs):
    """[(offset, mnemonic, text)] with names for the fields that refer to something. refs: {offset: (obj, off)}."""
    import capstone
    names = {}
    for n, v in u.names.items():
        names.setdefault(tuple(v), n)
    order = sorted(k for k in names if all(isinstance(x, int) for x in k))

    def name(v):
        if isinstance(v, (tuple, list)) and v and v[0] == 'const':     # a string or constant in the data, named by its text
            s = v[1] if isinstance(v[1], bytes) else bytes(str(v[1]), 'latin1')
            return 'const "'+s.split(b'\0')[0][:24].decode('latin1')+'"'
        if not (isinstance(v, (tuple, list)) and len(v) == 2 and all(isinstance(x, int) for x in v)):
            return str(v)
        v = tuple(v)
        if v[0] == 2 and 0 <= v[1] < len(u.data):                     # a string literal in the data: name it by its text, as the compiler's side is
            s = u.data[v[1]:v[1]+64].split(b'\0')[0]
            if len(s) >= 3 and all(32 <= c < 127 or c in (9, 10, 13) for c in s) and (v[1] == 0 or u.data[v[1]-1] == 0 or v[1] % 4 == 0):
                return 'const "'+s[:24].decode('latin1')+'"'
        if v[0] == 1 and u.va <= v[1] < u.va+u.size:
            return f'+{v[1]-u.va:x}'
        if v in names:
            return names[v]
        import bisect
        i = bisect.bisect(order, v)-1
        if i >= 0 and order[i][0] == v[0] and 0 <= v[1]-order[i][1] < 0x400:
            return f'{names[order[i]]}+{v[1]-order[i][1]:x}'
        return f'{v[0]}:{v[1]:x}'
    out = []
    for i in capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32).disasm(code, 0):
        fields = [k for k in range(i.address, i.address+i.size) if k in refs]
        t = re.sub(r'(dword|qword|word|byte) ptr ', lambda k: k[1][0]+' ', f'{i.mnemonic} {i.op_str}'.strip())
        if fields:
            t += '   ; '+', '.join(name(refs[k]) for k in fields)
        out.append((i.address, i.mnemonic, t))
    return out


def facts(rows):
    """Calls, referenced names and immediate constants, as a multiset."""
    c = collections.Counter()
    for _, m, t in rows:
        if ';' in t:
            for n in t.split(';', 1)[1].split(','):
                if not n.strip().startswith('+'):
                    c[('call ' if m == 'call' else 'ref ')+n.strip()] += 1
        for k in re.findall(r'(?<![\w+\-\[])(0x[0-9a-f]+|\d+)(?![\w\]])', t.split(';')[0]):
            if m not in ('call', 'jmp') and not m.startswith('j') and int(k, 0) > 8:
                c['const '+k] += 1
    return c


def strip_private(text, body):
    """Remove macros that only this body uses."""
    gone = []
    for m in list(re.finditer(r'(?m)^[ \t]*#[ \t]*define[ \t]+(\w+)(?:.*\\\n)*.*\n?', text)):
        if re.search(r'\b'+m[1]+r'\b', body) and not re.search(r'\b'+m[1]+r'\b', text.replace(m[0], '')):
            gone.append(m[1])
    for n in gone:
        text = re.sub(r'(?m)^[ \t]*#[ \t]*define[ \t]+'+n+r'\b(?:.*\\\n)*.*\n?', '', text)
    return text, gone


def ps1(name):
    """The PS1 decomp's C of this function, if it has real C (names and types are original, the body may differ)."""
    for p in (ROOT/'external'/'rayman-ps1-decomp'/'src').rglob('*.c'):
        t = p.read_text('latin1')
        m = re.search(r'(?m)^[^\n;#]*\b'+re.escape(name)+r'\s*\([^;{]*\)\s*\{', t)
        if m:
            depth, i = 0, m.end()-1
            while i < len(t):
                depth += {'{': 1, '}': -1}.get(t[i], 0)
                i += 1
                if not depth:
                    return t[m.start():i]
    return None


def make(a):
    os.chdir(ROOT)
    import bsearch as B
    u = B.Unit(a.unit, ROOT/B.unit_entry(a.unit)['source'], a.function)
    out = ROOT/'build'/'blind'/a.lane/f'{a.unit}.{a.function}'
    if out.exists():
        raise SystemExit(f'{out} exists')
    (out/'tree').mkdir(parents=True)
    body = u.src[u.h+len(u.head):u.b]
    private = []
    for p in sorted((ROOT/'src').rglob('*')):
        if p.is_file() and p.suffix.lower() in ('.c', '.h', '.asm', '.inc'):
            q = out/'tree'/p.relative_to(ROOT)
            q.parent.mkdir(parents=True, exist_ok=True)
            if p.resolve() == Path(u.path):
                text = u.src[:u.h]+u.head+'{\n    /* the body of this function is what you write */\n}'+u.src[u.b:]
                text, private = strip_private(text, body)
                q.write_text(text, 'latin1', newline='\n')
            else:
                shutil.copyfile(p, q)
    rows = listing(u, u.want, u.goal)
    other = ps1(a.function)
    head = u.head.strip()
    (out/'original.txt').write_text(
        f'{a.function} in {B.unit_entry(a.unit)["source"]}, {u.size} bytes, {len(rows)} instructions, DOS 1:{u.va:05x}\n{head}\n\n'
        + (f'PS1 version of this function (another compiler and platform: names and types help, the body may differ):\n{other}\n\n' if other else '')
        + 'Original code (d/w/b = operand size; +N = offset inside this function; ; NAME = what a relocated field refers to)\n'
        + '\n'.join(f'+{o:04x} {t}' for o, _, t in rows)+'\n', 'utf-8')
    (out/'task.json').write_text(json.dumps(dict(unit=a.unit, name=a.function, head=head, tries=a.tries, private_macros_removed=private,
                                                 made=datetime.datetime.now().isoformat(timespec='seconds')), indent=1), 'utf-8')
    (out/'attempts.jsonl').write_text('', 'utf-8')
    if a.draft:
        if a.draft != 'src':                                           # a better stored body than the one in src/
            d = B.Unit(a.unit, a.draft, a.function)
            body, private = d.src[d.h+len(d.head):d.b], strip_private(d.src[:d.h]+d.src[d.b:]+'\n', d.src[d.h+len(d.head):d.b])[1]
            u = d
        macros = [m[0] for m in re.finditer(r'(?m)^[ \t]*#[ \t]*define[ \t]+(\w+)(?:.*\\\n)*.*\n?', u.src) if m[1] in private]
        (out/'draft.txt').write_text(''.join(macros)+('\n' if macros else '')+head+'\n'+body+'\n', 'latin1', newline='\n')
    print(out)


def attempt(a):
    t = task()
    here = Path.cwd()
    log = here/'attempts.jsonl'
    done = [json.loads(x) for x in log.read_text('utf-8').splitlines() if x.strip()]
    used = sum(1 for x in done if x.get('score') is not None)
    if used >= t['tries']:
        raise SystemExit(f'all {t["tries"]} tries are used')
    text = Path(a.body).read_bytes().decode('latin1').replace('\r\n', '\n').strip()
    if not (text.startswith('{') and text.endswith('}')):
        raise SystemExit('the file must hold only the body, from { to }')
    os.chdir(ROOT)
    import bsearch as B
    from pathlib import Path as P
    u = B.Unit(t['unit'], ROOT/B.unit_entry(t['unit'])['source'], t['name'])
    B.start(u)
    with B.scratch() as td:
        mod, err = B.CC.run(u.flags, u.full(text).encode('latin1'), P(td))
    os.chdir(here)
    stamp = datetime.datetime.now().isoformat(timespec='seconds')
    if mod is None:
        msgs = [x for x in err.splitlines() if re.search(r'(?i)error|warning', x)]
        print('does not compile in its unit (not counted):\n'+'\n'.join(re.sub(r'^.*?\(', '(', x) for x in msgs[:12]))
        with log.open('a', encoding='utf-8') as fh:
            fh.write(json.dumps(dict(at=stamp, score=None, text=text))+'\n')
        return
    os.chdir(ROOT)
    r = B.compile_batch([text]).get(0)
    ex = B.Extents(mod, u)
    k = next(i for i, (o, n) in enumerate(ex.pubs) if B.match.demangle(n) == u.name)
    _, got, names, table, _ = ex.result(k)
    os.chdir(here)
    want, have = listing(u, u.want, u.goal), listing(u, got, dict(names))
    with log.open('a', encoding='utf-8') as fh:
        fh.write(json.dumps(dict(at=stamp, score=r[2] if r else None, bytes=r[3] if r else None, size=len(got), text=text))+'\n')
    exact = r and r[2] == 0
    print(f'{"EXACT" if exact else "score "+str(r[2] if r else "?")}: differing bytes {r[3] if r else "?"}, size {len(got)}/{u.size}, '
          f'try {used+1} of {t["tries"]}'+('  (0 is exact with references checked; the project gate still has to prove it)' if exact else ''))
    miss, extra = facts(want)-facts(have), facts(have)-facts(want)
    if miss or extra:
        print('facts that differ (calls, names, constants): only in the original: '
              + ', '.join(f'{x} x{v}' for x, v in sorted(miss.items()))[:900]
              + ' | only in yours: '+', '.join(f'{x} x{v}' for x, v in sorted(extra.items()))[:900])
    if not exact:
        a_, b_, shown = [x[2] for x in want], [x[2] for x in have], 0
        for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a_, b_, autojunk=False).get_opcodes():
            if op == 'equal':
                continue
            print(f'-- original +{want[i1][0]:x} .. | yours' if i1 < len(want) else '-- end | yours')
            for n in range(max(i2-i1, j2-j1)):
                print(f'  {a_[i1+n] if i1+n < i2 else "":52} | {b_[j1+n] if j1+n < j2 else ""}')
                shown += 1
            if shown > a.lines:
                print('... more differences')
                break


def left(_):
    t = task()
    done = [json.loads(x) for x in Path('attempts.jsonl').read_text('utf-8').splitlines() if x.strip()]
    scores = [x['score'] for x in done if x.get('score') is not None]
    print(f'{t["tries"]-len(scores)} of {t["tries"]} tries left; best score {min(scores, default=None)}')


def asm(_):
    print(Path('original.txt').read_text('utf-8'))


def audit(a):
    lane = ROOT/'build'/'blind'/a.lane
    sessions = Path(a.sessions or Path.home()/'.codex'/'sessions')
    folders = {p.parent.resolve().as_posix().lower() for p in lane.glob('*/task.json')}
    bad, seen = collections.defaultdict(list), 0
    for f in sessions.rglob('rollout-*.jsonl'):
        if f.stat().st_mtime < lane.stat().st_ctime:
            continue
        text = f.read_text('utf-8', 'replace')
        if not any(d in text.replace('\\\\', '/').replace('\\', '/').lower() for d in folders):
            continue
        seen += 1
        for line in text.splitlines():
            try:
                x = json.loads(line)
            except ValueError:
                continue
            p = x.get('payload') or {}
            if p.get('type') not in ('function_call', 'local_shell_call', 'custom_tool_call'):
                continue
            cmd = json.dumps(p.get('arguments') or p.get('action') or p.get('input') or '')
            cmd = cmd.replace('\\\\\\"', '"').replace('\\"', '"').replace('\\\\', '/').replace('\\', '/')   # escaped quotes are not paths
            cmd = re.sub(r'(?i)[\w:/.-]*/build/blind/', 'BLIND/', cmd)
            cmd = re.sub(r'(?i)tree/src', 'tree/OWNCOPY', cmd)
            cmd = re.sub(r'(?i)d:/prog/rayman_recon/tools/blind\.py', 'BLINDPY', cmd)
            for m in FORBID.finditer(cmd):
                bad[f.name].append(cmd[max(0, m.start()-80):m.end()+80])
    for k, v in bad.items():
        print(k, len(v))
        for x in v[:5]:
            print('   ', x)
    print(f'{seen} sessions read', 'clean' if not bad else 'VOID: forbidden paths named')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    m = sub.add_parser('make')
    m.add_argument('unit')
    m.add_argument('function')
    m.add_argument('lane')
    m.add_argument('--tries', type=int, default=30)
    m.add_argument('--draft', nargs='?', const='src', help='also write draft.txt: the body in src/, or in this copy of the unit')
    t = sub.add_parser('try')
    t.add_argument('body')
    t.add_argument('--lines', type=int, default=60)
    sub.add_parser('left')
    sub.add_parser('asm')
    d = sub.add_parser('audit')
    d.add_argument('lane')
    d.add_argument('--sessions')
    a = ap.parse_args()
    dict(make=make, left=left, asm=asm, audit=audit).get(a.cmd, attempt)(a)


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
