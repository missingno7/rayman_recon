"""List the registers that a function takes from the compiler's rotating lists, in the order of the requests.

  python tools/rovers.py UNIT FUNC [COPY.c]

A value that only passes through a register (a pushed variable, a compared or converted load) gets the next free register of a list
that all these requests of one width share: A, D, B, C, SI, DI for 16 and 32 bits, AL, AH, DL, DH, BL, BH, CL, CH for 8 bits. The list
moves on before it looks, skips registers that are live, and starts with its first one (docs/COMPILER.md "Byte-register rover").
So a wrong register of that kind is never local: count how many requests the original must have had before it. The order follows the
blocks as the compiler built them, which is also why a statement or a test in another place changes registers far away.
Uses one compiler trace (tools/cgtrace.py). Diagnostic only.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bsearch as B  # noqa: E402
from common import ROOT  # noqa: E402
from explain import ir  # noqa: E402
from slotorder import trace  # noqa: E402

BITS = ((2, 'al'), (1, 'ah'), (8, 'bl'), (4, 'bh'), (0x20, 'cl'), (0x10, 'ch'), (0x80, 'dl'), (0x40, 'dh'), (0x100, 'si'), (0x200, 'di'))
WIDE = {3: 'ax', 0xc: 'bx', 0x30: 'cx', 0xc0: 'dx', 0x100: 'si', 0x200: 'di'}


def register(mask, width):
    low = mask & 0x3ff
    if width:
        return ('e' if width == 2 else '')+WIDE.get(low, hex(mask))
    return next((n for b, n in BITS if low == b), hex(mask)) if mask else '-'


def requests(tr):
    """[(width class, register, registers excluded as live, instruction)] in the order of the requests."""
    out = []
    for e in tr['rover']:
        w = e['kind']//2
        out.append((w, register(e['chosen'], w), [register(c, w) for c in e['choices'][:8] if c & e['except_regs'] and c & 0x3ff], ir(e['instruction'])))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('unit')
    ap.add_argument('function')
    ap.add_argument('copy', nargs='?')
    a = ap.parse_args()
    text = Path(a.copy or ROOT/B.unit_entry(a.unit)['source']).read_bytes().decode('latin1').replace('\r\n', '\n')
    count = {}
    for w, reg, busy, what in requests(trace(a.unit, a.function, text)):
        count[w] = count.get(w, 0)+1
        print(f'{(8, 16, 32)[w]:2} bits  #{count[w]:<3} {reg:4} busy {",".join(busy) or "-":24} {what}')


if __name__ == '__main__':
    main()
