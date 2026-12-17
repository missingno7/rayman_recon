"""Batched source search: many renamed variants of one function per compile (method: D:/Prog/mdk_recon D43).

Diagnostic only. Variants of FUNC are appended to its own unit and compiled together by the pinned wcc386; each copy is
compared with the DOS function (relocation targets, CONST contents and the function's own jump table included). A variant
without any difference is rebuilt alone in the real unit and judged by the unchanged tools/match.py with every accepted
function of the unit protected. Edits need not preserve meaning while searching: the original bytes decide. Nothing is
published by this tool; results go to build/bsearch/. docs/BSEARCH.md has the measurements and the workflow.

  python tools/bsearch.py UNIT FUNC [--src COPY.c] [--minutes 5] [--jobs 12] [--seed 1] [--out DIR] [--key NAME]
  python tools/bsearch.py --control [UNIT...]      batch copy vs in-place object, every function
"""
import argparse
import bisect
import collections
import difflib
import hashlib
import json
import os
import random
import re
import struct
import subprocess
import sys
import tempfile
import time
from concurrent.futures import as_completed
from functools import lru_cache
from pathlib import Path

import capstone

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bsearch_dead  # noqa: E402
import bsearch_levers  # noqa: E402
import bsearch_ops  # noqa: E402
import bsearch_rayman  # noqa: E402
import bsearch_undo  # noqa: E402
import image  # noqa: E402
import match  # noqa: E402
import omf  # noqa: E402
import wcc  # noqa: E402
from bsearch_edits import bounds, catalogue  # noqa: E402
from bsearch_valid import approved, invalid, unset_reads  # noqa: E402
from common import BUILD, CONFIG, ROOT, background, load_json  # noqa: E402
from pipepool import Pool  # noqa: E402

BATCH = 150
WIDTH = re.compile(r'[a-z]+ ptr')
REG = re.compile(r'\b(?:(e[abcd]x|e[sd]i|e[sb]p)|([abcd]x|[sd]i|[sb]p)|([abcd][hl]))\b')
SLOT = re.compile(r'\[e[sb]p(?: [+-] (?:0x)?[0-9a-f]+)?\]')
MD = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)
MD.skipdata = True


def reg_class(m):
    return 'E' if m[1] else 'W' if m[2] else 'B'


@lru_cache(maxsize=8192)
def decode(data):
    """[(bytes, mnemonic, operands without registers and homes, homes)], offsets; branch distances are dropped."""
    out, offs, o = [], [], 0
    for a, n, m, op in MD.disasm_lite(data, 0):
        raw = data[a:a+n]
        offs.append(o)
        o += n
        if m[0] == 'j' and op[:2] == '0x' or m == 'call' and raw[:1] == b'\xe8' or m.startswith('loop'):
            raw, op = m, ''
        out.append((raw, m, REG.sub(reg_class, SLOT.sub('slot', op)), ''.join(SLOT.findall(op))))
    return out, offs+[o]


def is_filler(m, op):
    a = op.replace(' ', '').split(',')
    return (m == 'nop' or m == 'mov' and len(a) == 2 and a[0] == a[1]
            or m == 'lea' and re.fullmatch(r'(e\w\w),(?:dwordptr)?\[(\1|\1\+eiz\*1|\1\*1)(\+0(x0)?)?\]', ','.join(a)) is not None
            or m == 'add' and op == 'byte ptr [eax], al')


def unpad(code):
    """Drop alignment filler after the last real instruction (a ret or jump in compiled code)."""
    ins = list(MD.disasm_lite(code, 0))
    while ins and (is_filler(ins[-1][2], ins[-1][3]) or ins[-1][2] == '.byte'):
        ins.pop()
    return code[:ins[-1][0]+ins[-1][1]] if ins else code


def text(data, at):
    """The string literal at `at` with its end, or the first bytes of other constant data."""
    raw = bytes(data[at:at+200])
    end = raw.find(b'\0')
    return raw[:end+1] if end > 0 else raw[:8]


def extent(code, targets=()):
    """Length of the function at the start of `code`: up to the first return or jump that no earlier branch jumps over.

    What follows a function in _TEXT can be the next one's initialiser or a table without any reference we can see."""
    far = max([t for t in targets if isinstance(t, int) and 0 <= t < len(code)], default=0)
    for a, n, m, op in MD.disasm_lite(code, 0):
        if m[0] == 'j' and re.fullmatch(r'0x[0-9a-f]+|\d', op):           # capstone prints 0..9 without 0x
            t = int(op, 16)
            if t < len(code):
                far = max(far, t)
        if (m[:3] == 'ret' or m == 'jmp') and a+n > far:
            return a+n
    return len(code)


def unit_entry(unit):
    return load_json(CONFIG/'units.json')['units'][unit]


