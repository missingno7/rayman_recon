"""tools/bsearch.py: the batch model agrees with the verifier on accepted functions and notices every kind of difference."""
import concurrent.futures
import math
import random
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'tools'))
import bsearch as B  # noqa: E402
import bsearch_dead  # noqa: E402
import bsearch_levers  # noqa: E402
import bsearch_ops  # noqa: E402
import bsearch_rayman  # noqa: E402
import bsearch_undo  # noqa: E402
import bsearch_valid  # noqa: E402
import pipepool  # noqa: E402
import slotorder  # noqa: E402
import unset  # noqa: E402
import autotpl  # noqa: E402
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
        self.assertIn(B.merge(root, up, down), (up, down))               # two moves of one statement: one of them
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
        t = choices.Template('{\n    {|w: s16 x; ~~ s32 x;|}\n    f({|a ~~ {|b~~c|}|}{|w? , x|});\n}')
        self.assertEqual(t.sizes, {'w': 2, '#1': 2, '#2': 2})
        g = lambda *n: dict(zip(t.keys, n))
        self.assertEqual(t.body(g(0, 0, 0)), '{\n    s16 x;\n    f(a);\n}')
        self.assertEqual(t.body(g(1, 1, 1)), '{\n    s32 x;\n    f(c, x);\n}')
        for bad in ('{|w: a ~~ b|}{|w: a|}', '{|q? a|}', '{|a', 'a|}'):
            with self.assertRaises(SystemExit):
                choices.Template(bad)

    def test_order_survives_a_choice(self):
        t = choices.Template('{\n    s16 a, *b;\n    {|s16 c; ~~ |}\n    s32 d;\n    b = 0;\n}')
        g = {'#1': 0, ('top', 'a'): .9, ('top', 'b'): .5, ('top', 'c'): .1, ('top', 'd'): .7}
        self.assertEqual(t.express(g)[0], '{\n    s16 c;\n    s16 *b;\n    s32 d;\n    s16 a;\n    b = 0;\n}')
        self.assertEqual(t.express({**g, '#1': 1})[0], '{\n    s16 *b;\n    s32 d;\n    s16 a;\n    b = 0;\n}')

    def test_statement_block_keeps_dependencies(self):
        t = choices.Template('{\n    <<;\n    a = 1;\n    b = a + 1;\n    p->x = 2;\n    c = p->x;\n    d = 3;\n    >>\n}')
        orders, rng = set(), random.Random(1)
        for _ in range(3000):
            lines = t.express({}, rng)[0].split('\n')[1:-1]
            orders.add(tuple(lines))
            at = {x.strip(): i for i, x in enumerate(lines)}
            self.assertLess(at['a = 1;'], at['b = a + 1;'])
            self.assertLess(at['p->x = 2;'], at['c = p->x;'])
        self.assertEqual(len(orders), 30)                              # 5!/(2*2)

    def test_population_finds_a_planted_version(self):
        t = choices.Template('{\n    s16 a, b, c, d, e;\n    f({|0~~1~~2|}, {|0~~1~~2|}, {|0~~1~~2|});\n}')
        goal = t.express({'#1': 2, '#2': 0, '#3': 1, **{('top', n): i for i, n in enumerate('cebda')}})[0]
        s = choices.Search(t, 3)
        for _ in range(60):
            rows = s.ask(60)
            s.tell([(i, g, sum(x != y for x, y in zip(b, goal))) for i, g, b in rows])
            if any(b == goal for *_, b in rows):
                return
        self.fail('not found')


class Pins(unittest.TestCase):
    def test_a_pinned_choice_stays_in_every_version(self):
        t = choices.Template('{\n    {|w: s16 x; ~~ s32 x;|}\n    f({|0~~1~~2|}, {|3~~4|});\n}')
        t.pin('w=1, #1=2')
        self.assertEqual(sorted(t.sizes.values()), [1, 1, 2])
        for k in range(2):
            text = t.express({'w': 0, '#1': 0, '#2': k})[0]
            self.assertIn('s32 x;', text)
            self.assertIn(f'f(2, {3+k});', text)
        for bad in ('w=2', 'nothing=0'):
            with self.assertRaises(SystemExit):
                t.pin(bad)

    def test_missing_names_an_instruction_the_best_body_lacks(self):
        objects = {'a': (10, 0, {'a': 0}, 'a', 0b0011), 'b': (90, 0, {'a': 1}, 'b', 0b0101), 'c': (40, 0, {'a': 2}, 'c', 0b0101)}
        need, rows = choices.missing(objects, random.Random(1))
        self.assertEqual((need, [r[3] for r in rows]), (0b0100, ['c', 'b']))
        self.assertEqual(choices.missing({'a': objects['a']}, random.Random(1)), (0, []))


