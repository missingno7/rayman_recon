"""Dead stores: assignments whose value nobody reads. Valid C without any effect, and no instruction in the object, but the compiler still gives
them names, and those names take part in the unstable sorts that hand out registers and stack homes (docs/COMPILER.md "Order of equal stack homes").
Accepted functions that need one exist (INIT_AFFICHE_PAD_SCREEN); tag them COMPILER_STEERED.
"""
import re

from bsearch_ops import Parser

NAME = r'(?<![\w.])(?<!->)'
TYPES = {'s8', 'u8', 's16', 'u16', 's32', 'u32'}


def edits(head, body):
    tree = Parser(body).block()
    t = body
    masked = re.sub(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|/\*.*?\*/|//[^\n]*', lambda m: ' '*len(m[0]), t, flags=re.S)
    words = set(re.findall(r'\w+', head+body))
    fresh = next(n for n in ['unused', *(f'unused{k}' for k in range(2, 99))] if n not in words)
    lead = next((i for i, s in enumerate(tree.c) if s.k != 'decl'), len(tree.c))
    top = tree.c[lead-1].b if lead else tree.a+1
    local = {it.op[0] for s in tree.c[:lead] for it in s.c if s.op in TYPES and it.op[0] and not it.op[1] and not it.op[2]}
    local -= {v for v in local if re.search(r'&\s*\(*\s*'+v+r'\b', masked)}

    def indent(a):
        w = t[t.rfind('\n', 0, a)+1:a]
        return w if not w.strip() else '    '
    for B in tree.walk():
        if B.k != 'block':
            continue
        for i, s in enumerate(B.c):
            if s.k in ('decl', 'case', 'default', 'label') or s.a < top:
                continue
            put = t[:s.a], '\n'+indent(s.a)+t[s.a:]
            for ty in ('s16', 's32', 'u8'):
                yield 'dead local '+ty, f'{t[:top]}\n    {ty} {fresh};{t[top:s.a]}{fresh} = {"0" if ty == "u8" else "-1"};{put[1]}'
            if s.k == 'expr' and s.c[0].k == 'assign' and s.c[0].op == '=' and s.c[0].c[0].k == 'id':
                v, e = t[s.c[0].c[0].a:s.c[0].c[0].b], s.c[0].c[1]
                if v in local and not re.search(NAME+v+r'\b', masked[e.a:e.b]) and not any(x.k in ('call', 'assign', 'post') for x in e.walk()):
                    yield 'dead store', f'{put[0]}{v} = -1;{put[1]}'
                    back = s                                              # the same assignment again, up to four statements earlier
                    for p in reversed(B.c[max(0, i-4):i]):
                        if p.k != 'expr' or re.search(NAME+v+r'\b', masked[p.a:p.b]):
                            break
                        back = p
                        yield 'dead copy', f'{t[:back.a]}{t[s.a:s.b]}\n{indent(back.a)}{t[back.a:]}'
    if 'goto' in words:
        return
    for k, s in enumerate(tree.c):                                       # a top-level loop may end with a store to a local that is set again later
        loop = s.k in ('for', 'while', 'do') and next((c for c in s.c if c.k == 'block' and c.c), None)
        if not loop or loop.c[-1].k != 'expr':
            continue
        for v in sorted(local):
            name = re.compile(NAME+v+r'\b')
            after = next((q for q in tree.c[k+1:] if name.search(masked[q.a:q.b])), None)
            if after is None or name.search(masked[s.a:s.b]) or after.k != 'expr' or after.c[0].k != 'assign' or after.c[0].op != '=':
                continue
            if t[after.c[0].c[0].a:after.c[0].c[0].b] == v and not name.search(masked[after.c[0].c[1].a:after.c[0].c[1].b]):
                end = loop.c[-1]
                yield 'dead end', f'{t[:end.b]}\n{indent(end.a)}{v} = -1;{t[end.b:]}'
