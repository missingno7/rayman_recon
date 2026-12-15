"""Realign the local/parameter entities of the semantic registries with the current function bodies.

  python tools/semalign.py            # every unit registry, only functions whose locals drifted
  python tools/semalign.py UNIT...

Accepted matching work adds, drops, reorders or retypes compiler-steering locals. The registries list every local in
declaration order, so `semantics.py check` then reports coverage/declaration drift. This keeps the reviewed entity of
every local that still exists, drops entities of locals that are gone and adds an entity (evidence level STRONG, observed
uses only, no invented meaning) for each new one. Run `semantics.py refresh` and `semantics.py check` afterwards.
"""
import copy, json, sys
from pathlib import Path
import semantics as S
from pycparser import c_ast as ca


def uses(func, name):
    """The statements of the function that mention the identifier, controls reduced to their header."""
    out = []

    def has(n):
        class V(ca.NodeVisitor):
            hit = False
            def visit_ID(self, i): self.hit |= i.name == name
            def visit_StructRef(self, s): self.visit(s.name)
            def visit_Decl(self, d):
                self.hit |= d.name == name
                self.generic_visit(d)
        v = V(); v.visit(n); return v.hit

    def add(text):
        if text not in out: out.append(text)

    def walk(n):
        if n is None: return
        if isinstance(n, ca.Compound):
            for s in n.block_items or []: walk(s)
        elif isinstance(n, ca.If):
            if has(n.cond): add('if (' + S.GEN.visit(n.cond) + ')')
            walk(n.iftrue); walk(n.iffalse)
        elif isinstance(n, (ca.While, ca.DoWhile)):
            if has(n.cond): add('while (' + S.GEN.visit(n.cond) + ')')
            walk(n.stmt)
        elif isinstance(n, ca.For):
            head = [x for x in (n.init, n.cond, n.next) if x is not None]
            if any(map(has, head)): add('for (' + '; '.join(S.GEN.visit(x) if x is not None else '' for x in (n.init, n.cond, n.next)) + ')')
            walk(n.stmt)
        elif isinstance(n, ca.Switch):
            if has(n.cond): add('switch (' + S.GEN.visit(n.cond) + ')')
            walk(n.stmt)
        elif isinstance(n, (ca.Case, ca.Default)):
            for s in n.stmts or []: walk(s)
        elif isinstance(n, ca.Label): walk(n.stmt)
        elif has(n): add(S.GEN.visit(n) + ';')
    walk(func.body)
    return out[:8]


def align(reg, shared):
    base = S.DEFAULT_SOURCE.resolve() if isinstance(S.DEFAULT_SOURCE, Path) else Path(S.DEFAULT_SOURCE).resolve()
    ents = reg['entities']; every = list(ents) + list(shared)
    tree = S.parse_source(base, reg['scope'])
    names = tuple(sorted(S.typedef_names(tree)))
    funcs = S.function_declarations(tree); changed = []
    for fn, f in funcs.items():
        old = [e for e in ents if e['kind'] == 'local' and e['function'] == fn]
        rows = [(role, S.reverse_names(d.name, every, fn), S.reverse_names(S.canonical_type(d), every, fn), d) for role, d in S.local_declarations(f)]
        same = len(old) == len(rows) and all(r[0] == e['role'] and r[1] == e['current_name'] and S.declarations_equal(r[2], e['declarator'], names) for r, e in zip(rows, old))
        if same: continue
        taken = {e['id'] for e in every}; left = list(old); new = []
        owner = next((e for e in ents if e['kind'] == 'function' and (e.get('proposed_name') or e['current_name']) == fn), None)
        for n, (role, name, decl, d) in enumerate(rows, 1):
            e = next((x for x in left if x['current_name'] == name and x['role'] == role and S.declarations_equal(decl, x['declarator'], names)), None) \
                or next((x for x in left if x['current_name'] == name and x['role'] == role), None)
            if e is not None: left.remove(e)
            fresh = e is None
            if fresh:
                k = 1
                while f'local:{fn}:{name}:{k}' in taken: k += 1
                taken.add(f'local:{fn}:{name}:{k}')
                e = {'id': f'local:{fn}:{name}:{k}', 'kind': 'local', 'current_name': name, 'proposed_name': None}
            if fresh or not S.declarations_equal(decl, e['declarator'], names):
                u = uses(f, d.name)
                e.update({'c_type': S.type_text(decl), 'declarator': decl,
                          'meaning': f'Observed local in {fn}: ' + '; '.join(x.rstrip(';') for x in u),
                          'unit': 'see owning function computation / declared representation',
                          'value_domain': {'limitation': 'Observed operations only; no declaration-capacity or universal runtime-range proof.', 'observed_uses': u},
                          'evidence_level': 'STRONG',
                          'evidence': [{'kind': 'declaration_and_use', 'artifact': 'src/' + reg['scope']['source'].split('/')[-1], 'function': fn, 'ordinal': n, 'uses': u}],
                          'port_notes': e.get('port_notes') or ['Keep the declared narrowing/signedness and arithmetic in the function contract.'],
                          'function': fn, 'role': role, 'source_file': 'src/' + reg['scope']['source'].split('/')[-1],
                          'signedness': S.type_signedness(decl),
                          'name_provenance': e.get('name_provenance') or 'Invented during matching; not historical'})
            e['declaration_ordinal'] = n
            new.append(e)
        at = min([ents.index(e) for e in old] or [ents.index(owner) + 1])
        for e in old: ents.remove(e)
        ents[at:at] = new
        changed.append((fn, [e['current_name'] for e in left], [e['current_name'] for e in new if e not in old]))
    return changed


def main(argv):
    folder = S.ROOT / 'docs/semantics'
    regs = {p: S.load(p) for p in sorted(folder.glob('*.json'))}
    shared = [e for r in regs.values() for e in r['entities'] if e['kind'] != 'local']
    for p, r in regs.items():
        if r['scope']['kind'] != 'unit' or (argv and p.stem not in argv): continue
        ch = align(r, shared)
        if ch:
            p.write_text(json.dumps(r, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
            for fn, gone, came in ch: print(f'{p.stem}.{fn}: dropped {gone or "-"} added {came or "-"}')


if __name__ == '__main__':
    main(sys.argv[1:])