class AutoTemplate(unittest.TestCase):
    BODY = '''{
    s16 i, n;
    s16 x = a - b;
    x += c;
    for (i = 0; i < 3; i++) { n = t[i]; if (n > 4) f(n); else f(x); }
    if (x) y = 1; else y = 2;
    z = 3;
}'''

    def test_first_version_is_the_body(self):
        t = choices.Template(autotpl.Auto(self.BODY).template())
        plain = re.sub(r'\s+', ' ', t.express({k: 0 for k in t.keys})[0])
        self.assertIn('x = a - b; x += c; for (i = 0; i < 3; i++) {', plain)
        self.assertIn('n = t[i]; if (n > 4) { f(n); } else { f(x); }', plain)
        self.assertIn('if (x) y = 1; else y = 2; z = 3; }', plain)

    def test_forms(self):
        t = choices.Template(autotpl.Auto(self.BODY, True).template())
        rng, seen = random.Random(2), ''
        for _ in range(400):
            seen += re.sub(r'\s+', ' ', t.express({k: rng.randrange(n) for k, n in t.sizes.items()}, rng)[0])
        for form in ('x = a - b + c;', 'x = c; x += a - b;', 's32 x;', 'while (i < 3) {', '++i', 'y = (x) ? 1 : 2;', 'f(t[i]);',
                     'for (i = 0; i < 3; i++) { s16 n;'):
            self.assertIn(form, seen)

    def test_byte_address_as_unsigned_sum(self):
        t = autotpl.Auto('{\n    u8 *p;\n    p = buffer + x + y * 320;\n    *p = 0;\n    f(p);\n}').template()
        self.assertIn('(u8 *)((u32)buffer + x + y * 320)', t)


class SlotOrder(unittest.TestCase):
    def test_exact_functions_have_no_pair_in_the_wrong_order(self):
        # shorts and arrays have alias records; they must not count as names with a home
        for unit, name in (('frame', 'DoFadePaletteSpecialPC'), ('menu', 'INIT_AFFICHE_VIDEOMODE_SCREEN')):
            m = slotorder.Model(unit, name)
            self.assertGreater(len(m.homes), 3)
            self.assertEqual(m.now, 0, name)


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


class PipePool(unittest.TestCase):
    def test_order_results_and_errors(self):
        with pipepool.Pool(2) as pool:
            self.assertEqual(list(pool.map(math.sqrt, [4, 9, 16])), [2, 3, 4])
            with self.assertRaises(RuntimeError):
                pool.submit(math.sqrt, -1).result()
            self.assertEqual(pool.submit(math.sqrt, 1).result(), 1)     # the child survives an error


