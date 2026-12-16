"""Locals that some path through a function body reads before setting them (definite assignment, as in Java).

  python tools/bsearch_valid.py UNIT FUNC [COPY.c]

The search moves statements, splits initialisers and reads locals through pointers, and a body that reads an unset local can imitate the
registers of DOS. Workers then analysed such bodies (r4a, r5a, r5b and r6b each rejected some). invalid() compares with the body in src, so a
path that cannot happen and that the reference has too is not reported. Locals the original itself reads unset are listed with their DOS
addresses in config/original_bugs.json and allowed in that function only. A label reached by goto counts as setting everything.
"""
import json
import re
import sys
from functools import lru_cache
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bsearch_ops import Parser  # noqa: E402
from common import ROOT  # noqa: E402


class Flow:
    def __init__(self, body):
        self.tree = Parser(body).block()
        nodes = list(self.tree.walk())
        self.names = {i.op[0] for n in nodes if n.k == 'decl' for i in n.c if i.k == 'item' and not i.op[2]}
        self.names -= {m[1] for m in re.finditer(r'(?<![\w.>])(\w+)\s*\.\s*[A-Za-z_]', body)}                # structures
        self.alias = self.aliases(body, nodes)
        self.bad, self.breaks, self.conts, self.cases = set(), [], [], []

    @staticmethod
    def bare(n):
        while n.k in ('paren', 'cast'):
            n = n.c[0]
        return n

    def aliases(self, body, nodes):
        """Pointers that only ever hold the address of one local and are only dereferenced."""
        to = {}
        for n in nodes:
            p = v = None
            if n.k == 'item' and n.op[1] == '*' and n.c:
                p, v = n.op[0], n.c[0]
            elif n.k == 'assign' and n.op == '=' and self.bare(n.c[0]).k == 'id':
                p, v = self.bare(n.c[0]).op, n.c[1]
            if p:
                v = self.bare(v)
                x = self.bare(v.c[0]) if v.k == 'un' and v.op == '&' else None
                to.setdefault(p, set()).add(x.op if x is not None and x.k == 'id' else None)
        return {p: t for p, s in to.items() if len(s) == 1 for t in s if t in self.names and p in self.names
                and len(re.findall(r'\*\s*\(?\s*'+p+r'\b', body)) >= len(re.findall(r'(?<![\w.])'+p+r'\b', body))-1}

    def target(self, n):
        """The local a place expression names, also through an alias."""
        n = self.bare(n)
        if n.k == 'id' and n.op in self.names:
            return n.op
        if n.k == 'un' and n.op == '*' and self.bare(n.c[0]).k == 'id':
            return self.alias.get(self.bare(n.c[0]).op)

    @staticmethod
    def join(*states):
        live = [s for s in states if s is not None]
        return frozenset.intersection(*live) if live else None

    def read(self, name, s):
        if name not in s:
            self.bad.add(name)

    def e(self, n, s):
        if s is None or n.k in ('num', 'str', 'none', 'init'):
            return s
        t = self.target(n)
        if t:
            self.read(t, s)
            return s
        if n.k == 'id':
            return s
        if n.k == 'assign':
            t = self.target(n.c[0])
            if not t:
                return self.e(n.c[0], self.e(n.c[1], s))
            if n.op != '=':
                self.read(t, s)
            v = self.bare(n.c[1])
            if t in self.alias and v.k == 'un' and v.op == '&':
                return s | {t}
            return self.e(n.c[1], s) | {t}
        if n.k == 'un' and n.op == '&':
            t = self.target(n.c[0])
            return s | {t} if t else self.e(n.c[0], s)
        if n.k == 'bin' and n.op in ('&&', '||'):
            s = self.e(n.c[0], s)
            self.e(n.c[1], s)
            return s
        if n.k == 'cond':
            s = self.e(n.c[0], s)
            return self.join(self.e(n.c[1], s), self.e(n.c[2], s))
        if n.k == 'call':
            for c in n.c if self.target(n.c[0]) else n.c[1:]:
                s = self.e(c, s)
            return s
        for c in n.c:
            s = self.e(c, s)
        return s

    def test(self, n, s):
        """(state when true, state when false)."""
        b = self.bare(n)
        if b.k == 'num' and re.fullmatch(r'\d+', b.op):
            return (s, None) if int(b.op) else (None, s)
        if b.k == 'bin' and b.op in ('&&', '||'):
            t, f = self.test(b.c[0], s)
            if b.op == '&&':
                t2, f2 = self.test(b.c[1], t)
                return t2, self.join(f, f2)
            t2, f2 = self.test(b.c[1], f)
            return self.join(t, t2), f2
        if b.k == 'un' and b.op == '!':
            return self.test(b.c[0], s)[::-1]
        s = self.e(n, s)
        return s, s

    def s(self, n, s):
        k = n.k
        if k == 'block':
            start, own = s, set()
            for c in n.c:
                if c.k == 'decl':
                    own |= {i.op[0] for i in c.c if i.k == 'item'}
                s = self.s(c, s)
            if s is not None and start is not None:
                s = (s-own) | (start & own)
            return s
        if k == 'label':
            t = self.case(n)
            return frozenset(self.names) if not t else self.join(s, self.cases[-1]) if self.cases else s
        if s is None and not any(x.k == 'label' for x in n.walk()):
            return None
        if k == 'decl':
            for i in n.c:
                if i.k != 'item' or i.op[0] not in self.names:
                    continue
                v = self.bare(i.c[0]) if i.c else None
                if v is not None and not (i.op[0] in self.alias and v.k == 'un' and v.op == '&'):
                    s = self.e(i.c[0], s)
                s = s | {i.op[0]} if i.c else s-{i.op[0]}
            return s
        if k == 'expr':
            return self.e(n.c[0], s)
        if k == 'return':
            for c in n.c:
                self.e(c, s)
            return None
        if k == 'if':
            t, f = self.test(n.c[0], s)
            return self.join(self.s(n.c[1], t), self.s(n.c[2], f) if len(n.c) > 2 else f)
        if k in ('break', 'continue'):
            stack = self.breaks if k == 'break' else self.conts
            if stack:
                stack[-1].append(s)
            return None
        if k == 'goto':
            return None
        if k in ('while', 'for', 'do'):
            self.breaks.append([])
            self.conts.append([])
            cases, self.cases = self.cases, []
            if k == 'for':
                s = self.e(n.c[0], s)
            if k == 'do':
                s = self.join(self.s(n.c[1], s), *self.conts[-1])
                out = self.test(n.c[0], s)[1] if s is not None else None
            else:
                cond = n.c[0] if k == 'while' else n.c[1]
                t, out = (s, None) if cond.k == 'none' else self.test(cond, s)
                end = self.join(self.s(n.c[-1], t), *self.conts[-1])
                if k == 'for' and end is not None:
                    self.e(n.c[2], end)
            self.cases = cases
            self.conts.pop()
            return self.join(out, *self.breaks.pop())
        if k == 'switch':
            s = self.e(n.c[0], s)
            self.breaks.append([])
            self.cases.append(s)
            end = self.s(n.c[1], None)
            self.cases.pop()
            default = any(x.k == 'label' and self.case(x) == 'default' for x in n.c[1].walk())
            return self.join(end, *self.breaks.pop(), *(() if default else (s,)))
        return s

    def case(self, n):
        text = self.text[n.a:n.b]
        return 'default' if text.startswith('default') else 'case' if re.match(r'case\b', text) else None

    def run(self, body):
        self.text = body
        self.s(self.tree, frozenset())
        return self.bad


