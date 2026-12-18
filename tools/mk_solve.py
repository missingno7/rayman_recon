"""Run ai_decomp's matchkit/solve.py (pinned copy in tools/matchkit) on one open function of Rayman.

  python tools/mk_solve.py UNIT FUNC [--src COPY.c] [--minutes 5] [--jobs 8] [--out build/mk]

Diagnostic only, like bsearch.py: the target is the DOS function from the oracle, every other function of the unit that is
STRICT is protected, and what it finds still goes through tools/adopt.py and tools/verify.py. Writes OUT/UNIT.FUNC.best.c
(the whole unit with the best body), .faithful.c (the best one that is not another program: same calls, globals and constants) and .exact.c when a version passed matchkit's own confirmation, and prints its report:
what the original has and this body does not (another program), and what no version reached.

Addresses: matchkit wants one flat address space. Object 1 is put at 0x10000000 and object 2 at 0x20000000, so the negative
offsets that some object-2 fixups carry cannot collide with code.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import BUILD, ROOT, background                            # noqa: E402
import bsearch as B                                                    # noqa: E402
import image                                                           # noqa: E402
import match                                                           # noqa: E402
import wcc                                                             # noqa: E402
from matchkit.compile import watcom                                    # noqa: E402
from matchkit.solve import solve                                       # noqa: E402
from matchkit.x86.code import original                                 # noqa: E402

BASE = {1: 0x10000000, 2: 0x20000000}
TYPES = {t: t for t in ('s8', 'u8', 's16', 'u16', 's32', 'u32')}


def flat(obj, off):
    return BASE[obj]+off


def problem(unit, func, src):
    ent = B.unit_entry(unit)
    img = image.Image(ent.get('oracle'))
    binds = match.Bindings(img)
    prof = wcc.profile(ent.get('profile', 'game'))
    ent_, base = wcc.install(prof['install'])
    exe = base/ent_['wcc386']['nt']
    path = Path(src or ROOT/ent['source'])
    cc = watcom.Compiler(str(exe), hashlib.sha256(exe.read_bytes()).hexdigest(), tuple(prof['flags']), Path(ent['source']).name,
                         (str(ROOT/'src'), str(ROOT/'src'/'include')), str(BUILD/'tmp'/'mk'))
    fixups = {flat(*s): flat(t[1], t[2]) for s, t in img.fixups.items() if t[1] in BASE}

    def read(at, n):
        for o, b in BASE.items():
            if b <= at < b+len(img.obj[o]):
                return img.obj[o][at-b:at-b+n]
        return b''
    places = {}
    for n, (o, off) in {**binds.lib, **binds.game}.items():
        if o in BASE:
            places[n] = flat(o, off)
    sizes = {}

    def target(name):
        if name not in binds.game or binds.game[name][0] != 1:
            return None
        if name not in sizes:
            try:
                sizes[name] = B.Unit(unit, path, name).size
            except Exception:                                          # not in this unit, or no extent
                sizes[name] = None
        if not sizes[name]:
            return None
        va = binds.game[name][1]
        return original(flat(1, va), sizes[name], img.obj[1][va:va+sizes[name]], fixups, read)
    free = [f for f, d in ent['functions'].items() if (d['status'] if isinstance(d, dict) else d) != 'STRICT']
    return cc, path.read_bytes().decode('latin1').replace('\r\n', '\n'), target, places, free


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('unit')
    ap.add_argument('function')
    ap.add_argument('--src')
    ap.add_argument('--minutes', type=float, default=5)
    ap.add_argument('--jobs', type=int, default=8)
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--out', type=Path, default=BUILD/'mk')
    a = ap.parse_args()
    background()
    cc, source, target, places, free = problem(a.unit, a.function, a.src)
    a.out.mkdir(parents=True, exist_ok=True)
    r = solve(cc, source, a.function, target, types=TYPES, minutes=a.minutes, jobs=a.jobs, seed=a.seed, frame='esp',
              places=places, free=free)
    stem = str(a.out/f'{a.unit}.{a.function}')          # not Path.with_suffix: it would drop the function name
    from matchkit.compile.source import functions
    _, b, e = functions(source)[a.function]

    def whole(text):
        return source[:b]+text.strip('\n')+source[e:] if not text.startswith('@@') else None
    if r.best:
        Path(stem+'.best.c').write_bytes((whole(r.best[0][2]) or r.best[0][2]).encode('latin1'))
    if getattr(r, 'faithful', None):                                   # the first kept best that is not another program
        Path(stem+'.faithful.c').write_bytes((whole(r.faithful[2]) or r.faithful[2]).encode('latin1'))
    if r.exact:
        Path(stem+'.exact.c').write_bytes((whole(r.exact[0][0]) or r.exact[0][0]).encode('latin1'))
    report = dict(function=a.function, unit=a.unit, exact=bool(r.exact), best=r.best[0][0].score if r.best else None, versions=r.versions,
                  seconds=round(r.seconds), finished=r.finished, stall=r.stall, rejected=[w for _, w in r.rejected][:5],
                  faithful=r.faithful[0].score if getattr(r, 'faithful', None) else None, best_facts=getattr(r, 'best_facts', []))
    Path(stem+'.json').write_text(json.dumps(report, indent=1), encoding='utf-8')
    print(json.dumps(report))                                           # one line: the last line of the output is the report


if __name__ == '__main__':
    main()