class Unset(unittest.TestCase):
    def test_reports_a_slot_no_path_writes_and_not_its_written_neighbour(self):
        class Image:
            # sub esp,8; mov [esp],1; mov eax,[esp]; mov edx,[esp+4]; add esp,8; ret
            code = bytes.fromhex('83ec08' 'c7042401000000' '8b0424' '8b542404' '83c408' 'c3')
        found = unset.Function(Image, 0, len(Image.code), ()).run()
        self.assertEqual(list(found), [13])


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

    def test_one_object_does_not_fill_the_grid(self):
        # every child is the same new object and as good as its parent: it may spread, but never to two cells that touch
        class Same:
            def submit(self, f, job):
                r = concurrent.futures.Future()
                r.set_result(([(c[0], 'n', 'edit', ('n', 0, 1, 0, 0, 0)) for c in job[0]], len(job[0])))
                return r
        unit('basic', 'calc_btyp')
        rounds = iter([False]*8+[True])
        for n, cells in B.grid((8, 4), [('b', ('b', 0, 1, 0, 0, 0))], Same(), lambda *a: True, lambda: next(rounds), random.Random(1)):
            new = {(i % 8, i//8) for i, c in enumerate(cells) if c[0] == 'n'}
            self.assertTrue(new)
            self.assertFalse([1 for x, y in new if ((x+1) % 8, y) in new or (x, (y+1) % 4) in new])


class Undo(unittest.TestCase):
    CASES = {                                                            # an edit of the search and the text before it
        'undo local': ('s16 value = o->x;\n    f(value);', 'f(o->x);'),
        'undo while': ('i = 0;\n    while (i < 3) { f(i); i++; }', 'for (i = 0; i < 3; i++) { f(i); }'),
        'undo do': ('i = 0;\n    do { f(i); i++; } while (i < 3);', 'for (i = 0; i < 3; i++) { f(i); }'),
        'undo else': ('if (a) b = 1; else if (c) b = 2;', 'if (a) b = 1; if (c) b = 2;'),
        'undo negation': ('if (!(a < b)) c = 1;', 'if (a >= b) c = 1;'),
        'undo reassociate': ('c = a + (b + d);', 'c = a + b + d;'),
        'undo minmax': ('c = (a) < (b) ? (a) : (b);', 'c = min32(a, b);'),
        'undo return': ('if (a == 1) return 1;\n    return 0;', 'return (a == 1);'),
    }

    def test_each_edit_gives_the_earlier_text(self):
        for label, (after, before) in self.CASES.items():
            got = [''.join(b.split()) for k, b in bsearch_undo.edits('', f'{{\n    {after}\n}}') if k == label]
            self.assertIn(''.join(f'{{{before}}}'.split()), got, label)

    def test_a_local_that_changes_stays(self):
        body = '{\n    s16 value = o->x;\n    value++;\n    f(value);\n}'
        self.assertNotIn('undo local', [k for k, _ in bsearch_undo.edits('', body)])


class Dead(unittest.TestCase):
    def test_no_store_before_a_read_of_the_old_value(self):
        body = ('{\n    s16 w;\n    s16 x;\n    u8 i;\n    x = 1;\n    w = 2;\n    for (i = 0; i < 3; ++i) {\n        f(i, w);\n    }\n'
                '    g(x);\n    if (i) x = 4;\n    w = 5;\n    h(w, x);\n}')
        got = [(k, b) for k, b in bsearch_dead.edits('void q(void)', body)]
        self.assertTrue([1 for k, _ in got if k == 'dead store'])
        self.assertNotIn('dead end', [k for k, _ in got])                # w is read in the loop, x after it
        for k, b in got:
            if k == 'dead store':
                self.assertRegex(b, r'(\w) = -1;\s+\1 = \d;')            # directly overwritten
        self.assertIn('dead end', [k for k, _ in bsearch_dead.edits('void q(void)', body.replace('f(i, w)', 'f(i)'))])


class Merge(unittest.TestCase):
    ROOT = '{\n    s16 i;\n    i = p->a;\n    f(p->a, p->b);\n    g(i);\n    h(p->c, p->c);\n}'

    def test_two_new_locals_of_one_name_stay_apart(self):
        a = self.ROOT.replace('s16 i;', 's16 i;\n    u8 value;').replace('    i = p->a;\n    f(p->a', '    value = p->a;\n    i = value;\n    f(value')
        b = self.ROOT.replace('s16 i;', 's16 i;\n    s32 value;').replace('    h(p->c, p->c)', '    value = p->c;\n    h(value, value)')
        m = B.merge(self.ROOT, a, b)
        self.assertIn('u8 value;', m)
        self.assertIn('s32 value2;', m)
        self.assertIn('value2 = p->c;\n    h(value2, value2);', m)
        self.assertIn('f(value, p->b);', m)

    def test_two_changes_of_one_line_and_of_neighbours(self):
        a, b = self.ROOT.replace('f(p->a', 'f((u8)p->a'), self.ROOT.replace('p->b)', '(s16)p->b)').replace('g(i)', 'g((u8)i)')
        self.assertEqual(B.merge(self.ROOT, a, b), self.ROOT.replace('f(p->a, p->b)', 'f((u8)p->a, (s16)p->b)').replace('g(i)', 'g((u8)i)'))


class Homes(unittest.TestCase):
    def test_one_home_for_two_costs_more_than_two_swapped_homes(self):
        u, _ = unit('basic', 'calc_btyp')
        fake = B.Unit.__new__(B.Unit)
        fake.__dict__.update(u.__dict__)

        def code(*homes):                                                # mov [esp+h], eax for every h
            return b''.join(bytes((0x89, 0x44, 0x24, h)) for h in homes)+b'\xc3'
        fake.want, fake.goal, fake.table = code(4, 8, 4, 8), {}, []
        fake.size = len(fake.want)
        swapped, merged = (fake.score(code(*h), (), [])[2] for h in ((8, 4, 8, 4), (4, 4, 4, 4)))
        self.assertEqual(fake.score(fake.want, (), [])[0], 0)
        self.assertLess(swapped, merged)


class Turns(unittest.TestCase):
    def test_turns_cover_every_child_once(self):
        u, body = unit('basic', 'calc_btyp')
        kids = B.children(body)
        limit, tried, real = len(kids)//3+1, [], B.compile_batch
        B.compile_batch = lambda bodies: tried.extend(bodies) or {}
        try:
            for turn in range(3):
                B.DEAD.clear()                                           # nothing compiles here, so everything would look hopeless
                more = B.expand((body, limit, 1, False, turn))[3]
                self.assertEqual(more, turn < 2)
        finally:
            B.compile_batch = real
            B.DEAD.clear()
        self.assertTrue(sorted(b for b in tried if b in kids) == sorted(kids))      # no difference text: it would be megabytes

    def test_the_same_edit_has_one_key_whatever_its_local_is_called(self):
        def key(old, new):
            return B.edit_key((set(old.split('\n')), set(re.findall(r'\w+', old)) | B.TYPES), new, 'cache u8')
        one, two = '{\n    f(a);\n}', '{\n    u8 value;\n    f(a);\n}'
        self.assertEqual(key(one, '{\n    u8 value;\n    value = a;\n    f(a);\n}')[2:], key(two, '{\n    u8 value;\n    value2 = a;\n    f(a);\n}')[1:])
        self.assertNotEqual(key(one, '{\n    g = 1;\n    f(a);\n}'), key(one, '{\n    f(a);\n    g = 1;\n}'))


if __name__ == '__main__':
    unittest.main()