@lru_cache(20000)
def unset_reads(body):
    """Names of scalar locals that may be read before they are set; empty when the body cannot be parsed."""
    try:
        return frozenset(Flow(body).run(body))
    except (ValueError, IndexError, RecursionError):
        return frozenset()


def approved(unit, func):
    """Locals the original itself reads unset, proven from the DOS code (config/original_bugs.json)."""
    e = json.loads((ROOT/'config/original_bugs.json').read_text('utf-8'))['functions'].get(f'{unit}.{func}', {})
    return frozenset(e['locals'] if e.get('kind') == 'unset' else ())


def invalid(body, reference=''):
    """`reference`: an accepted body, or the set of names that may stay unset."""
    return unset_reads(body)-(reference if isinstance(reference, frozenset) else unset_reads(reference) if reference else frozenset())


if __name__ == '__main__':
    from bsearch import unit_entry
    from bsearch_edits import bounds
    src = (ROOT/unit_entry(sys.argv[1])['source']).read_text('latin1')
    ref = src[slice(*bounds(src, sys.argv[2]))]
    t = Path(sys.argv[3]).read_text('latin1') if len(sys.argv) > 3 else src
    print('src', sorted(unset_reads(ref)), 'copy', sorted(invalid(t[slice(*bounds(t, sys.argv[2]))], unset_reads(ref) | approved(*sys.argv[1:3]))))
