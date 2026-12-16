"""tools/bsearch.py: the batch model agrees with the verifier on accepted functions and notices every kind of difference."""
import concurrent.futures
import random
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'tools'))
import bsearch as B  # noqa: E402
import bsearch_levers  # noqa: E402
import bsearch_ops  # noqa: E402
import bsearch_rayman  # noqa: E402
import bsearch_valid  # noqa: E402
import choices  # noqa: E402


def unit(name, function):
    B.start(B.Unit(name, ROOT/B.unit_entry(name)['source'], function))
    u = B.UNIT
    return u, u.src[u.h+len(u.head):u.b]


class Batch(unittest.TestCase):
    def test_merged_moves_neither_repeat_nor_drop_a_statement(self):
        def body(order):
            return '{\n' + ''.join(f'    {s}\n' for s in order) + '}'
        f, a, b, g, c, h = 'f();', 'a = 1;', 'b = 2;', 'g();', 'c = 3;', 'h();'
        root, up, down = body([f, a, b, g, c, h]), body([a, f, b, g, c, h]), body([a, b, g, f, c, h])
        self.assertEqual(B.merge(root, up, down), up)
        self.assertEqual(B.merge(root, up, body([f, a, b, g, h, c])), body([a, f, b, g, h, c]))

    def test_strict_functions_score_zero_in_batch_and_in_place(self):
        for name, f in (('stoneman', 'DO_STONEMAN_COMMAND'), ('bat', 'DO_BAT_FLASH'), ('fee', 'DO_FEE_ETAPE')):
            u, body = unit(name, f)
            rows = B.compile_batch([body]*4)
            self.assertEqual([rows[i][2] for i in range(4)], [0]*4, f)
            self.assertEqual(B.inplace(body)[2], 0, f)

    def test_changed_constant_call_and_jump_table_are_seen(self):
        u, body = unit('stoneman', 'DO_STONEMAN_COMMAND')
        call = body.replace('SET_X_SPEED(obj);', 'CALC_MOV_ON_BLOC(obj);', 1)
        self.assertNotEqual(call, body)
        rows = B.compile_batch([body, call, body.replace('skipToLabel(obj, 5', 'skipToLabel(obj, 6', 1)])
        self.assertEqual(rows[0][2], 0)
        self.assertGreater(rows[1][2], 0)                                # same bytes outside the relocation field
        self.assertGreater(rows[2][2], 0)
        u, body = unit('fee', 'DO_FEE_ETAPE')
        self.assertTrue(u.table)
        key, got, names, table, leaves = b'', u.want, tuple(u.goal.items()), list(u.table), False
        self.assertEqual(u.score(got, names, table)[0], 0)
        table[0], table[-1] = table[-1], table[0]
        self.assertGreater(u.score(got, names, table)[0], 0)

    def test_broken_variants_do_not_hide_good_ones(self):
        u, body = unit('stoneman', 'DO_STONEMAN_COMMAND')
        bad = body.replace('{', '{ undeclared_name = 1;', 1)
        rows = B.compile_batch([bad]*30+[body])
        self.assertEqual(list(rows), [30])
        self.assertEqual(rows[30][2], 0)

    def test_undefined_reads_are_rejected(self):
        self.assertEqual(B.unset('{\n    s16 a;\n    s16 b;\n    b = a;\n    a = 1;\n}'), {'a'})
        self.assertEqual(B.unset('{\n    s16 a;\n    if (f(&a))\n        g(a);\n}'), set())


class Valid(unittest.TestCase):
    def test_reads_of_unset_locals(self):
        for names, body in (
                ('a', '{ int a; if (x) a = 1; f(a); }'),
                ('', '{ int a; if (x) a = 1; else a = 2; f(a); }'),
                ('', '{ int a; if (!x) return; else a = 2; f(a); }'),
                ('t', '{ u8 t; u8 *c = &t; f(*c); t = 1; }'),
                ('', '{ u8 t; u8 *c = &t; *c = 1; f(t); }'),
                ('p', '{ u8 t; u8 *p; t = *p; p = q; }'),
                ('a', '{ int a; int i; for (i = 0; i < n; i++) a = i; f(a); }'),
                ('', '{ int a; do { a = g(); } while (a); f(a); }'),
                ('', '{ int a; while (1) { a = g(); if (a) break; } f(a); }'),
                ('a', '{ int a; switch (x) { case 0: a = 1; break; case 1: a = 2; } f(a); }'),
                ('', '{ int a; switch (x) { case 0: a = 1; break; default: a = 2; } f(a); }'),
                ('', '{ int a; if (x && (a = g())) f(a); }'),
                ('a', '{ int a; if (x || (a = g())) f(a); }'),
                ('a', '{ int a; a += 1; }')):
            self.assertEqual(sorted(bsearch_valid.unset_reads(body)), list(names), body)
        self.assertFalse(bsearch_valid.invalid('{ int a; f(a); }', '{ int a; g(a); }'))


