"""Tests that their variable's type makes false, as an optional edit family of tools/bsearch.py (--levers).

    if (u8_local > 255) x = y;        if (unsigned_local < 0) x = 0;

wcc386 10.6 folds such a test only after it has numbered names and counted references, so no instruction remains, but the list that
orders stack homes and settles equal register priorities does change (docs/COMPILER.md "Tests that are never true"). Valid C
without effect at run time, and nothing a programmer would write: the result is SYNTHETIC, so use it only when nothing else is left.
"""
import random
import re

TYPES = {'u8': (0, 8), 's8': (1, 8), 'u16': (0, 16), 's16': (1, 16), 'u32': (0, 32), 's32': (1, 32), 'int': (1, 32), 'short': (1, 16)}
NAMES = '|'.join(TYPES)
LOCAL = re.compile(rf'(?m)^[ \t]*({NAMES})[ \t]+((?:\w+[ \t]*(?:=[^,;]*)?,[ \t]*)*\w+[ \t]*(?:=[^,;]*)?);')
PARAMETER = re.compile(rf'\b({NAMES})\s+(\w+)\s*[,)]')
DECLARATION = re.compile(r'\s*(?:(?:const|static|struct|union|unsigned|signed|register)\s+)*[A-Za-z_]\w*(?:\s+\**|\s*\*+\s*)\w+\s*(?:\[[^\]]*\]\s*)*(?:=[^;]*|,[^;]*)?;')
KEYWORD = re.compile(r'\s*(?:return|goto|else|case|default|break|continue)\b')


def scalars(head, body):
    """{name: (signed, bits)} of plain integer parameters and function-scope locals; a name with two types is left out."""
    found = [(m[2], TYPES[m[1]]) for m in PARAMETER.finditer(head)]
    for m in LOCAL.finditer(body):
        if body.count('{', 0, m.start())-body.count('}', 0, m.start()) != 1:
            continue
        found += [(re.match(r'\s*(\w+)', p)[1], TYPES[m[1]]) for p in m[2].split(',')]
    out = {}
    for n, t in found:
        out[n] = t if out.get(n, t) == t else None
    return {n: t for n, t in out.items() if t}


def never(names):
    """(variable, test) pairs that are false for every value of the variable."""
    for n, (signed, bits) in names.items():
        if bits < 32:
            yield n, f'{n} > {(1 << bits-signed)-1}'
        if not signed:
            yield n, f'{n} < 0'
        if signed and bits == 32:
            yield n, f'(u8){n} > 255'


def places(body):
    """Offsets of lines that begin a statement."""
    out, at, depth, last = [], 0, 0, ''
    for line in body.split('\n'):
        s = line.strip()
        if s and depth == 0 and last.endswith((';', '{', '}')) and s[0] not in '{}#/' and not DECLARATION.match(line) \
                and not re.match(r'(?:else|case|default)\b|\w+\s*:', s):
            out.append(at)
        depth += line.count('(')-line.count(')')
        if s and not s.startswith(('/*', '//')):
            last = re.sub(r'\s*(?:/\*.*?\*/|//.*)\s*$', '', s)
        at += len(line)+1
    return out


def edits(head, body, count=200):
    """Up to `count` (label, body), the same ones each time for the same body."""
    names, at = scalars(head, body), places(body)
    tests = list(never(names))
    if not tests or not at:
        return
    rng, seen = random.Random(body), set()
    for _ in range(count):
        p, (_, test), (a, b) = rng.choice(at), rng.choice(tests), (rng.choice(list(names)), rng.choice([*names, '0', '1']))
        act = f'{a}++;' if a == b else f'{a} = {b};'
        if (p, test, act) not in seen:
            seen.add((p, test, act))
            pad = re.match(r'[ \t]*', body[p:])[0]
            yield 'dead range test', f'{body[:p]}{pad}if ({test}) {act}\n{body[p:]}'
