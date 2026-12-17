"""Make a template for tools/choices.py from one body: every local, loop and statement gets the other forms a programmer could have written.

  python tools/autotpl.py UNIT FUNC [COPY.c] > TEMPLATE            then  tools/choices.py UNIT FUNC TEMPLATE --near
  python tools/autotpl.py UNIT FUNC [COPY.c] --run --minutes 4 --jobs 10 --out BEST.c        both in one step

Edits one after the other (tools/bsearch.py) cannot pass a step that makes the score worse; a population over named choices can change the types of two
locals, a scope and an order at once (neige.do_flocons: 4 minutes here, not closed by millions of edits). Choices per
  local         type, scope (top of the function or the innermost block with all uses), inlined, own name per loop, one name with a local that is dead
  loop          for / while, order in the header, first statement before the loop
  statement     order in a run of assignments, x = a+b / x = a; x += b, cast to the type of the local, x += e / x = x+e, if-else / ?:,
                assignment after an if moved into both branches and back
  expression    order of + * & | ^, a < b / b > a, &a[i] / a+i, i++ / ++i
Meaning is not checked: only the bytes decide, and bodies that read unset locals are refused by choices.py.
"""
import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bsearch_edits import bounds  # noqa: E402
from bsearch_ops import FLIP, N, Parser, strip_comments  # noqa: E402

OTHER = {'s16': ('s32', 'u16'), 's32': ('s16', 'u32'), 'u16': ('s16', 'u32', 's32'), 'u32': ('s32', 'u16'), 'u8': ('s8', 's16', 's32'), 's8': ('u8', 's16', 's32')}
FEW = {'s16': ('s32',), 's32': ('s16',), 'u16': ('s16',), 'u32': ('s32',), 'u8': ('s16',), 's8': ('s16',)}
NARROW = ('s16', 'u16', 'u8', 's8')
PLAIN = ('id', 'num', 'paren', 'index', 'call', 'field', 'post')


