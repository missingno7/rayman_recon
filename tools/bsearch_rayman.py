"""Edit families for bsearch that come from Rayman's own closures (docs/CAUSES.md H8, H12; docs/BSEARCH.md).

Switch and case structure (jump-table owners), the approved ORIGINAL_INLINE helpers, predicate materialisation, snapshots
of variables and parameters, address-taken copies. Same contract as bsearch_ops.edits: yields (label, new body); meaning is
not checked here, the original bytes are.
"""
import re

from bsearch_ops import NEG, Parser, strip_comments, tail_ret

HELPERS = {'abs32_inline', 'sgn', 'min32', 'max32', 'ashr16', 'ashl16', 'ashl32', 'ashr32_inline', 'inrange'}
ABS = re.compile(r'(?i)abs(_\w+|32)?$|labs$')


def groups(ss):
    """[(labels, statements)] of a switch body; None when it does not start with a label."""
    out = []
    for s in ss:
        if s.k == 'label':
            if not out or out[-1][1]:
                out.append(([], []))
            out[-1][0].append(s)
        elif not out:
            return None
        else:
            out[-1][1].append(s)
    return out


def edits(head, body):
    try:
        tree = Parser(body).block()
    except (ValueError, IndexError):
        return
    t = body
    masked = strip_comments(t)
    nodes = list(tree.walk())

    def S(n):
        return t[n.a:n.b]

    def rep(*subs):
        out, last = [], 0
        for a, b, s in sorted(subs, key=lambda x: (x[0], x[1])):
            if a < last:
                return t
            out += [t[last:a], s]
            last = b
        return ''.join(out)+t[last:]

    def atom(n):
        return S(n) if n.k in ('id', 'num', 'paren', 'index', 'call', 'field', 'post') else f'({S(n)})'

    def bare(n):
        while n.k == 'paren':
            n = n.c[0]
        return n

    def indent(a):
        w = t[t.rfind('\n', 0, a)+1:a]
        return w if not w.strip() else '    '

    decls = {it.op[0]: (n.op, it.op[1], it.op[2], n, it) for n in nodes if n.k == 'decl' for it in n.c}
    lead = next((i for i, s in enumerate(tree.c) if s.k != 'decl'), len(tree.c))
    top = tree.c[lead-1].b if lead else tree.a+1
    fresh = next(v for v in ('copy', 'copy2', 'copy3', 'copy4', 'copy5', 'copy6', *(f'copy{i}' for i in range(7, 99)))
                 if v not in decls and not re.search(r'\b'+v+r'\b', masked))
    params = {m[3]: (m[1].strip(), m[2]) for m in re.finditer(r'((?:unsigned |struct |const )?\w+)\s*(\**)\s*(\w+)\s*(?=[,)])', head)
              if m[3] != 'void'}

    # ---- switch structure
    for n in nodes:
        if n.k != 'switch' or n.c[1].k != 'block':
            continue
        ss = n.c[1].c
        gs = groups(ss)
        if not gs or any(s.k == 'decl' for s in ss):
            continue
        span = [(g[0][0].a, (g[1] or g[0])[-1].b) for g in gs]
        closed = [tail_ret(g[1]) for g in gs]
        ind = indent(gs[0][0][0].a)
        for i in range(len(gs)):
            before = i == 0 or closed[i-1]
            if not (before and closed[i]):
                continue
            for j in range(i+1, len(gs)):
                if closed[j] and closed[j-1]:
                    (a, b), (c, d) = span[i], span[j]
                    if j-i <= 3 or len(gs) < 12:
                        yield 'case swap', rep((a, b, t[c:d]), (c, d, t[a:b]))
                    if j-i > 1:
                        yield 'case move', rep((a, d, t[c:d]+'\n'+ind+t[a:span[j-1][1]]))
                        yield 'case move', rep((a, d, t[span[i+1][0]:d]+'\n'+ind+t[a:b]))
        for i, (ls, st) in enumerate(gs):
            if len(ls) > 1:
                for k in range(len(ls)-1):
                    yield 'case label order', rep((ls[k].a, ls[k].b, S(ls[k+1])), (ls[k+1].a, ls[k+1].b, S(ls[k])))
                if closed[i]:
                    code = t[st[0].a:st[-1].b]
                    for k in range(len(ls)-1):                           # a separate body for the first labels
                        yield 'case split', rep((ls[k].b, ls[k].b, f'\n{ind}    {code}'))
                    if len(code) < 200:
                        yield 'case split', rep((ls[0].a, st[-1].b, ('\n'+ind).join(f'{S(l)}\n{ind}    {code}' for l in ls)))
            if st and closed[i]:
                for j in range(len(gs)):                                 # merge identical bodies
                    if j != i and gs[j][1] and t[st[0].a:st[-1].b].split() == t[gs[j][1][0].a:gs[j][1][-1].b].split() \
                            and (j == 0 or closed[j-1]):
                        yield 'case merge', rep((span[j][0], span[j][1], ''), (ls[0].a, ls[0].a, ' '.join(map(S, gs[j][0]))+' '))
                        yield 'case merge', rep((span[j][0], span[j][1], ''), (ls[-1].b, ls[-1].b, ' '+' '.join(map(S, gs[j][0]))))
        names = [S(l) for g in gs for l in g[0]]
        last = gs[-1][1][-1] if gs[-1][1] else None
        if not any(x.startswith('default') for x in names):
            tail = '' if last is None or closed[-1] else f'\n{ind}    break;'
            yield 'default break', rep((n.b-1, n.b-1, f'{tail}\n{ind}default:\n{ind}    break;\n{ind}'))
            yield 'default first', rep((gs[0][0][0].a, gs[0][0][0].a, f'default:\n{ind}    break;\n{ind}'))
        for i, (ls, st) in enumerate(gs):
            if len(ls) == 1 and S(ls[0]).startswith('default') and len(st) == 1 and st[0].k == 'break':
                yield 'drop default', rep((span[i][0], span[i][1], ''))
        if last is not None:
            if last.k == 'break':
                yield 'drop last break', rep((last.a, last.b, '')) if len(gs[-1][1]) > 1 else t
            elif not closed[-1]:
                yield 'add last break', rep((last.b, last.b, f'\n{ind}    break;'))
        if len(gs) <= 4 and all(closed[:-1]):                            # as an if chain
            chain, ok = [], True
            for ls, st in gs:
                inner = st[:-1] if st and st[-1].k == 'break' else st
                if any(x.k == 'break' for s in inner for x in s.walk()):
                    ok = False
                    break
                code = ' '.join(S(s) for s in inner)
                values = [re.fullmatch(r'case\s+(.+?)\s*:', S(l), re.S) for l in ls]
                if any(v is None for v in values):
                    chain.append((None, code))
                else:
                    chain.append((' || '.join(f'{atom(n.c[0])} == {v[1]}' for v in values), code))
            if ok and all(c for c, _ in chain[:-1]):
                yield 'switch to if', rep((n.a, n.b, ' else '.join((f'if ({c}) ' if c else '')+f'{{ {code} }}' for c, code in chain)))
    for n in nodes:                                                      # if (x == 1) .. else if (x == 2) .. to switch
        if n.k == 'if':
            arms, x, key, rest = [], n, None, None
            while True:
                c = bare(x.c[0])
                if c.k != 'bin' or c.op != '==' or c.c[1].k not in ('num', 'id'):
                    break
                if key is not None and S(c.c[0]) != key:
                    break
                key = S(c.c[0])
                arms.append((S(c.c[1]), x.c[1]))
                rest = x.c[2] if len(x.c) == 3 else None
                if rest is None or rest.k != 'if':
                    break
                x = rest
                rest = x
            if arms and (len(arms) > 1 or rest is not None) and not any(
                    q.k == 'break' for _, b in arms for q in b.walk()):
                out = [f'switch ({key}) {{']
                for v, b in arms:
                    inner = ' '.join(S(s) for s in b.c) if b.k == 'block' else S(b)
                    out.append(f'case {v}: {inner} break;')
                if rest is not None:
                    out.append(f'default: {S(rest)} break;')
                yield 'if to switch', rep((n.a, n.b, '\n    '.join(out)+'\n    }'))

    # ---- helpers
    calls = {id(n.c[0]) for n in nodes if n.k == 'call'}
    for n in nodes:
        if n.k == 'cond':
            c, x, y = bare(n.c[0]), bare(n.c[1]), bare(n.c[2])
            if c.k == 'bin' and c.op in ('<', '<=', '>', '>=') and S(c.c[1]) == '0':
                v = S(c.c[0])
                pos, neg = (x, y) if c.op[0] == '>' else (y, x)
                if S(pos).replace(' ', '') == v.replace(' ', '') and neg.k == 'un' and neg.op == '-':
                    yield 'abs helper', rep((n.a, n.b, f'abs32_inline({v})'))
            elif c.k == 'bin' and c.op in ('<', '<=', '>', '>='):
                p, q = S(c.c[0]), S(c.c[1])
                if {p, q} == {S(x), S(y)}:
                    less = (c.op[0] == '<') == (S(x) == p)
                    for a, b in ((p, q), (q, p)):
                        yield 'minmax helper', rep((n.a, n.b, f'{"min32" if less else "max32"}({a}, {b})'))
        if n.k == 'call' and n.c[0].k == 'id':
            f, args = S(n.c[0]), n.c[1:]
            if ABS.match(f) and len(args) == 1:
                v = S(args[0])
                if f != 'abs32_inline':
                    yield 'abs helper', rep((n.a, n.b, f'abs32_inline({v})'))
                yield 'abs plain', rep((n.a, n.b, f'(({v}) >= 0 ? ({v}) : -({v}))'))
                yield 'abs plain', rep((n.a, n.b, f'((s32)({v}) >= 0 ? (s32)({v}) : -(s32)({v}))'))
                yield 'abs plain', rep((n.a, n.b, f'(({v}) < 0 ? -({v}) : ({v}))'))
            if f in ('min32', 'max32') and len(args) == 2:
                p, q = S(args[0]), S(args[1])
                op = '<' if f == 'min32' else '>'
                yield 'minmax plain', rep((n.a, n.b, f'(({p}) {op} ({q}) ? ({p}) : ({q}))'))
                yield 'minmax order', rep((n.a, n.b, f'{f}({q}, {p})'))
            if f.startswith(('ashr', 'ashl')) and len(args) == 2:
                op = '>>' if 'shr' in f else '<<'
                yield 'shift plain', rep((n.a, n.b, f'({atom(args[0])} {op} {atom(args[1])})'))
            if f == 'inrange' and len(args) == 3:
                v, lo, hi = map(S, args)
                yield 'inrange plain', rep((n.a, n.b, f'(({v}) >= ({lo}) && ({v}) <= ({hi}))'))
            if len(args) > 1 and f not in HELPERS and f.isupper():
                pass
        if n.k == 'bin' and n.op in ('<<', '>>'):
            for f in (('ashr16', 'ashr32_inline') if n.op == '>>' else ('ashl16', 'ashl32')):
                yield 'shift helper', rep((n.a, n.b, f'{f}({S(n.c[0])}, {S(n.c[1])})'))
            if S(n.c[1]).isdigit():
                yield 'shift as multiply', rep((n.a, n.b, f'{atom(n.c[0])} {"*" if n.op == "<<" else "/"} {1 << int(S(n.c[1]))}'))
        if n.k == 'bin' and n.op in ('*', '/') and S(n.c[1]).isdigit():
            v = int(S(n.c[1]))
            if v > 1 and v & v-1 == 0:
                k = v.bit_length()-1
                yield 'multiply as shift', rep((n.a, n.b, f'({atom(n.c[0])} {"<<" if n.op == "*" else ">>"} {k})'))
                if v == 2 and n.op == '*':
                    yield 'double as sum', rep((n.a, n.b, f'({atom(n.c[0])} + {atom(n.c[0])})'))
        if n.k == 'bin' and n.op in NEG:
            yield 'negated compare', rep((n.a, n.b, f'!({S(n.c[0])} {NEG[n.op]} {S(n.c[1])})'))

    # ---- predicates as values
    for n in nodes:
        if n.k == 'expr' and n.c[0].k == 'assign' and n.c[0].op == '=':
            x, y = n.c[0].c[0], bare(n.c[0].c[1])
            if y.k == 'bin' and y.op in (*NEG, '&&', '||') or y.k == 'un' and y.op == '!':
                ind = indent(n.a)
                yield 'predicate to if', rep((n.a, n.b, f'if ({S(y)}) {S(x)} = 1;\n{ind}else {S(x)} = 0;'))
                yield 'predicate to if', rep((n.a, n.b, f'{S(x)} = 0;\n{ind}if ({S(y)}) {S(x)} = 1;'))
                yield 'predicate to ternary', rep((n.a, n.b, f'{S(x)} = {S(y)} ? 1 : 0;'))
        if n.k == 'if' and len(n.c) == 3:
            arm = [s.c[0] if s.k == 'block' and len(s.c) == 1 else s for s in n.c[1:]]
            if all(s.k == 'expr' and s.c[0].k == 'assign' and s.c[0].op == '=' for s in arm):
                x, y = arm[0].c[0], arm[1].c[0]
                if S(x.c[0]) == S(y.c[0]) and {S(x.c[1]), S(y.c[1])} <= {'0', '1', 'true', 'false', 'TRUE', 'FALSE'}:
                    c = S(n.c[0]) if S(x.c[1]) in ('1', 'true', 'TRUE') else f'!({S(n.c[0])})'
                    yield 'if to predicate', rep((n.a, n.b, f'{S(x.c[0])} = {c};'))
        if n.k == 'if' and len(n.c) == 3 and all(s.k == 'block' and len(s.c) > 1 for s in n.c[1:]):
            p, q = n.c[1].c[0], n.c[2].c[0]
            if S(p).split() == S(q).split() and p.k == 'expr':
                yield 'factor head', rep((n.a, n.a, S(p)+'\n'+indent(n.a)), (p.a, p.b, ''), (q.a, q.b, ''))
        if n.k == 'return' and n.c and bare(n.c[0]).k == 'bin' and bare(n.c[0]).op in (*NEG, '&&', '||'):
            c = S(bare(n.c[0]))
            yield 'return predicate', rep((n.a, n.b, f'if ({c}) return 1;\n{indent(n.a)}return 0;')) if t[:n.a].rstrip()[-1:] in ';{}' else t

    # ---- snapshots and address-taken copies
    named = {v: (ty, star) for v, (ty, star, arr, d, it) in decls.items() if not arr and d in tree.c[:lead]}
    named.update({v: p for v, p in params.items() if v not in named})
    for v, (ty, star) in named.items():
        use = [m.start() for m in re.finditer(r'(?<!\.)(?<!->)\b'+re.escape(v)+r'\b', masked) if m.start() >= top]
        if not use:
            continue
        write = re.compile(r'(?:\+\+|--)\s*'+re.escape(v)+r'\b|(?<!\.)(?<!->)\b'+re.escape(v)+r'\s*(?:\+\+|--|[-+*/%&|^]?=(?!=)|<<=|>>=)')
        for B in nodes:
            if B.k != 'block':
                continue
            first = next((i for i, s in enumerate(B.c) if s.k != 'decl'), len(B.c))
            for i in range(first, len(B.c)):
                s = B.c[i]
                if s.k == 'label':
                    continue
                for end, label in ((s.b, 'snapshot'), (B.c[-1].b, 'snapshot rest')):
                    if label != 'snapshot' and (B.k != 'block' or i == len(B.c)-1):
                        continue
                    inside = [x for x in use if s.a <= x < end]
                    if len(inside) and (len(inside) > 1 or label == 'snapshot') and not write.search(masked[s.a:end]):
                        sep = '' if star else ' '
                        yield label, rep((top, top, f'\n    {ty} {star}{sep if 0 else ""}{fresh};'), (s.a, s.a, f'{fresh} = {v};\n{indent(s.a)}'),
                                         *[(x, x+len(v), fresh) for x in inside])
        if v in decls and not star and len(use) < 14:
            for x in use:                                                # one access through the address
                if re.match(re.escape(v)+r'\s*(?:\+\+|--)', t[x:]) or t[:x].rstrip().endswith('&'):
                    continue
                yield 'address copy', rep((top, top, f'\n    {ty} *{fresh} = &{v};'), (x, x+len(v), f'(*{fresh})'))
