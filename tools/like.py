"""Find STRICT C functions whose original code has the same instruction pattern: their source shows a spelling that gives it.
(Idea and normal form from D:/Prog/mdk_recon tools/like.py.)

  python tools/like.py --at FUNC 01a4 4         the 4 instructions at offset 0x1a4 of FUNC, anywhere in STRICT C functions
  python tools/like.py "mov r32, dword ptr \\[mem\\]; inc r32"    a regular expression over the normal form
  python tools/like.py --show FUNC 01a4 12      print the normal form

Normal form: registers r32/r16/r8, stack homes [slot], relocated addresses mem, branch targets L, large numbers imm.
Options: --max N results (8), --ctx N instructions of context (1). Diagnostic only, it proves nothing.
"""
import argparse
import re
import sys
from pathlib import Path

import capstone

sys.path.insert(0, str(Path(__file__).resolve().parent))
import image  # noqa: E402
import match  # noqa: E402
from common import CONFIG, load_json  # noqa: E402

R32 = re.compile(r'\b(e[abcd]x|e[sd]i|ebp)\b')
R16 = re.compile(r'\b([abcd]x|[sd]i|bp)\b')
R8 = re.compile(r'\b[abcd][lh]\b')


def normal(i, sites):
    op = i.op_str
    if i.mnemonic[0] == 'j' or i.mnemonic.startswith('loop'):
        return i.mnemonic+' L'
    if i.mnemonic == 'call' and op.startswith('0x'):
        return 'call f'
    if any(i.address+k in sites for k in range(1, i.size)):
        op = re.sub(r'0x[0-9a-f]+(?=\]|$)', 'mem', op)
    op = re.sub(r'\[esp( [-+] (0x)?[0-9a-f]+)?\]', '[slot]', op)
    op = re.sub(r'0x[0-9a-f]{4,8}', 'imm', op)
    return (i.mnemonic+' '+R8.sub('r8', R16.sub('r16', R32.sub('r32', op)))).strip()


class Corpus:
    def __init__(self):
        self.img = image.Image(None)
        self.game = match.Bindings(self.img).game
        self.code = bytes(self.img.obj[1])
        self.md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)
        self.rows = None
        self.starts = sorted(o for s, o in self.game.values() if s == 1)

    def decode(self, va, size):
        sites = {s+k for s in self.img.fixups_in(1, va, va+size) for k in (0,)}
        ins = list(self.md.disasm(self.code[va:va+size], va))
        return ins, [normal(i, sites) for i in ins]

    def strict(self):
        if self.rows is None:
            self.rows = []
            for unit, e in load_json(CONFIG/'units.json')['units'].items():
                if not e['source'].endswith('.c') or '/hmi/' in e['source']:
                    continue
                for name, d in e.get('functions', {}).items():
                    if d['status'] == 'STRICT' and name in self.game and self.game[name][0] == 1:
                        va = self.game[name][1]
                        end = next((o for o in self.starts if o > va), len(self.code))
                        ins, text = self.decode(va, min(end-va, 12000))
                        self.rows.append((end-va, unit, name, ins, text))
            self.rows.sort(key=lambda r: r[:3])
        return self.rows

    def search(self, want, exact=True):
        """[(size, unit, name, instructions, first, last)], shortest function first."""
        rx = re.compile(r'(?:(?<=; )|^)'+want+r'(?=;|$)' if exact else want)
        out = []
        for size, unit, name, ins, text in self.strict():
            m = rx.search('; '.join(text))
            if m:
                k = '; '.join(text)[:m.start()].count('; ')
                out.append((size, unit, name, ins, k, k+m[0].count('; ')))
        return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('pattern', nargs='?')
    ap.add_argument('--at', nargs=3)
    ap.add_argument('--show', nargs=3)
    ap.add_argument('--max', type=int, default=8)
    ap.add_argument('--ctx', type=int, default=1)
    a = ap.parse_args()
    c = Corpus()
    if a.at or a.show:
        name, off, n = a.at or a.show
        va = c.game[name][1]+int(off, 16)
        seq = c.decode(va, 16*int(n))[1][:int(n)]
        print('; '.join(seq))
        if a.show:
            return
        hits = c.search(re.escape('; '.join(seq)))
    elif a.pattern:
        hits = c.search(a.pattern, False)
    else:
        ap.error('give a pattern, --at or --show')
    print(len(hits), 'STRICT C functions contain it (shortest first)')
    for size, unit, name, ins, k, e in hits[:a.max]:
        print(f'{unit}.{name} ({size} B): '+'; '.join(f'{i.mnemonic} {i.op_str}' for i in ins[max(0, k-a.ctx):e+a.ctx+1]))


if __name__ == '__main__':
    main()