class Unit:
    """Everything a worker process needs (picklable). One per (unit, source, function)."""
    def __init__(self, unit, path, name):
        img = image.Image(unit_entry(unit).get('oracle'))
        binds = match.Bindings(img)
        self.unit, self.path, self.name = unit, str(Path(path).resolve()), name
        self.src = Path(path).read_bytes().decode('latin1').replace('\r\n', '\n')
        a, b = bounds(self.src, name)
        blank = lambda m: re.sub(r'[^\n]', ' ', m[0])
        text = re.sub(r'(?m)^[ \t]*#(?:[^\n]*\\\n)*[^\n]*', blank, bsearch_ops.strip_comments(self.src[:a]))
        i = max(text.rfind(c, 0, text.rfind(name)) for c in ';}')+1
        self.h, self.b = i+re.match(r'\s*', text[i:]).end(), b
        self.line = self.src.count('\n', 0, self.h)+1
        self.head = self.src[self.h:a]
        own = (ROOT/unit_entry(unit)['source']).read_bytes().decode('latin1').replace('\r\n', '\n')
        self.reference = unset_reads(own[slice(*bounds(own, name))]) | approved(unit, name)      # what a candidate may leave unset
        self.alias = bool(re.search(r'(?m)^\s*#\s*pragma\s+aux\s+'+re.escape(name)+r'\b', self.src))
        prof = wcc.profile(unit_entry(unit).get('profile', 'game'))
        self.flags, self.install = list(prof['flags']), prof['install']
        self.names, self.lib = dict(binds.game), dict(binds.lib)
        ob, self.va = binds.game[name]
        code = img.obj[1]
        functions = load_json(CONFIG/'symbols.json')[img.name]['functions']
        starts = sorted({binds.game[n][1] for n in functions if n in binds.game and binds.game[n][0] == 1})
        nxt = next((o for o in starts if o > self.va), len(code))
        after = next((o for o in starts if o > nxt), len(code))
        before = max((o for o in starts if o < self.va), default=0)

        def jumps(lo, hi, x, y):
            return [t[2] for s, t in img.fixups_in(1, lo, hi).items() if t[1] == 1 and x <= t[2] < y]
        end = min(jumps(nxt, after, self.va+1, nxt), default=nxt)        # the follower's tables and initialisers
        raw = unpad(code[self.va:end])
        lo = min(jumps(self.va, self.va+len(raw), before+1, self.va), default=self.va)
        self.table = [t[2]-self.va if t[1] == 1 else (t[1], t[2]) for s, t in sorted(img.fixups_in(1, lo, self.va).items())]
        raw = raw[:extent(raw, self.table)]
        self.size = len(raw)
        self.goal = {s-self.va: (t[1], t[2]) for s, t in img.fixups_in(1, self.va, self.va+self.size).items()}
        want = bytearray(raw)
        for k in self.goal:
            want[k:k+4] = b'\0\0\0\0'
        for at, n, m, op in MD.disasm_lite(raw, 0):
            if raw[at] in (0xe8, 0xe9) and n == 5 and op[:2] == '0x':
                t = self.va+at+5+struct.unpack_from('<i', raw, at+1)[0]
                if not self.va <= t < self.va+self.size:
                    want[at+1:at+5] = b'\0\0\0\0'
                    self.goal[at+1] = (1, t)
        self.want = bytes(want)
        self.prefix = self.va-lo
        self.data = img.obj[2]
        self.width = len(decode(self.want)[0])

    def body(self, text):
        a, b = bounds(text, self.name)
        return text[a:b]

    def full(self, body):
        return self.src[:self.h]+self.head+body+self.src[self.b:]

    def score(self, got, names, table):
        """(score, differing bytes, aligned distance, mask of reproduced instructions and table entries, wrong entries)."""
        (a, at), (b, bt) = decode(self.want), decode(got)
        refs = dict(names)

        def wrong(i, j, count):
            return [k for k in range(count) for x in range(at[i+k], at[i+k+1])
                    if x in self.goal and refs.get(x-at[i+k]+bt[j+k], self.goal[x]) != self.goal[x]]
        tmask, tbad = 0, abs(len(table)-len(self.table))
        for k, (x, y) in enumerate(zip(self.table, table)):
            if x == y:
                tmask |= 1 << k
            else:
                tbad += 1
        n = sum(x != y for x, y in zip(self.want, got))+abs(len(got)-self.size)
        lo = 0
        while lo < min(len(a), len(b)) and a[lo] == b[lo]:
            lo += 1
        hi = 0
        while hi < min(len(a), len(b))-lo and a[-1-hi] == b[-1-hi]:
            hi += 1
        mask = (1 << lo)-1 | ((1 << hi)-1) << len(a)-hi
        d, homes, stands = 0, set(), {}
        bad = wrong(0, 0, lo)
        bad += [k+len(a)-hi for k in wrong(len(a)-hi, len(b)-hi, hi)]
        x, y = a[lo:len(a)-hi], b[lo:len(b)-hi]
        for op, l, r, u, v in difflib.SequenceMatcher(None, x, y, autojunk=False).get_opcodes() if x or y else ():
            if op == 'equal':
                mask |= (1 << r-l)-1 << lo+l
                bad += [k+lo+l for k in wrong(lo+l, lo+u, r-l)]
                continue
            d += abs((r-l)-(v-u))*6
            for p, q in zip(x[l:r], y[u:v]):
                if p[1:3] == q[1:3] and p[3] != q[3]:                    # a moved home counts once, not once per use
                    homes.add(tuple(sorted((p[3], q[3]))))
                    stands.setdefault(q[3], set()).add(p[3])
                else:
                    d += 1 if p[1:3] == q[1:3] else 6 if p[1] != q[1] else 3 if WIDTH.findall(p[2]) == WIDTH.findall(q[2]) else 8
        d += len(homes)
        if stands:                                                       # one home of ours for two of DOS: variables were merged that DOS keeps apart
            kept = {i[3] for k, i in enumerate(a) if i[3] and mask >> k & 1}
            d += 3*sum(len(v | ({h} & kept))-1 for h, v in stands.items())
        for k in bad:
            mask &= ~(1 << k)
        d += 2*len(bad)
        return (d*4+min(n, 4*d+40)+2*abs(len(got)-self.size)+min(tbad, 40), n, d, mask | tmask << len(a), tbad)


class Shape(Unit):
    """Score = structure first (instructions with their registers, stack slots anonymous), then the usual score."""

    @staticmethod
    @lru_cache(4096)
    def keys(data):
        out = []
        for _, _, m, op in MD.disasm_lite(data, 0):
            op = '' if m[0] == 'j' or m == 'call' else SLOT.sub('slot', op)
            out.append((m, REG.sub(reg_class, op), op))
        return out

    def score(self, got, names, table):
        full = super().score(got, names, table)
        if not full[0]:
            return full
        a, b, d = self.keys(self.want), self.keys(got), 0
        for op, i, j, k, l in difflib.SequenceMatcher(None, [x[:2] for x in a], [x[:2] for x in b], autojunk=False).get_opcodes():
            d += sum(x[2] != y[2] for x, y in zip(a[i:j], b[k:l])) if op == 'equal' else 4*max(j-i, l-k)
        return 10000*d+full[0], *full[1:]


UNIT = None
CC = None


class Compiler:
    """wcc.compile_c with the toolchain hashes checked once per process and a private directory per call."""
    def __init__(self, install):
        ent, self.base = wcc.install(install)
        self.exe = str(self.base/ent['wcc386']['nt'])

    def run(self, flags, data, work):
        src, obj = work/'u.c', work/'u.obj'
        src.write_bytes(data)
        inc = [self.base/'H', ROOT/'src', ROOT/'src'/'include']
        env = {'SYSTEMROOT': os.environ.get('SYSTEMROOT', 'C:\\Windows'), 'WATCOM': str(self.base),
               'INCLUDE': ';'.join(map(str, inc)), 'PATH': str(self.base/'BINNT'), 'TMP': str(work), 'TEMP': str(work)}
        r = subprocess.run([self.exe, *flags, str(src), f'-fo={obj}'], cwd=work, env=env, capture_output=True, timeout=900)
        if r.returncode or not obj.is_file() or not obj.stat().st_size:
            return None, (r.stdout+r.stderr).decode('latin1')
        return omf.load(obj)[0], ''


def start(unit):
    global UNIT, CC
    UNIT, CC = unit, Compiler(unit.install)
    (BUILD/'tmp').mkdir(parents=True, exist_ok=True)


def scratch():
    return tempfile.TemporaryDirectory(prefix='bs', dir=BUILD/'tmp', ignore_cleanup_errors=True)