class Auto:
    def __init__(self, body, full=False):
        self.full, self.types = full, OTHER if full else FEW
        self.t = strip_comments(body)
        if re.search(r'(?m)^\s*#', self.t):
            raise SystemExit('preprocessor lines in the body')
        self.tree = Parser(self.t).block()
        self.n, self.memo, self.rename, self.drop = 0, {}, {}, {}
        self.survey()

    def S(self, n):
        return re.sub(r'\s+', ' ', self.t[n.a:n.b])

    def gene(self, *alts, name=None):
        """{|name: a ~~ b|}; equal texts count once."""
        alts = list(dict.fromkeys(alts))
        if len(alts) == 1:
            return alts[0]
        if name is None:
            self.n += 1
            name = f'g{self.n}'
        return '{|'+name+': '+'~~'.join(alts)+'|}'

    # ---- locals
    def survey(self):
        self.blocks, self.decls, seen = [], {}, {}

        def visit(n, chain):
            if n.k == 'block':
                chain = [*chain, n]
                self.blocks.append(n)
            if n.k == 'decl' and n.c:
                for it in n.c:
                    seen[it.op[0]] = seen.get(it.op[0], 0)+1
                    self.decls.setdefault(it.op[0], (n, it, chain))
            for x in n.c:
                visit(x, [*chain, None] if n.k == 'switch' and x.k == 'block' else chain)
        visit(self.tree, [])
        switch = {id(x) for n in self.tree.walk() if n.k == 'switch' for x in n.c if x.k == 'block'}
        uses = {v: [] for v in self.decls}
        for n in self.tree.walk():
            if n.k == 'id' and n.op in uses:
                uses[n.op].append(n)
        loops = [n for n in self.tree.walk() if n.k in ('for', 'while', 'do')]
        self.place = {}                                                  # block -> [declaration line]
        inner = {}
        self.loops_of, scalar, span = {}, {}, {}
        for v, (d, it, chain) in self.decls.items():
            ty, (_, stars, array) = re.sub(r'\s+', ' ', d.op), it.op
            fixed = seen[v] > 1 or array or re.search(r'\b(static|const)\b', ty) or any(x.k == 'init' for x in it.c)
            home = next(b for b in reversed(chain) if b is not None)
            if fixed or not uses[v]:
                self.drop[v] = 'fixed'
                continue
            a, b = min(n.a for n in uses[v]), max(n.b for n in uses[v])
            if it.c:
                a = min(a, it.a)
            deep = min((x for x in self.blocks if x.a <= a and b <= x.b and id(x) not in switch), key=lambda x: x.b-x.a)
            inner[v] = list({id(x): x for x in (home, self.tree, deep)}.values())
            if not stars and ty in OTHER:
                scalar[v] = ty
            around = [l for l in loops if l.c[-1].a <= a and b <= l.c[-1].b]
            # alive through a whole loop that contains a use but not all of them
            for l in loops:
                if l not in around and any(l.a <= n.a < l.b for n in uses[v]):
                    a, b = min(a, l.a), max(b, l.b)
            span[v] = a, b, ty+stars, id(around[-1]) if around else 0
        # one name for two locals whose uses do not overlap
        order, roles, count = sorted(span, key=lambda v: span[v][0]), {}, {}
        for i, v in enumerate(order):
            for w in order[i+1:]:
                if span[v][2:] == span[w][2:] and span[v][1] <= span[w][0] and roles.get(v) != 'gone' and w not in roles and len(roles) < 24:
                    roles[w], roles[v] = 'gone', 'kept'
                    self.rename[w] = v
        # a loop counter of its own
        self.own = {}
        for l in loops:
            if l.k != 'for' or l.c[0].k == 'none':
                continue
            first = l.c[0]
            while first.k == 'bin' and first.op == ',':
                first = first.c[-1]
            if first.k == 'assign' and first.op == '=' and first.c[0].k == 'id' and (v := first.c[0].op) in scalar and v not in roles:
                mine = [n for n in uses[v] if l.a <= n.a < l.b]
                if len(mine) < len(uses[v]) and not any(x.a < l.a and l.b <= x.b for x, *_ in self.own.values() if x is not l):
                    k = len(self.own)
                    self.own[k] = l, v, f'{v}_{k+2}'
        # used once or twice after one plain assignment: the expression itself
        self.inline = {}
        stmts = [s for b in self.blocks for s in b.c if s.k == 'expr']
        for v in inner:
            d, it, _ = self.decls[v]
            sets = [s for s in stmts if s.c[0].k == 'assign' and s.c[0].c[0].k == 'id' and s.c[0].c[0].op == v]
            src = sets[0].c[0].c[1] if len(sets) == 1 and not it.c and sets[0].c[0].op == '=' else it.c[0] if it.c and not sets else None
            if src is None or any(n.k in ('call', 'post', 'assign') or n.k == 'un' and n.op in ('++', '--') for n in src.walk()):
                continue
            others = [n for n in uses[v] if not sets or n is not sets[0].c[0].c[0]]
            bad = {id(x) for n in self.tree.walk() if n.k in ('post', 'assign') or n.k == 'un' and n.op in ('++', '--', '&') for x in n.c[:1]}
            if others and len(others) <= 3 and src.b-src.a <= 60 and not any(id(n) in bad for n in others) and v not in roles:
                self.inline[v] = src
        for v, where in inner.items():
            d, it, _ = self.decls[v]
            ty = re.sub(r'\s+', ' ', d.op)
            line = (self.gene(ty, *self.types[ty], name='t_'+self.pair(v, ty)) if v in scalar else ty)+' '+it.op[1]+v+';'
            for i, b in enumerate(where):
                x = line
                if len(where) > 1:
                    x = '{|p_'+self.pair(v, len(where))+': '+'~~'.join(line if j == i else '' for j in range(len(where)))+'|}'
                if v in self.inline:
                    x = '{|in_'+v+': '+x+'~~|}'
                if v in self.rename:
                    x = '{|as_'+v+': '+x+'~~|}'
                self.place.setdefault(id(b), []).append(x)
        for k, (l, v, name) in self.own.items():
            ty = re.sub(r'\s+', ' ', self.decls[v][0].op)
            self.place.setdefault(id(self.tree), []).append('{|own_'+str(k)+': ~~'+self.gene(ty, *self.types[ty], name='t_'+self.pair(v, ty))+' '+name+';|}')

    def pair(self, v, kind):
        """x and y, width and height and so on have one type and one place in every program: one choice for both"""
        if self.full:
            return v
        key = re.sub(r'(?<![a-z])(x|y|w|h|width|height|row|column|col)(?![a-z])', '0', v), kind
        if key[0] == v:
            return v
        name = key[0]+('' if isinstance(kind, str) else str(kind))
        return re.sub(r'\W', '_', name+(kind if isinstance(kind, str) else ''))

    def left(self, n):
        return self.local(n) if n.k == 'id' and n.op in self.decls else self.E(n)

    def local(self, n):
        v = n.op
        for k, (l, w, name) in self.own.items():
            if w == v and l.a <= n.a < l.b:
                return self.gene(v, name, name=f'own_{k}')
        if v in self.rename:
            return self.gene(v, self.rename[v], name='as_'+v)
        return v

    # ---- expressions
    def E(self, n):
        if id(n) not in self.memo:
            self.memo[id(n)] = self.express(n)
        return self.memo[id(n)]

    def par(self, n):
        return self.E(n) if n.k in PLAIN else f'({self.E(n)})'

    def calls(self, n):
        return any(x.k in ('call', 'post', 'assign') or x.k == 'un' and x.op in ('++', '--') for x in n.walk())

    def chain(self, n):
        """[(sign, term)] of a sum"""
        if n.k == 'bin' and n.op in '+-' and len(n.op) == 1:
            return [*self.chain(n.c[0]), (n.op, n.c[1])]
        return [('+', n)]

    def sum(self, terms):
        return ''.join((f' {s} ' if i else '')+(self.par(x) if x.k in ('bin', 'cond', 'assign') and not (x.k == 'bin' and x.op in '*/%') else self.E(x))
                       for i, (s, x) in enumerate(terms))

    def sums(self, n):
        """Orders of a sum that begin with a positive term"""
        terms = self.chain(n)
        out = [terms]
        if len(terms) <= 4 and not any(self.calls(x) for _, x in terms):
            for i in range(len(terms)):
                for j in range(len(terms)):
                    if i != j:
                        q = terms[:]
                        q.insert(j, q.pop(i))
                        if q[0][0] == '+' and [(s, id(x)) for s, x in q] not in [[(s, id(x)) for s, x in o] for o in out]:
                            out.append(q)
        return out[:6]

    def express(self, n):
        k, op = n.k, n.op
        if k == 'id':
            if op in self.inline:
                return self.gene(op, self.par(self.inline[op]), name='in_'+op)
            return self.local(n) if op in self.decls else op
        if k == 'bin' and op in ('+', '-'):
            return self.gene(*[self.sum(q) for q in self.sums(n)])
        if self.full and k == 'bin' and op in ('*', '&', '|', '^', '==', '!=', '<', '>', '<=', '>=') and not self.calls(n):
            a, b = n.c
            if op not in FLIP or b.k != 'num' and not (b.k == 'un' and b.c[0].k == 'num'):
                back = FLIP.get(op, op)
                if not (b.k == 'num' and op == '*'):
                    return self.gene(f'{self.E(a)} {op} {self.E(b)}', f'{self.side(b, op)} {back} {self.side(a, op)}')
        if k == 'un' and op == '&' and n.c[0].k == 'index':
            a, i = n.c[0].c
            return self.gene('&'+self.E(n.c[0]), f'{self.par(a)} + {self.par(i)}') if a.k in ('id', 'field') else self.copy(n)
        return self.copy(n)

    def side(self, n, op):
        return self.par(n) if n.k in ('bin', 'cond', 'assign') else self.E(n)

    def copy(self, n):
        out, at = '', n.a
        for c in sorted(n.c, key=lambda c: c.a):
            out += self.t[at:c.a]+self.E(c)
            at = c.b
        return re.sub(r'\s+', ' ', out+self.t[at:n.b]) if n.k != 'str' else self.t[n.a:n.b]

    # ---- statements
    def step(self, e):
        """A step or an assignment whose value is not used"""
        if e.k == 'bin' and e.op == ',' and not any(x.k == 'call' for x in e.walk()):
            a, b = self.step(e.c[0]), self.step(e.c[1])
            return self.gene(f'{a}, {b}', f'{b}, {a}')
        if e.k == 'post' or e.k == 'un' and e.op in ('++', '--'):
            x = self.E(e.c[0])
            return self.gene(*([x+e.op, e.op+x] if e.k == 'post' else [e.op+x, x+e.op]))
        if e.k == 'assign':
            a, b = e.c
            x = self.left(a)
            if e.op in ('+=', '-=') and a.k == 'id':
                alts = [f'{x} {e.op} {self.E(b)}', *([f'{x} = {x} {e.op[0]} {self.par(b)}'] if self.full else [])]
                return self.gene(*alts, *([f'{x} = {self.par(b)} + {x}'] if self.full and e.op == '+=' else []))
            if e.op != '=':
                return f'{x} {e.op} {self.E(b)}'
            out = [f'{x} = {self.E(b)}']
            ty = re.sub(r'\s+', ' ', self.decls[a.op][0].op) if a.k == 'id' and a.op in self.decls and not self.decls[a.op][1].op[1] else ''
            if ty in OTHER and b.k == 'bin' and b.op != ',':
                out.append(f'{x} = ({ty if ty in NARROW else "s16"})({self.E(b)})')
            return self.gene(*out)
        return self.E(e)

    def simple(self, s):
        """An assignment that may change its place in a run"""
        return s.k == 'expr' and s.c[0].k == 'assign' and not any(self.calls(x) for x in s.c[0].c)

    def assignment(self, s):
        e = s.c[0]
        a, b = e.c if e.k == 'assign' else (None, None)
        out = self.step(e)+';'
        if a is not None and a.k == 'id' and a.op in self.decls:
            x = self.left(a)
            if e.op == '=' and b.k == 'bin' and b.op in ('+', '-') and not self.calls(b) and not any(n.k == 'id' and n.op == a.op for n in b.walk()):
                terms = self.chain(b)
                if len(terms) <= 4:
                    alts = [out, f'{x} = {self.sum(terms[:-1])}; {x} {terms[-1][0]}= {self.E(terms[-1][1])};']
                    if len(terms) > 2:
                        alts.append(f'{x} = {self.E(terms[0][1])};'+''.join(f' {x} {s}= {self.E(y)};' for s, y in terms[1:]))
                    if terms[-1][0] == '+':
                        alts.append(f'{x} = {self.E(terms[-1][1])}; {x} += {self.sum(terms[:-1])};')
                    if s.op:                                             # as written in this body: the last s.op terms in steps of their own
                        alts.insert(0, f'{x} = {self.sum(terms[:-s.op])};'+''.join(f' {x} {o}= {self.E(y)};' for o, y in terms[-s.op:]))
                    alts += self.address(a, x, terms)
                    out = self.gene(*alts)
            if a.op in self.inline and e.op == '=':
                out = '{|in_'+a.op+': '+out+'~~|}'
        return out

    def address(self, a, x, terms):
        """A byte pointer computed as u32: wcc386 then adds into a new register (lea r,[a+b]), which the pointer sum never does"""
        ty, (_, stars, array) = self.decls[a.op][0].op.strip(), self.decls[a.op][1].op
        if (ty, stars, bool(array)) != ('u8', '*', False) or len(terms) > 4 or any(q != '+' for q, _ in terms):
            return []
        base = next((i for i, (_, y) in enumerate(terms) if y.k == 'id' and (y.op.lower().count('buffer') or self.decls.get(y.op, (0, 0))[1] and self.decls[y.op][1].op[1])), None)
        if base is None:
            return []
        s = [self.par(y) if y.k in ('cond', 'assign') else self.E(y) for _, y in terms]
        s[base] = '(u32)'+s[base]
        rest = s[:base]+s[base+1:]
        out = [f'{x} = (u8 *)({" + ".join(s)});', f'{x} = (u8 *)({" + ".join([s[base], *rest])});', f'{x} = (u8 *)({" + ".join([*rest, s[base]])});']
        if len(s) > 2:
            out.append(f'{x} = (u8 *)({rest[-1]} + ({" + ".join([s[base], *rest[:-1]])}));')
        return list(dict.fromkeys(out))

    def target(self, s):
        """(left side, right side) of a branch that is one assignment"""
        if s.k == 'block' and len(s.c) == 1:
            s = s.c[0]
        return s.c[0].c if s.k == 'expr' and s.c[0].k == 'assign' and s.c[0].op == '=' else None

    def choice(self, s):
        x, y = (self.target(q) for q in s.c[1:3])
        return x and y and self.S(x[0]) == self.S(y[0]) and not self.calls(x[0])

    def branch(self, s, pad, extra=''):
        if s.k == 'block':
            return self.block(s, pad, extra)
        return '{\n'+self.statement(s, pad+'    ')+(f'\n{pad}    {extra}' if extra else '')+f'\n{pad}}}'

    def statement(self, s, pad, extra=''):
        k = s.k
        if k == 'block':
            return pad+self.block(s, pad)
        if k == 'expr':
            return pad+self.assignment(s)
        if k == 'if':
            c, a = s.c[0], s.c[1]
            b = s.c[2] if len(s.c) > 2 else None
            if b is not None and not extra:
                x, y = self.target(a), self.target(b)
                if self.choice(s):
                    l, p, q, t = self.E(x[0]), self.E(x[1]), self.E(y[1]), self.E(c)
                    alts = [f'if ({t}) {l} = {p}; else {l} = {q};', f'{l} = ({t}) ? {p} : {q};']
                    if not self.calls(y[1]):
                        alts.append(f'{l} = {q}; if ({t}) {l} = {p};')
                    return pad+self.gene(*alts)
            out = f'{pad}if ({self.E(c)}) {self.branch(a, pad, extra)}'
            if b is not None:
                out += ' else '+(self.statement(b, pad, extra).lstrip() if b.k == 'if' and (not extra or len(b.c) > 2) else self.branch(b, pad, extra))
            return out
        if k == 'for':
            i, c, e, body = s.c
            jump = any(n.k == 'continue' for n in body.walk())
            head = self.step(i) if i.k != 'none' else ''
            test, after = self.E(c) if c.k != 'none' else '', self.step(e) if e.k != 'none' else ''
            alts = [f'for ({head}; {test}; {after}) {{']
            tail = ['}']
            if head:
                if i.k == 'bin' and i.op == ',':
                    alts.append(f'{self.step(i.c[0])}; for ({self.step(i.c[1])}; {test}; {after}) {{')
                    tail.append('}')
                alts.append(f'{head}; for (; {test}; {after}) {{')
                tail.append('}')
            if after and not jump:
                alts.append(f'{head+"; " if head else ""}while ({test or 1}) {{')
                tail.append(f'    {after};\n{pad}}}')
            self.n += 1
            name, inner = f'loop{self.n}', self.block(body if body.k == 'block' else N('block', '', body.a, body.b, [body]), pad)
            return f'{pad}{self.same(name, alts)}{inner[1:-1].rstrip(" ")}{pad}{self.same(name, tail)}'
        if k in ('while', 'switch'):
            return f'{pad}{k} ({self.E(s.c[0])}) {self.branch(s.c[1], pad)}'
        if k == 'do':
            return f'{pad}do {self.branch(s.c[1], pad)} while ({self.E(s.c[0])});'
        if k == 'return' and s.c:
            return f'{pad}return {self.E(s.c[0])};'
        return pad+self.t[s.a:s.b]

    def same(self, name, alts):
        return alts[0] if len(alts) == 1 else '{|'+name+': '+'~~'.join(alts)+'|}'

    def block(self, n, pad, extra=''):
        deep, out, run = pad+'    ', [], []
        lines = list(self.place.get(id(n), []))
        items = []
        for s in n.c:
            if s.k != 'decl':
                items.append(s)
                continue
            if not s.c:
                lines.append(self.t[s.a:s.b])
            for it in s.c:
                v = it.op[0]
                if self.drop.get(v) == 'fixed':
                    lines.append(re.sub(r'\s+', ' ', s.op+' '+self.t[it.a:it.b])+';')
                elif it.c:                                               # the initialiser as an assignment
                    items.append(N('expr', '', it.a, it.b, [N('assign', '=', it.a, it.b, [N('id', v, it.a, it.a), it.c[0]])]))
        if n is self.tree:
            out += [deep+x for x in lines]
            if any('=' in re.sub(r'\{\|.*?\|\}', '', x) for x in lines):
                out = [deep+f'<< b{n.a}', *out, deep+'>>']
        elif lines:
            out += [deep+f'<< b{n.a}', *[deep+x for x in lines], deep+'>>']

        items = self.fold(items)

        def flush():
            if len(run) > 1:
                self.n += 1
                out.extend([f'{deep}<<; s{self.n}', *run, deep+'>>'])
            else:
                out.extend(run)
            run.clear()
        i = 0
        while i < len(items):
            s = items[i]
            after = items[i+1] if i+1 < len(items) else None
            if s.k == 'if' and len(s.c) > 2 and after is not None and self.simple(after) and s.b-s.a < 900 and not self.choice(s):
                flush()                                                  # the statement after the branches, or in each of them
                self.n += 1
                name, x = f'd{self.n}', self.assignment(after)
                out.append(self.statement(s, deep, '{|'+name+': ~~'+x+'|}'))
                out.append(deep+'{|'+name+': '+x+'~~|}')
                i += 2
                continue
            if self.simple(s):
                run.append(deep+self.assignment(s))
            else:
                flush()
                out.append(self.statement(s, deep))
            i += 1
        flush()
        if extra:
            out.append(deep+extra)
        return '{\n'+'\n'.join(out)+f'\n{pad}}}'

    def fold(self, items):
        """x = a; x += b; as one statement whose first form is the one in steps"""
        out = []
        for s in items:
            p = out[-1] if out else None
            if p is not None and self.simple(p) and self.simple(s) and s.c[0].op in ('+=', '-=') and p.c[0].op == '=' and s.c[0].c[0].k == 'id' \
                    and p.c[0].c[0].k == 'id' and p.c[0].c[0].op == s.c[0].c[0].op and s.c[0].c[0].op in self.decls and len(self.chain(p.c[0].c[1])) < 4 \
                    and not any(n.k == 'id' and n.op == s.c[0].c[0].op for e in (p, s) for n in e.c[0].c[1].walk()):
                x, e = p.c[0].c
                total = N('bin', s.c[0].op[0], e.a, s.b, [e, s.c[0].c[1]])
                out[-1] = N('expr', (p.op or 0)+1, p.a, s.b, [N('assign', '=', p.a, s.b, [x, total])])
            else:
                out.append(s)
        return out

    def template(self):
        return self.block(self.tree, '')


