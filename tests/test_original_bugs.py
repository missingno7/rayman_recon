"""Every undefined read we copy from the original is proven, marked and listed (AGENTS.md, ORIGINAL_BUG rule)."""
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'tools'))
import bsearch_valid  # noqa: E402
from bsearch_edits import bounds  # noqa: E402

UNITS = json.loads((ROOT/'config/units.json').read_text('utf-8'))['units']
CASES = json.loads((ROOT/'config/original_bugs.json').read_text('utf-8'))['functions']


def source(unit):
    return (ROOT/UNITS[unit]['source']).read_text('latin1').replace('\r\n', '\n')


class OriginalBugs(unittest.TestCase):
    def test_every_case_is_marked_with_its_blocker(self):
        for key, case in CASES.items():
            unit, func = key.split('.')
            text = source(unit)
            a, b = bounds(text, func)
            self.assertIn('ORIGINAL_BUG '+case['blocker'], text[a:b], key)
            self.assertIn('| '+case['blocker']+' |', (ROOT/'docs/BLOCKERS.md').read_text('utf-8'))

    def test_no_mark_without_a_case(self):
        marked = {u for u, e in UNITS.items() if e['source'].endswith('.c') and 'ORIGINAL_BUG' in source(u)}
        self.assertEqual(marked, {k.split('.')[0] for k in CASES})

    def test_source_leaves_exactly_the_listed_locals_unset(self):
        for key, case in CASES.items():
            unit, func = key.split('.')
            text = source(unit)
            want = set(case['locals']) if case['kind'] == 'unset' else set()
            self.assertEqual(set(bsearch_valid.unset_reads(text[slice(*bounds(text, func))])), want, key)

    def test_approval_covers_one_function_only(self):
        body = '{ s16 xspeed; s16 other; use(xspeed); use(other); }'
        here = bsearch_valid.approved('worldmap', 'DO_RAYMAN_IN_WLD_MAP')
        self.assertEqual(set(bsearch_valid.invalid(body, here)), {'other'})
        self.assertEqual(set(bsearch_valid.invalid(body, bsearch_valid.approved('worldmap', 'DO_CREDITS'))), {'xspeed', 'other'})

    def test_dos_reads_something_unset_at_the_listed_addresses(self):
        if not (ROOT/'assets').exists():
            self.skipTest('needs the original')
        import unset
        for key, case in CASES.items():
            if case['kind'] != 'unset':                                  # an indexed read past the end: proven by hand, docs/BLOCKERS.md
                continue
            unit, func = key.split('.')
            found = unset.report(unit, func)
            for site in case['sites']:
                self.assertIn(int(re.sub('^1:', '', site), 16), found, f'{key} {site}')


if __name__ == '__main__':
    unittest.main()