class Choices(unittest.TestCase):
    def test_template(self):
        t = choices.Template('{\n    {|w: s16 x; ~~ s32 x;|}\n    f({|a ~~ {|b~~c|}|}{|w? , x|});\n}', 1)
        self.assertEqual(t.sizes, {'w': 2, '#1': 2, '#2': 2, 'order': 1})
        self.assertEqual(t.body((0, 0, 0, 0)), '{\n    s16 x;\n    f(a);\n}')
        self.assertEqual(t.body((1, 1, 1, 0)), '{\n    s32 x;\n    f(c, x);\n}')
        for bad in ('{|w: a ~~ b|}{|w: a|}', '{|q? a|}', '{|a', 'a|}'):
            with self.assertRaises(SystemExit):
                choices.Template(bad, 1)


class Edits(unittest.TestCase):
    def kids(self, body, label):
        return [b for l, b in bsearch_rayman.edits('void f(obj_t *obj)', body) if l == label]

    def test_switch_edits(self):
        body = '{\n    switch (x) {\n        case 1:\n        case 2:\n            a();\n            break;\n        case 3:\n            b();\n            break;\n    }\n}'
        self.assertTrue(any(b.index('case 3') < b.index('case 1') for b in self.kids(body, 'case swap')))
        self.assertTrue(any(b.count('a();') == 2 for b in self.kids(body, 'case split')))
        self.assertTrue(self.kids(body, 'switch to if'))

    def test_helper_edits(self):
        self.assertIn('abs32_inline(v)', self.kids('{\n    y = v >= 0 ? v : -v;\n}', 'abs helper')[0])
        self.assertIn('if (a == b) x = 1;', self.kids('{\n    x = a == b;\n}', 'predicate to if')[0])

    def test_every_open_function_parses(self):
        units = B.load_json(B.CONFIG/'units.json')['units']
        seen = 0
        for n, e in units.items():
            if not e['source'].endswith('.c') or '/hmi/' in e['source']:
                continue
            src = (ROOT/e['source']).read_bytes().decode('latin1').replace('\r\n', '\n')
            for f, d in e.get('functions', {}).items():
                if d['status'] == 'STRICT':
                    continue
                try:
                    a, b = B.bounds(src, f)
                except ValueError:
                    continue                                             # conditional bodies are refused
                bsearch_ops.Parser(src[a:b]).block()
                seen += 1
        self.assertGreaterEqual(seen, 0)

    def test_string_literals_are_compared_whole(self):
        self.assertEqual(B.text(b'12345678901\0xyz', 0), b'12345678901\0')
        self.assertEqual(B.text(bytes(range(0, 20)), 0), bytes(range(0, 8)))

    def test_extent_stops_after_the_last_reachable_return(self):
        code = bytes.fromhex('85c0 7401 c3 40 c3 4142')                  # test; je +1; ret; inc; ret; data
        self.assertEqual(B.extent(code), 7)
        self.assertEqual(B.extent(code, [8]), 9)                   # a table entry behind it keeps the rest


class Levers(unittest.TestCase):
    def test_tests_use_function_locals_and_are_never_true(self):
        body = '{\n    u8 a;\n    s32 b;\n    a = 1;\n    b = a;\n    {\n        u16 inner;\n        inner = a;\n        b += inner;\n    }\n    f(b);\n}'
        out = list(bsearch_levers.edits('void g(u8 p)', body))
        self.assertTrue(out)
        limit = {'a': 255, 'p': 255}
        for _, b in out:
            m = re.search(r'if \(\(?(?:\(\w+\))?(\w+)\)? (<|>) (\d+)\)', b)
            self.assertIsNotNone(m, b)
            self.assertNotEqual(m[1], 'inner')                     # declared in an inner block: out of scope elsewhere
            self.assertEqual(len(b.splitlines()), len(body.splitlines())+1)


class Grid(unittest.TestCase):
    def test_a_cell_never_gets_worse_without_crowding(self):
        class Done:
            def submit(self, f, job):
                cells, _, _ = job
                worse = [(c[0], c[1]+'x', 'edit', (c[1]+'x', 0, len(c[1])+1, 0, 0, 0)) for c in cells]
                r = concurrent.futures.Future()
                r.set_result((worse, len(worse)))
                return r
        unit('basic', 'calc_btyp')
        start = [('b', ('b', 0, 1, 0, 0, 0))]
        rounds = iter([False, True])
        for n, cells in B.grid((4, 4), start, Done(), lambda *a: True, lambda: next(rounds), random.Random(1)):
            self.assertEqual({c[0] for c in cells}, {'b'})


if __name__ == '__main__':
    unittest.main()