def body_of(text, func):
    text = text.replace('\r\n', '\n')
    a, b = bounds(text, func)
    return text[a:b]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('unit')
    ap.add_argument('function')
    ap.add_argument('copy', type=Path, nargs='?')
    ap.add_argument('--run', action='store_true')
    ap.add_argument('--minutes', type=float, default=4)
    ap.add_argument('--jobs', type=int, default=8)
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--rounds', type=int, default=1, help='with --run: make the template again from the best body, this many times at most')
    ap.add_argument('--full', action='store_true', help='unsigned types, every local on its own, operand order of every expression')
    ap.add_argument('--near', type=float, default=1, help='1: start close to the body; .6: versions that keep about 60 %% of its choices, to leave a dead end')
    ap.add_argument('--out', type=Path)
    a = ap.parse_args()
    import bsearch as B
    import choices as C
    from common import ROOT
    src = a.copy or ROOT/B.unit_entry(a.unit)['source']
    body = body_of(src.read_bytes().decode('latin1'), a.function)
    if not a.run:
        sys.stdout.write(Auto(body, a.full).template()+'\n')
        return
    u, last = B.Unit(a.unit, src, a.function), None
    for r in range(a.rounds):
        tpl = C.Template(Auto(body, a.full).template())
        plain = {k: 0 for k in tpl.keys}
        first = plain, tpl.express(plain)[0]
        top = C.search(u, tpl, a.minutes/a.rounds, a.jobs, a.seed+r, first=first if a.near >= 1 else None, near=a.near)
        score, dist, g, best, _ = top[0]
        print(f'{a.unit}.{a.function} round {r+1}: best {score} distance {dist}, {len(tpl.keys)} choices, {top.versions} versions, {len(top)} objects', flush=True)
        if last is None or score < last:
            last, body = score, best
            if a.out:
                a.out.parent.mkdir(parents=True, exist_ok=True)
                a.out.write_bytes(u.full(best).encode('latin1'))
        if not last:
            break


if __name__ == '__main__':
    from common import background
    background()
    main()