class Extents:
    """Code, own prefix (jump tables, initialisers) and resolved references of the functions of one object."""
    def __init__(self, mod, u, si=None):
        self.mod, self.u = mod, u
        self.si = si if si is not None else next(i for i, s in enumerate(mod.segments) if s and s.cls.upper() == 'CODE' and s.size)
        self.seg = mod.segments[self.si]
        self.pubs = sorted((o, n) for n, i, o, l in mod.publics if i == self.si)
        self.at = dict(self.pubs)
        self.where = {(i, o): n for n, i, o, l in mod.publics}
        self.fx = sorted((f for f in mod.fixups if f.seg == self.si), key=lambda f: f.off)
        self.offs = [f.off for f in self.fx]
        self.starts = [o for o, _ in self.pubs]
        self.low = {}

    def fixups(self, lo, hi):
        return self.fx[bisect.bisect_left(self.offs, lo):bisect.bisect_left(self.offs, hi)]

    def target(self, f):
        """('code', off) | (obj, off) | ('const', bytes) | None (unknown)."""
        kind, d = f.target[0] & 3, f.target[1]
        add = (f.disp or 0)+(0 if f.self_rel else struct.unpack_from('<i', self.seg.data, f.off)[0])
        if kind == 2:
            raw = self.mod.externs[d]
            va = self.u.lib.get(raw) or self.u.names.get(match.demangle(raw)) or self.u.names.get(raw)
            return va and (va[0], va[1]+add)
        if kind:
            return None
        if d == self.si:
            return 'code', add
        n = self.where.get((d, add))
        if n and match.demangle(n) in self.u.names:
            return self.u.names[match.demangle(n)]
        seg = self.mod.segments[d]
        if seg.cls.upper() == 'CODE':                                    # an automatic aggregate's initialiser in _TEXT
            return 'code', -1
        if seg.cls.upper() != 'BSS' and 0 <= add < seg.size:
            return 'const', text(seg.data, add)
        return None

    def lowest(self, k):
        """Start of function k's own prefix: the lowest code address before it that its code refers to."""
        if k not in self.low:
            o = lo = self.starts[k]
            prev = self.starts[k-1] if k else -1
            hi = self.starts[k+1] if k+1 < len(self.starts) else self.seg.size
            for f in self.fixups(o, hi):
                if not f.self_rel and f.target[0] & 3 == 0 and f.target[1] == self.si:
                    t = self.target(f)[1]
                    if prev < t < lo:
                        lo = t
            self.low[k] = lo
        return self.low[k]

    def result(self, k):
        """(key, bytes, references, table, leaves) of public number k."""
        u, o = self.u, self.starts[k]
        hi = self.lowest(k+1) if k+1 < len(self.starts) else self.seg.size
        table = []
        for f in self.fixups(self.lowest(k), o):
            t = self.target(f)
            table.append(t[1]-o if t and t[0] == 'code' else t)
        code = unpad(bytes(self.seg.data[o:hi]))
        code = code[:extent(code, table)]
        got, refs, leaves = bytearray(code), [], False
        for f in self.fixups(o, o+len(code)):
            t, x = self.target(f), f.off-o
            if t and t[0] == 'code':
                n = self.at.get(t[1])
                t = (1, u.va) if t[1] == o else u.names.get(match.demangle(n)) if n else None
            elif t and t[0] == 'const':
                g = u.goal.get(x)                                       # compare the contents, the address is unknown
                if g and g[0] == 2 and u.data[g[1]:g[1]+len(t[1])] == t[1]:
                    t = g
            if t:
                refs.append((x, t))
            got[x:x+4] = b'\0\0\0\0'[:max(0, len(got)-x)]
        fixed = {f.off-o for f in self.fixups(o, o+len(code))}
        for a, n, m, op in MD.disasm_lite(code, 0):                      # calls and jumps that leave the function
            if op[:2] == '0x' and (m[0] == 'j' or m == 'call') and a+n-4 not in fixed:
                t = int(op, 16)
                if t >= 1 << 31:
                    t -= 1 << 32
                if not 0 <= t < len(code):
                    name = self.at.get(o+t)
                    if name and n >= 5:
                        va = u.names.get(match.demangle(name))
                        if va:
                            refs.append((a+n-4, va))
                        got[a+n-4:a+n] = b'\0\0\0\0'
                    elif not name:
                        leaves = True                                   # shares a tail with another function
        names, got = tuple(sorted(refs, key=lambda r: r[0])), bytes(got)
        return hashlib.sha1(got+repr((names, table)).encode()).digest()[:10], got, names, tuple(table), leaves


def rows(u, mod, pick):
    """{tag: (key, size, score, bytes, distance, mask, wrong entries, leaves)} for publics where pick(name) gives a tag."""
    seen, out = {}, {}
    for si, seg in enumerate(mod.segments):
        if not seg or seg.cls.upper() != 'CODE' or not seg.size or not any(i == si and pick(n) is not None for n, i, o, l in mod.publics):
            continue
        ex = Extents(mod, u, si)
        for k, (o, n) in enumerate(ex.pubs):
            tag = pick(n)
            if tag is None:
                continue
            key, got, names, table, leaves = ex.result(k)
            if key not in seen:
                seen[key] = (key, len(got), *u.score(got, names, table))
            out[tag] = (*seen[key], leaves)
    return out


DECLARATION = re.compile(r'(?m)^[ \t]*(?!return\b|goto\b|else\b|case\b|extern\b|static\b|typedef\b|break\b|continue\b)'
                         r'(?:(?:const|unsigned|signed|struct|union|enum|register)\s+)*[A-Za-z_]\w*[ \t*]+([^;(){}]+);')


def unset(body, known=None):
    """Scalar locals whose first use in the text is a read: such a variant could gain bytes by being undefined."""
    text = re.sub(r'(?s)/\*.*?\*/|//[^\n]*|"(?:\\.|[^"\\])*"', ' ', body)
    out = set()
    for m in DECLARATION.finditer(text):
        for part in m[1].split(','):
            n = re.fullmatch(r'[\s*]*([A-Za-z_]\w*)\s*', part)          # no array, no initialiser
            use = n and re.compile(r'(?<![\w.])(?<!->)'+n[1]+r'\b').search(text, m.end())
            if not use:
                continue
            before, after = text[:use.start()].rstrip(), text[use.end():].lstrip()
            if re.match(r'=(?!=)|\.|\[', after) or before.endswith('sizeof(') or re.search(r'(?<!&)&$', before):
                continue
            if re.search(r'\bfor\s*\([^;{}]*;[^;{}]*;[^;{}]*$', before):
                continue
            if (known is None or n[1] in known) and re.search(r'\b[A-Z][A-Z0-9_]{2,}\([^;]*$', text[m.end():use.start()]):
                continue
            out.add(n[1])
    return out


def compile_batch(bodies):
    """{index: row} for the bodies that compile (row: see rows())."""
    u = UNIT
    if not hasattr(u, 'unset'):
        first = u.src[u.h+len(u.head):u.b]
        u.known = set(re.findall(r'\w+', first))
        u.unset = unset(first, u.known)
    live = [i for i, b in enumerate(bodies) if unset(b, u.known) <= u.unset]
    head = re.sub(r'\b(static|__inline|inline)\b', '', u.head)
    out = {}
    for _ in range(12):
        if not live:
            return out
        parts = [u.src[:u.h]]                                            # in place: the same declarations and macros are visible
        for i in live:
            h = re.sub(r'\b'+re.escape(u.name)+r'\b', f'zv{i:05d}', head)
            if u.alias:
                parts.append(f'\n#pragma aux ({u.name}) zv{i:05d};')
            # A code segment per copy: wcc386 shares equal tails only inside a segment, so no copy depends on another one.
            parts.append(f'\n#pragma code_seg("zv{i:05d}_TEXT", "CODE");\n#line {u.line} "zv{i:05d}.c"\n{h}{bodies[i]}\n')
        parts.append(f'\n#pragma code_seg("_TEXT", "CODE");\n#line {u.line} "unit.c"\n{u.src[u.h:]}')
        with scratch() as td:
            mod, err = CC.run([*u.flags, '-e9999', '-w0'], ''.join(parts).encode('latin1'), Path(td))
        if mod is None:
            if os.environ.get('BSEARCH_DEBUG'):
                print(err[:1500])
            bad = {int(x) for x in re.findall(r'zv(\d{5})\.c\(\d+\): Error', err)}
            if not bad:
                if len(live) == 1:
                    return out
                half = len(live)//2
                for part in (live[:half], live[half:]):
                    for j, r in compile_batch([bodies[k] for k in part]).items():
                        out[part[j]] = r
                return out
            live = [i for i in live if i not in bad]
            continue
        return rows(u, mod, lambda n: int(m[1]) if (m := re.fullmatch(r'_?zv(\d{5})_?', n)) else None)
    step = max(1, len(live)//8)
    for k in range(0, len(live), step):
        part = live[k:k+step]
        for j, r in compile_batch([bodies[i] for i in part]).items():
            out[part[j]] = r
    return out


def inplace(body):
    """The real unit with this body: slower, but the surroundings are right."""
    u = UNIT
    with scratch() as td:
        mod, _ = CC.run(u.flags, u.full(body).encode('latin1'), Path(td))
    return mod and rows(u, mod, lambda n: 0 if match.demangle(n) == u.name else None).get(0)


def children(body):
    """All single-edit successors of one body."""
    u = UNIT
    text = u.full(body)
    out = {}
    lo, hi = u.h, u.h+len(u.head)+len(body)
    try:
        edits = [e for e in catalogue(text, u.name) if e.start >= lo and e.end <= hi]
    except Exception:                                                    # the span catalogue rejects some bodies
        edits = []
    for e in edits:
        try:
            out.setdefault(u.body(e.apply(text)), e.label)
        except ValueError:
            pass
    sets = [bsearch_ops.edits(text, u.name, body), bsearch_rayman.edits(u.head, body), bsearch_undo.edits(u.head, body), bsearch_dead.edits(u.head, body)]
    if os.environ.get('BSEARCH_LEVERS'):
        sets.append(bsearch_levers.edits(u.head, body))
    for edits in sets:                                                   # one set that fails must not silence the others
        try:
            for label, b in edits:
                out.setdefault(b, label)
        except Exception:
            if os.environ.get('BSEARCH_DEBUG'):
                raise
    out.pop(body, None)
    forbid = os.environ.get('BSEARCH_FORBID')
    if forbid:
        out = {b: l for b, l in out.items() if not re.search(forbid, l)}
    return out


LOCAL = re.compile(r'^\s*(?!return\b|goto\b)(?:\{\s*)?[A-Za-z_]\w*(?:\s+[A-Za-z_]\w*)*[\s*]+([A-Za-z_]\w*)\s*(?:=[^;]*)?;')


TOKEN = re.compile(r'\w+|\s+|[^\w\s]')


def tokens(x, y, z):
    """merge() for the tokens of a few lines; a wins."""
    ha, hb = ([(l, r, p[u:v]) for o, l, r, u, v in difflib.SequenceMatcher(None, x, p, autojunk=False).get_opcodes() if o != 'equal'] for p in (y, z))
    hb = [h for h in hb if not any(g[0] <= h[1] and h[0] <= g[1] for g in ha)]
    out, last = [], 0
    for l, r, new in sorted(ha+hb, key=lambda h: h[:2]):
        out += x[last:l]+new
        last = r
    return ''.join(out+x[last:])


def merge(root, a, b):
    """Both sets of line changes relative to root. Where they overlap, a wins."""
    x, y, z = (t.split('\n') for t in (root, a, b))
    known = set(x)
    old = {m[1] for s in x if (m := LOCAL.match(s))}

    def added(p):
        return {m[1]: s for s in p if s not in known and (m := LOCAL.match(s)) and m[1] not in old}
    # Two edits that each add a local call it by the same name. Unless it is the same local (some line besides the declaration is the same
    # in both), b's gets another name: without this every merge of two caches, captures or snapshots was wrong.
    na, nb = added(y), added(z)
    words = set(re.findall(r'\w+', a+b)) if na.keys() & nb.keys() else ()
    for n in na.keys() & nb.keys():
        word = re.compile(r'(?<![\w.])(?<!->)'+n+r'\b')
        lines = [{s.strip() for s in p if s not in known and word.search(s) and s.strip() != d[n].strip()} for p, d in ((y, na), (z, nb))]
        if lines[0] & lines[1] or na[n] == nb[n] and '=' in na[n]:
            continue
        other = next(f'{n}{k}' for k in range(2, 99) if f'{n}{k}' not in words)
        z = [word.sub(other, s) for s in z]
        words = words | {other}

    def ops(p):
        return [o for o in difflib.SequenceMatcher(None, x, p, autojunk=False).get_opcodes() if o[0] != 'equal']
    ha = [(l, r, y[u:v]) for _, l, r, u, v in ops(y)]
    hb = [(l, r, z[u:v]) for _, l, r, u, v in ops(z)]

    def clash(g, h):
        if g[0] == g[1] == h[0] == h[1]:                                 # two insertions at one place: both, if they are declarations
            return not all(LOCAL.match(s) for s in g[2]+h[2])
        if g[0] == g[1] or h[0] == h[1]:
            return g[0] < h[1] and h[0] < g[1]
        return max(g[0], h[0]) < min(g[1], h[1])                         # neighbouring lines are independent
    used = {s for h in ha for s in h[2]}
    hb = [(l, r, [s for s in new if s not in used] if l == r and all(map(LOCAL.match, new)) else new) for l, r, new in hb]
    keep = []
    for h in hb:
        hit = [k for k, g in enumerate(ha) if clash(g, h)]
        if not hit:
            keep.append(h)
        elif len(hit) == 1 and sum(clash(ha[hit[0]], q) for q in hb) == 1:   # both changed the same lines: try their tokens
            g = ha[hit[0]]
            lo, hi = min(g[0], h[0]), max(g[1], h[1])
            if any(q is not g and q[0] < hi and lo < q[1] for q in ha) or any(q is not h and q[0] < hi and lo < q[1] for q in hb):
                continue
            side = [TOKEN.findall('\n'.join(x[lo:q[0]]+q[2]+x[q[1]:hi])) for q in (g, h)]
            both = tokens(TOKEN.findall('\n'.join(x[lo:hi])), *side)
            if all(both.count(o)-both.count(c) == ''.join(side[0]).count(o)-''.join(side[0]).count(c) for o, c in ('()', '[]', '{}')):
                ha[hit[0]] = lo, hi, both.split('\n')
    hb = keep
    out, last = [], 0
    for l, r, new in sorted(ha+hb, key=lambda h: h[:2]):
        out += x[last:l]+new
        last = r
    new = '\n'.join(out+x[last:])
    for n, d in added(z).items():                                        # a local of b whose declaration lost against a
        if n not in na and d not in new and re.search(r'(?<![\w.])(?<!->)'+n+r'\b', new):
            return a
    # A statement move is two changes; when only one of them survives, a statement is there twice or not at all.
    n, p, q, r = effects(new), effects(a), effects('\n'.join(z)), effects(root)
    return new if all(n[k] in (p[k], q[k], p[k]+q[k]-r[k]) for k in {*n, *p, *q}) else a


@lru_cache(4096)
def effects(body):
    """How often each function is called and each name assigned."""
    return collections.Counter(re.findall(r'\b([A-Za-z_]\w*)\s*(\(|[-+*/|&^]?=(?!=)|<<=|>>=|\+\+|--)', body))


def screen(res, cut):
    """Keep what the main process can use: at most three bodies per object, no score above cut, valid C only. The check for unset
    reads costs more than a compile, and in the main process it held up every worker."""
    seen, out = {}, []
    for r in res:
        v = r[-1]
        if v[2] <= cut and seen.get(v[0], 0) < 3 and not invalid(r[-3], UNIT.reference):
            seen[v[0]] = seen.get(v[0], 0)+1
            out.append(r)
    return out


def cross(job, cut=1 << 60):
    kids = {}
    for root, a, b in job:
        m = merge(root, a, b)
        if m not in (a, b, root):
            kids.setdefault(m, a)
    kids = list(kids.items())
    r = compile_batch([k for k, _ in kids])
    return screen([(kids[j][0], kids[j][1], v) for j, v in r.items()], cut), len(kids)


def lexicase(pool, count, width, rng):
    """States that are best on random subsets of the original instructions and table entries."""
    out = []
    for _ in range(count):
        live, order = pool, rng.sample(range(width), min(width, 60))
        for k in order:
            keep = [p for p in live if p[1] >> k & 1]
            live = keep or live
            if len(live) == 1:
                break
        out.append(min(live, key=lambda p: (p[2], rng.random()))[0])
    return out


FAMILY = re.compile(r' (?:s32|u32|s16|u16|u8|s8|\w+ \*|\S+->\S+)$')


def balanced(kids, limit, rng):
    """Sample across edit families: casts, caches and captures outnumber all other edits many times over."""
    fam = {}
    for k in kids:
        fam.setdefault(FAMILY.sub('', k[1]), []).append(k)
    for v in fam.values():
        rng.shuffle(v)
    out, queue = [], list(fam.values())
    while queue and len(out) < limit:
        rng.shuffle(queue)
        for q in queue:
            take = 1+len(q)//40
            out += q[-take:]
            del q[-take:]
        queue = [q for q in queue if q]
    return out[:limit]


def simplified(job):
    """Remove named temporaries one after the other in a random order; every step is a starting state. Drafts and earlier
    matching attempts add temporaries the original never had, and removing one of several often looks worse."""
    body, seed = job
    rng, out = random.Random(seed), []
    for _ in range(25):
        kids = [(b, l) for b, l in children(body).items()
                if l in ('inline value', 'drop cast', 'compound assignment', 'join initialiser') and len(b) <= len(body)+40]
        if not kids:
            break
        short = [k for k in kids if k[1] == 'inline value'] or kids
        body = rng.choice(short if rng.random() < .85 else kids)[0]
        out.append(body)
    return screen([(out[j], 'simplify', v) for j, v in compile_batch(out).items()], 1 << 60), len(out)


TYPES = {'s8', 'u8', 's16', 'u16', 's32', 'u32', 'min32', 'max32', 'abs32_inline'}
DEAD = collections.Counter()                                            # edit -> failures of this process, or a large negative number


def edit_key(old, body, label):
    """The same edit in another state: its label, the lines it makes and the lines around the last of them, invented names as @.
    None if it only moves or removes lines."""
    lines, words = old
    text = body.split('\n')
    new = [i for i, s in enumerate(text) if s not in lines]
    if not new:
        return None
    return (label, *(re.sub(r'[A-Za-z_]\w*', lambda m: m[0] if m[0] in words else '@', text[i]) for i in new), *text[max(0, new[-1]-1):new[-1]+2:2])


def expand(job, cut=1 << 60):
    """One turn: the next `limit` children. The order belongs to the body, so later turns go on where earlier ones stopped."""
    body, limit, seed, homes, turn = job
    rng = random.Random(seed)
    kids = list(children(body).items())
    more = len(kids) > limit*(turn+1)
    if len(kids) > limit:
        kids = balanced(kids, len(kids), random.Random(body))[limit*turn:limit*(turn+1)]
    old = set(body.split('\n')), set(re.findall(r'\w+', body)) | TYPES
    keys = {b: edit_key(old, b, l) for b, l in kids}                     # a quarter of all edits cannot compile, the same ones every time
    kids = [k for k in kids if DEAD[keys[k[0]]] < 2]
    homes = homes and not turn
    if homes:
        known = {b for b, _ in kids}
        kids += [(b, 'declaration shuffle') for b in set(bsearch_ops.shuffles(body, limit, rng)) if b not in known]
    if len(kids) > 8:                                                    # two or three edits at once
        for _ in range(limit//5):
            some = rng.sample(kids[:limit], rng.choice((2, 2, 3)))
            m = some[0][0]
            for other, _ in some[1:]:
                m = merge(body, m, other)
            if m not in (body, some[0][0]):
                kids.append((m, ' + '.join(l for _, l in some)))
    res = []
    for i in range(0, len(kids), BATCH):
        part = kids[i:i+BATCH]
        got = compile_batch([b for b, _ in part])
        res += [(part[j][0], part[j][1], v) for j, v in got.items()]
        for j, (b, _) in enumerate(part):
            if keys.get(b) is not None:
                DEAD[keys[b]] += 1 if j not in got else -10**6
    return body, screen(res, cut), len(kids), more


@lru_cache(400)
def family(body):
    """children() of a body that stays on the grid for many rounds."""
    return tuple(children(body).items())


def breed(job):
    """Children for some cells of the grid (see grid()): job = [(cell, first parent, second parent or None, seed, tries)], root, limit.
    A pair is merged (differences to the root); every child then gets one to three random edits, a pair's first child none."""
    cells, root, homes = job
    kids, count = [], 0
    for cell, a, b, seed, tries in cells:
        rng = random.Random(seed)
        base = a
        if b:
            base = merge(root, a, b) if rng.random() < .5 else merge(root, b, a)
            if base not in (a, b):
                kids.append((cell, base, 'merge'))
        pool = balanced(list(family(base)), 60*tries, rng)
        if homes[cell]:
            pool += [(x, 'declaration shuffle') for x in set(bsearch_ops.shuffles(base, len(pool)//3+1, rng))]
        if not pool:
            continue
        for _ in range(tries):
            some = rng.sample(pool, min(len(pool), rng.choice((1, 1, 1, 2, 2, 3))))
            m = some[0][0]
            for other, _ in some[1:]:
                m = merge(base, m, other)
            kids.append((cell, m, ' + '.join(l for _, l in some)))
    out = []
    for i in range(0, len(kids), BATCH):
        part = kids[i:i+BATCH]
        out += [(part[j][0], part[j][1], part[j][2], v) for j, v in compile_batch([k[1] for k in part]).items()]
    return screen(out, 1 << 60), len(kids)


def grid(size, starts, pool, admit, done, rng, tries=12, crowd=0):
    """Cellular search (after github.com/missingno7/revo): every state lives in a cell of a torus and competes and mates only with
    the cells above, below, left and right of it. Good states spread one cell a round, so different lines live side by side long
    enough to be combined. A cell takes the best child that is at least as good as what it holds (equal is welcome: many useful
    edits change nothing on their own). crowd: an object that fills more than this many cells loses them to rarer ones, even to
    ones that are up to a quarter worse. Yields the number of variants per round."""
    w, h = size
    cells = [starts[(x*len(starts)//w) if len(starts) <= w else (y*w+x) % len(starts)] for y in range(h) for x in range(w)]
    root = starts[0][0]
    ones = (1 << UNIT.width)-1
    held = collections.Counter(c[1][0] for c in cells)
    while not done():
        jobs = []
        for i in rng.sample(range(w*h), w*h):
            x, y = i % w, i//w
            hood = [cells[j] for j in (i, y*w+(x+1) % w, y*w+(x-1) % w, (y+1) % h*w+x, (y-1) % h*w+x)]
            mate = None
            if rng.random() < .3:                                        # two parents that are good at different instructions
                k = [(s, s[1][5], s[1][2]) for s in hood]
                order = lexicase(k, 2, UNIT.width+len(UNIT.table), rng)
                first, mate = order if order[0][0] != order[1][0] else (order[0], None)
            else:
                first = hood[0] if rng.random() < .7 else rng.choice(hood)
            jobs.append((i, first[0], mate and mate[0], rng.random(), tries))
        homes = {j[0]: cells[j[0]][1][4] <= UNIT.width-(cells[j[0]][1][5] & ones).bit_count() for j in jobs}
        step = max(1, BATCH//(tries+1))
        futs = [pool.submit(breed, (jobs[k:k+step], root, {j[0]: homes[j[0]] for j in jobs[k:k+step]})) for k in range(0, len(jobs), step)]
        total = 0
        for f in as_completed(futs):
            res, n = f.result()
            total += n
            for i, body, label, v in sorted(res, key=lambda r: rng.random()):
                old = cells[i][1]
                x, y = i % w, i//w
                if v[0] != old[0] and v[0] in {cells[k][1][0] for k in (y*w+(x+1) % w, y*w+(x-1) % w, (y+1) % h*w+x, (y-1) % h*w+x)}:
                    continue                                             # otherwise neighbours become copies of each other
                if crowd and v[0] != old[0] and held[old[0]] > crowd and held[v[0]] < crowd:
                    fits = v[2] <= old[2]*1.25+4
                else:
                    fits = v[2] <= old[2] and not (crowd and v[0] != old[0] and held[v[0]] >= crowd and v[2] == old[2])
                if fits and body != cells[i][0] and admit(body, label, v):
                    held[old[0]] -= 1
                    held[v[0]] += 1
                    cells[i] = (body, v)
        yield total, cells


def confirm(u, text, work):
    """Unchanged match.py on the real unit: (status of the target, lost functions, gained functions, row)."""
    work = Path(work).resolve()
    if any((ROOT/d) in (work, *work.parents) for d in ('src', 'assets', 'config', 'tools')):
        raise SystemExit(f'{work}: the check copy would overwrite a project file')
    ent = unit_entry(u.unit)
    work.mkdir(parents=True, exist_ok=True)
    p, obj = work/Path(ent['source']).name, work/'confirm.obj'
    p.write_bytes(text.encode('latin1'))
    obj.unlink(missing_ok=True)
    prof = wcc.profile(ent.get('profile', 'game'))
    rc, log = wcc.compile_c(p, obj, prof['flags'], prof['install'], extra_include=[ROOT/'src'])
    if rc:
        return 'COMPILE_FAILED', [log[:300]], [], {}
    img = image.Image(ent.get('oracle'))
    res = [r for m in omf.load(obj) for r in match.verify_object(img, m, None, [])]
    obj.unlink(missing_ok=True)
    now = {r['function']: r for r in res}
    was = {f: d['status'] for f, d in ent['functions'].items()}
    lost = [f for f, s in was.items() if s == 'STRICT' and now.get(f, {}).get('status') != 'STRICT']
    gained = [f for f, s in was.items() if s != 'STRICT' and now.get(f, {}).get('status') == 'STRICT']
    row = now.get(u.name, {})
    return row.get('status'), lost, gained, row


def control_one(job):
    unit, name, status = job
    r = dict(unit=unit, function=name, status=status)
    try:
        start(Unit(unit, ROOT/unit_entry(unit)['source'], name))
        body = UNIT.src[UNIT.h+len(UNIT.head):UNIT.b]
        t = time.time()
        b = compile_batch([body]*60)
        r['seconds'] = round(time.time()-t, 3)
        p = inplace(body)
        if not b or not p:
            return dict(r, error='no object')
        keys = [b[i][0] for i in sorted(b)]
        same = sum(k == p[0] for k in keys)
        r.update(size=UNIT.size, copies=len(b), equal=same, same=same == len(keys), distinct=len(set(keys)),
                 batch=min(v[2] for v in b.values()), place=p[2], bytes=p[3], dist=p[4], table=p[6], entries=len(UNIT.table),
                 leaves=p[7], batch_leaves=sum(v[7] for v in b.values()))
    except Exception as e:
        r['error'] = f'{type(e).__name__}: {e}'[:200]
    return r


def control(units):
    """How often does an appended copy compile like the function in its place?"""
    allu = load_json(CONFIG/'units.json')['units']
    jobs = [(n, f, d['status']) for n, e in allu.items() if e['source'].endswith('.c') and '/hmi/' not in e['source']
            and (not units or n in units) for f, d in e.get('functions', {}).items()]
    with Pool(20) as pool:
        out = list(pool.map(control_one, jobs, chunksize=4))
    (BUILD/'bsearch').mkdir(parents=True, exist_ok=True)
    (BUILD/'bsearch'/'control.json').write_text(json.dumps(out, indent=0))
    for strict in (True, False):
        g = [r for r in out if (r['status'] == 'STRICT') == strict]
        print('STRICT' if strict else 'NEAR', len(g), 'all copies same', sum(r.get('same', False) for r in g),
              'some same', sum(r.get('equal', 0) > 0 for r in g), 'zero in batch', sum(r.get('batch') == 0 for r in g),
              'zero in place', sum(r.get('place') == 0 for r in g), 'error', sum('error' in r for r in g))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('unit', nargs='?')
    ap.add_argument('function', nargs='*')
    ap.add_argument('--control', action='store_true')
    ap.add_argument('--src')
    ap.add_argument('--minutes', type=float, default=5)
    ap.add_argument('--variants', type=int, default=0, help='stop after this many variants (fair comparisons on a busy machine)')
    ap.add_argument('--jobs', type=int, default=12)
    ap.add_argument('--beam', type=int, default=60)
    ap.add_argument('--limit', type=int, default=600, help='children per state')
    ap.add_argument('--key', help='state directory name under --out')
    ap.add_argument('--forbid', default='', help='regex of edit labels not to use')
    ap.add_argument('--fresh', action='store_true', help='ignore the saved pool')
    ap.add_argument('--no-seeds', action='store_true', help='do not load earlier bodies of this function')
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--levers', action='store_true', help='also try tests that are never true (SYNTHETIC, see bsearch_levers.py)')
    ap.add_argument('--grid', metavar='WxH', help='cellular search on a torus of W x H cells instead of the global pool')
    ap.add_argument('--starts', type=int, default=7, help='with --grid: simplified forms of the start that get their own part')
    ap.add_argument('--crowd', type=int, default=0, help='with --grid: cells one object may fill before rarer ones displace it')
    ap.add_argument('--also', nargs='*', default=[], help='with --grid: more starting copies, each in its own part of the torus')
    ap.add_argument('--shape', action='store_true', help='structure first: score = 10000 * (differences besides stack slots) + score')
    ap.add_argument('--out', type=Path, default=BUILD/'bsearch')
    a = ap.parse_args()
    if a.control:
        control([a.unit, *a.function] if a.unit else [])
        return
    if a.forbid:
        os.environ['BSEARCH_FORBID'] = a.forbid                          # read by the worker processes
    if a.levers:
        os.environ['BSEARCH_LEVERS'] = '1'
    name = a.function[0]
    u = (Shape if a.shape else Unit)(a.unit, a.src or ROOT/unit_entry(a.unit)['source'], name)
    start(u)
    work = a.out/(a.key or f'{a.unit}.{name}')
    work.mkdir(parents=True, exist_ok=True)
    root = u.src[u.h+len(u.head):u.b]
    if names := invalid(root, u.reference):
        raise SystemExit(f'the start reads {", ".join(sorted(names))} on a path that has not set it: not valid C, repair it first')
    base = compile_batch([root]).get(0)
    if not base:
        raise SystemExit('baseline does not compile in the batch harness')
    t0 = time.time()
    rng = random.Random(a.seed)
    # body -> score, bytes, distance, key, labels, parent, wrong table entries
    states = {root: (base[2], base[3], base[4], base[0], (), None, base[6])}
    masks = {root: base[5]}
    width = u.width+len(u.table)
    perkey, refused = {base[0]: 1}, collections.Counter()
    expanded, turns, total, best, gen, tried = set(), collections.Counter(), 0, base[2], 0, set()
    kept = {'hit': [], 'bind': [], 'carrier': []}
    print(f'{name} size {u.size} ours {base[1]} score {base[2]} bytes {base[3]} dist {base[4]} table {base[6]}/{len(u.table)}',
          flush=True)

    def admit(body, parent, label, v, checked=False):
        nonlocal best
        key, size, score, nb, d, mask, tbad, leaves = v
        if body in states or perkey.get(key, 0) >= 3 or refused[key] >= 6:
            return
        if not checked and invalid(body, u.reference):
            refused[key] += 1
            return
        perkey[key] = perkey.get(key, 0)+1
        states[body] = (score, nb, d, key, states[parent][4]+(label,), parent, tbad)
        masks[body] = mask
        if score < best:
            best = score
            print(f'  gen {gen} {time.time()-t0:5.0f}s {total} variants: score {score} bytes {nb} dist {d} table {tbad} '
                  f'<- {" | ".join(states[body][4][-6:])}', flush=True)
            (work/'best.c').write_bytes(u.full(body).encode('latin1'))
        exact = d == 0 and nb == 0
        if exact and len(kept['hit'])+len(kept['bind']) < 8 or (
                u.table and not tbad and base[6] and len(tried) < 12 and key not in tried):
            tried.add(key)
            status, lost, gained, row = confirm(u, u.full(body), work)
            if exact or gained:
                print(f'  {"EXACT" if exact else "TABLE"} {status} lost {lost} gained {gained} <- {states[body][4]}', flush=True)
            kind = 'hit' if status == 'STRICT' and not lost else 'carrier' if gained and not lost else 'bind' if exact else None
            if kind:
                kept[kind].append(body)
                stem = f'{kind}{len(kept[kind])}'
                (work/(stem+'.c')).write_bytes(u.full(body).encode('latin1'))
                (work/(stem+'.json')).write_text(json.dumps(dict(status=status, lost=lost, gained=gained, edits=states[body][4],
                                                                 row=row), indent=1, default=str))

    real = inplace(root)
    blind = real is not None and any(v[0] != real[0] for v in compile_batch([root]*3).values())                      # copies at the end compile differently here
    checked = set()
    if blind:
        print(f'  in place the source scores {real[2]}: checking the best variants in place too', flush=True)
        best = min(best, real[2])
        states[root] = (best, *states[root][1:])
    saved, tag = work/'pool.json', hashlib.sha256(u.src.encode('latin1')).hexdigest()
    if saved.exists() and not a.fresh:                                   # continue an earlier run on the same source
        old = json.loads(saved.read_text())
        if old['source'] == tag:
            bodies = [b for b, _ in old['states']]
            for i in range(0, len(bodies), BATCH):
                for j, v in compile_batch(bodies[i:i+BATCH]).items():
                    admit(bodies[i+j], root, ' | '.join(old['states'][i+j][1]), v)
    seeds = BUILD/'bsearch'/'seeds'/f'{a.unit}.{name}.json'              # earlier bodies (tools/bsearch_seeds.py)
    if seeds.exists() and not a.no_seeds:
        bodies = json.loads(seeds.read_text())
        for i in range(0, len(bodies), BATCH):
            for j, v in compile_batch(bodies[i:i+BATCH]).items():
                admit(bodies[i+j], root, f'seed {i+j}', v)
    seeded = min(base[2], best) if not seeds.exists() else base[2]
    with Pool(a.jobs, start, (u,)) as pool:
        simple = {}

        def done():
            return (time.time()-t0 >= a.minutes*60 or kept['hit'] or len(kept['bind']) >= 4 or a.variants and total >= a.variants)
        for f in as_completed([pool.submit(simplified, (root, rng.random())) for _ in range(12)]):
            res, n = f.result()
            total += n
            for body, label, v in res:
                admit(body, root, label, v, True)
                simple[v[0]] = min(simple.get(v[0], (body, v)), (body, v), key=lambda s: len(s[0]))
        if a.grid:
            first = [(root, base), *sorted(simple.values(), key=lambda s: s[1][2])[:a.starts]]
            for p in a.also:
                o = Unit(a.unit, p, name)
                b = o.src[o.h+len(o.head):o.b]
                v = compile_batch([b]).get(0)
                if v and not invalid(b, u.reference):
                    admit(b, root, f'start {p}', v)
                    first.append((b, v))

            def take(body, label, v):
                if v[2] < best or v[3] == 0 and v[4] == 0:
                    admit(body, root, label, v, True)
                return True
            size = tuple(int(x) for x in a.grid.split('x'))
            for n, cells in grid(size, first, pool, take, done, rng, crowd=a.crowd):
                gen += 1
                total += n
                if gen % 10 == 0:
                    s = sorted(c[1][2] for c in cells)
                    print(f'  round {gen} {time.time()-t0:.0f}s: scores {s[0]} {s[len(s)//4]} {s[len(s)//2]} {s[-1]}, '
                          f'{len({c[1][0] for c in cells})} objects, {len({c[0] for c in cells})} bodies', flush=True)
        while not a.grid and not done():
            gen += 1
            order = sorted(states, key=lambda b: (states[b][0], len(states[b][4]), rng.random()))
            ranked = [(b, masks[b], states[b][0]) for b in order[:3000]]
            cut = ranked[-1][2] if len(ranked) == 3000 else 1 << 60
            todo = [p for p in ranked if p[0] not in expanded]
            futs = []
            if todo:
                fresh = [p for p in todo if not turns[p[0]]] or todo
                pick = [p[0] for p in fresh[:a.beam//3]]
                pick += [p[0] for p in todo if turns[p[0]]][:a.beam//6]   # good states whose children are not all tried yet
                pick += lexicase(fresh, a.beam//2, width, rng)
                pick += [p[0] for p in rng.sample(fresh, min(len(fresh), a.beam//6))]
                pick = list(dict.fromkeys(pick))
                # every instruction lines up and only registers or stack homes differ
                ones = (1 << u.width)-1
                futs = [pool.submit(expand, (b, a.limit, rng.random(), states[b][2] <= u.width-(masks[b] & ones).bit_count(), turns[b]), cut)
                        for b in pick]
            elif len(states) < 3:
                break
            if len(ranked) > 20:                                         # merge complementary states
                triples = []
                for x in lexicase(ranked, 25, width, rng):
                    mx = masks[x]
                    top = sorted(rng.sample(ranked, min(len(ranked), 300)), key=lambda p: -(p[1] & ~mx).bit_count())[:40]
                    triples += [(root, x, p[0]) for p in top]
                futs += [pool.submit(cross, triples[i:i+BATCH], cut) for i in range(0, len(triples), BATCH)]
            if not futs:
                break
            for f in as_completed(futs):
                r = f.result()
                if len(r) == 4:
                    parent, res, n, more = r
                    turns[parent] += 1
                    if not more:
                        expanded.add(parent)
                else:
                    res, n = r
                total += n
                for body, other, v in res:
                    if len(r) == 4:
                        admit(body, parent, other, v, True)
                    else:
                        admit(body, other, 'merge', v, True)
            if blind:
                todo = [b for b in sorted(states, key=lambda b: states[b][0])[:400] if states[b][3] not in checked][:8*a.jobs]
                checked.update(states[b][3] for b in todo)
                for body, v in zip(todo, pool.map(inplace, todo)):
                    total += 1
                    if v and v[2] < states[body][0] and states[body][5] is not None:
                        s = states.pop(body)
                        perkey.pop(b'!'+v[0], None)
                        admit(body, s[5], s[4][-1], (b'!'+v[0], *v[1:]))
    dt = time.time()-t0
    order = sorted(states, key=lambda b: (states[b][0], len(states[b][4])))
    ranked = [(b, masks[b], states[b][0]) for b in order[:3000]]
    count = max(40, min(300, 1500000//len(root)))
    keep = list(dict.fromkeys(order[:count//2]+lexicase(ranked, count//2, width, rng)))
    saved.write_text(json.dumps({'source': tag, 'states': [[b, states[b][4]] for b in keep if b != root]}))
    report = dict(unit=a.unit, function=name, src=u.path, size=u.size, seconds=round(dt, 1), variants=total, objects=len(perkey),
                  generations=gen, baseline=[*base[2:5], base[6]], blind=blind, seeded=seeded, best=best,
                  **{k+'s': len(v) for k, v in kept.items()},
                  top=[dict(score=states[b][0], bytes=states[b][1], dist=states[b][2], table=states[b][6], edits=states[b][4])
                       for b in order[:20]])
    (work/'report.json').write_text(json.dumps(report, indent=1))
    print(f'{name}: {total} variants, {len(perkey)} distinct objects, {dt:.0f}s, best {best} (from {base[2]}), {sum(refused.values())} invalid refused, '
          + ' '.join(f'{k}s {len(v)}' for k, v in kept.items()))


if __name__ == '__main__':
    background()
    main()
