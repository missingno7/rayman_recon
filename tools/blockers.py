"""Regenerate the unmatched-function inventory, using the existing diagnostic tools.

Run from the repository root (also works after moving this file to tools/):
  python tools/blockers.py --jobs 12
  python tools/blockers.py --out build/blockers --jobs 12

All generated files, compiler TMPs, and focused traces stay under --out. Source,
bindings, original binaries and verifier rules are never modified. The compact
cache is keyed by source/include/tool/config content. --fresh ignores it.
Categories are overlapping diagnostic hypotheses, NOT semantic bug verdicts.
"""
from __future__ import annotations

import argparse
import bisect
import collections
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import traceback

sys.dont_write_bytecode = True
ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'config/units.json').is_file())
sys.path.insert(0, str(ROOT / 'tools'))
GAME_END = 0x6fbe6
CATEGORIES = ('COMPUTATION EQUIVALENT_LOWERING ALLOCATION HOMES LOCAL_IDENTITY SELECTION '
              'SCHEDULING CONTROL_FLOW SWITCH_LOWERING INLINE_HELPER LAYOUT RECON_ERROR TOOL_LIMIT').split()
SCHEMA = 1
AUDIT_SAMPLES = [
    ('deter_num_let', 'RET 1:0f192, then one NOP. The reference at 1:0efc7 is to CODE-prefix 1:0d070; ours resolves to 1:0d0a8. Semir\'s nearby-data names and memory-order clue are secondary to placement.'),
    ('DO_BBL_COMMAND', 'RET 1:10f37. Five ordinary byte differences coexist with fixup-site drift and four aligned differences. The SUB around 1:10dd5 moves and the sprite-table base changes EDX/EBX; semir is exact locally.'),
    ('DO_BBMONT_ATTER', 'RET 1:1152e, NOP 1:1152f, then 14 relocation dwords at 1:11530..11567 belonging to DO_BBMONT_COMMAND. Ten entries fail, with several distinct target deltas; no single uniform-size explanation.'),
    ('CalcTab', 'MOV EBX,0xbca1af28 at 1:13f70 versus ours 0xbca1af25; high half 0x3fbaf286 at 1:13f75 agrees. RET 1:13fd9 followed by two-byte MOV EAX,EAX padding. Semir\'s loop-carried clue ultimately names this real literal difference (docs/COMPILER.md conversion-grid anomaly).'),
    ('bonus_fall', 'RET 1:1735c; three-byte LEA padding; seven relocation dwords from 1:17360. All seven fail. collision_briques has compiler-steered case group order (src/breakout.c); label identity is not established by the alignment, so no qualified cascade credit.'),
    ('dos_allocate_conventional_block', 'DOS stores [ECX]=EDX at 1:564b9 before loading AX at 1:564bb; ours reverses that order. Both instructions exist: semir return:memory_order is an alias/order clue, not a missing-store finding. Explain identifies an illegal schedule for our captured DAG.'),
    ('effect_helper_34760', 'RET 1:34872, one NOP, then 12 relocation dwords at 1:34874..348a3 owned by effect_helper_348a4. All 12 fail. Linear disasm.py renders these dwords as bogus OUT/arithmetic instructions; CFG code size is 275, extent 324.'),
    ('do_fade', 'RET 1:2c6b9 plus two-byte MOV EAX,EAX padding. The palette body includes CLI / REP OUTSB / STI (1:2c699..2c6a0); semir reports UNKNOWN with six unsupported occurrences across both sides. Focused tracing now succeeds despite do_fade/DO_FADE names.'),
    ('RAY_RESPOND_TO_UP', 'RET 1:5e52b immediately followed by seven relocation dwords at 1:5e52c..5e547 owned by RAY_RESPOND_TO_DIR. All seven fail, body alignment has zero differences, and semir is exact locally.'),
    ('setvol', 'RET 1:62e71 plus two-byte MOV EAX,EAX padding. At 1:62e3c..62e48 the table-base/register/order changes match the inventory\'s seven aligned differences and 24 byte differences. Semir is exact locally; tracing refuses the extra snd_sqrt_table data public.'),
    ('DO_BBMONT_COMMAND', 'RET 1:1204f; all 2792 extent bytes are reachable code. The first changed JE displacement at 1:1177a is downstream layout, not the semir clue. DOS really stores AL to 2:3fab2 at 1:12028; the extra-effect clue at block 1:12018 cannot mean that this store is absent from DOS. CFG alignment is ambiguous.'),
    ('SaveScreen', 'RET 1:2831e followed by one NOP. The MOV ECX,16000 at 1:282cf moves across the port setup in ours: 10 byte differences, two aligned gaps, 115 code bytes in a 116-byte extent. Semir is exact locally; explain captures a schedule window.'),
    ('effect_helper_348a4', 'RET 1:34d87 ends 1252 code bytes; 88 trailing non-code initializer/data bytes precede the next bound function. The bound extent is 1340. Explain uses candidate length 1074 as its DOS end, missing 178 real code bytes as well as that data. The inventory uses the full global bound extent and CFG code size.'),
]


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.new')
    tmp.write_text(json.dumps(value, indent=1, ensure_ascii=True) + '\n', encoding='utf-8')
    tmp.replace(path)


def addr(s):
    o, a = s.split(':')
    return int(o), int(a, 16)


def fmt(a):
    return f'1:{a:05x}'


def units():
    return read(ROOT / 'config/units.json')['units']


def is_hmi(u):
    return u['source'].replace('\\', '/').startswith('src/hmi/')


def fingerprint(unit):
    """Include the entire quoted include closure and diagnostic implementation."""
    import explain
    u = units()[unit]
    src = ROOT / u['source']
    files = [src] + explain.included_files(src)
    # Other units' status promotions do not affect this TU's code or analysis.
    # Binding/oracle/toolchain configuration remains global evidence.
    files += [p for p in (ROOT / 'config').glob('*.json') if p.name != 'units.json']
    files += [ROOT/'tools'/f for f in ('census.py', 'match.py', 'omf.py', 'semir.py', 'explain.py',
                                      'cgtrace.py', 'wcc.py', 'common.py', 'image.py', 'scheduler.py', 'seed.py')]
    files += list((ROOT / 'build/oracles' / u.get('oracle', 'gog_v121_us')).glob('libsyms.json'))
    files += [Path(__file__).resolve()]
    import capstone
    h = hashlib.sha256((sys.version + capstone.__version__ + json.dumps(u, sort_keys=True)).encode())
    for p in sorted(set(files)):
        h.update(str(p).encode() + b'\0' + p.read_bytes() + b'\0')
    return h.hexdigest()


def init_tools(work):
    import census
    import explain
    import match
    import omf
    import semir
    import wcc
    work.mkdir(parents=True, exist_ok=True)
    wcc.BUILD = work
    census.OUT = work
    sys.setrecursionlimit(20000)
    return census, explain, match, omf, semir, wcc


def decode_reachable(side):
    """Unnormalised CFG decoding: retain jumps/epilogues, exclude tables/padding.

    Unlike semir.build_cfg this does not remove jumps while merging blocks or
    duplicate shared RETs. Switch entry bounds use the same policy as semir.
    External/shared tails are explicitly excluded from the owned code size.
    """
    import capstone as C
    import semir
    todo = [(side.entry, None)]
    ins, tables, limits, visited = {}, {}, [], set()
    while todo:
        a, bound = todo.pop()
        last_cmp = None
        while side.lo <= a < side.hi and a not in visited:
            visited.add(a)
            i = side.decode(a)
            if not i or a + i.size > side.hi:
                limits.append('undecodable/truncated instruction at ' + hex(a))
                break
            ins[a] = i
            nxt = a + i.size
            if i.mnemonic == 'cmp' and len(i.operands) == 2 and i.operands[1].type == C.CS_OP_IMM:
                last_cmp = i.operands[1].imm
            elif not i.group(C.CS_GRP_JUMP):
                last_cmp = None
            if i.group(C.CS_GRP_JUMP):
                op = i.operands[0]
                if op.type == C.CS_OP_IMM:
                    t = side.jump_target(i)
                    if t[0] == 'code':
                        todo.append((t[1], bound))
                elif i.mnemonic == 'jmp' and op.type == C.CS_OP_MEM and op.mem.index and op.mem.scale == 4:
                    tbl = side.table_addr(a + i.disp_offset) if i.disp_offset else None
                    count = bound + 1 if bound is not None and 0 <= bound < 512 else None
                    ts = semir.table_targets(side, tbl, side.lo, side.hi, count) if tbl is not None else []
                    tables[a] = dict(address=tbl, entries=len(ts), bounded=count is not None)
                    if not ts:
                        limits.append('unresolved indirect switch at ' + hex(a))
                    for t in ts:
                        if isinstance(t, int):
                            todo.append((t, None))
                else:
                    limits.append('unresolved indirect jump at ' + hex(a))
                if i.mnemonic == 'jmp':
                    break
                bound = last_cmp if last_cmp is not None else bound
                todo.append((nxt, bound))
                break
            if i.group(C.CS_GRP_RET) or i.mnemonic in ('hlt', 'iretd', 'iret'):
                break
            a = nxt
    return sorted(ins.values(), key=lambda i: i.address), tables, sorted(set(limits))


def code_measure(ins, lo):
    import census
    spans = {(i.address, i.address + i.size) for i in ins}
    return dict(code_size=sum(b-a for a, b in spans if not census.is_pad(next(i for i in ins if i.address == a))),
                reachable_size=sum(b-a for a, b in spans),
                code_span=max((b-lo for a, b in spans), default=0),
                instruction_count=len(ins))


def relative_instruction(i, lo):
    """Disassemble at function-relative coordinates for comparable branches."""
    import capstone
    md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)
    md.detail = True
    return next(md.disasm(bytes(i.bytes), i.address-lo))


def owner_at(offset, rows, oracle=False):
    candidates = [(addr(r['oracle'])[1] if oracle else r['seg_offset'], r['function'])
                  for r in rows if r.get('oracle')]
    earlier = [(a, n) for a, n in candidates if a <= offset]
    return max(earlier)[1] if earlier else None


def helper_candidates(oi, ci, source_body, start):
    """Instruction signatures from the documented ORIGINAL_INLINE helpers.

    No opcode blobs, no automatic new helper acceptance. An absent signature is
    merely a source-shape hypothesis, including when plain C selected it before.
    """
    patterns = {
        'abs32_inline': [('test', 'eax, eax'), ('jge', None), ('neg', 'eax')],
        'ashr16': [('test', 'ax, ax'), ('js', None), ('sar', 'ax, cl'), ('jmp', None),
                   ('neg', 'ax'), ('sar', 'ax, cl'), ('neg', 'ax')],
        'ashr32_inline': [('test', 'eax, eax'), ('je', None), ('sar', 'eax, cl'), ('jmp', None),
                         ('neg', 'eax'), ('sar', 'eax, cl'), ('neg', 'eax')],
        'sgn': [('cmp', 'eax, 0'), ('je', None), ('mov', 'eax, 1'), ('jg', None), ('neg', 'eax')],
        'inrange': [('cmp', 'eax, ebx'), ('jl', None), ('cmp', 'eax, ecx'), ('jg', None),
                    ('mov', 'eax, 1'), ('jmp', None), ('xor', 'eax, eax')],
        'min32': [('cmp', 'eax, ebx'), ('jle', None), ('mov', 'eax, ebx')],
        'max32': [('cmp', 'eax, ebx'), ('jge', None), ('mov', 'eax, ebx')],
        'add_row320': [('shl', 'ebx, 6'), ('add', 'eax, ebx'), ('shl', 'ebx, 2'), ('add', 'eax, ebx')],
        'fill': [('mov', 'eax, 0'), ('mov', 'ecx, 0x3e80'), ('rep stosd', None)],
        'fill_cld': [('cld', None), ('xor', 'eax, eax'), ('mov', 'ecx, 0x3e80'), ('rep stosd', None)],
        'copy': [('cld', None), ('mov', 'eax, ecx'), ('and', 'ecx, 3'), ('je', None),
                 ('rep movsb', None), ('mov', 'ecx, eax'), ('shr', 'ecx, 2'), ('rep movsd', None)],
        'copy_guarded': [('cld', None), ('mov', 'eax, ecx'), ('and', 'ecx, 3'), ('je', None),
                         ('rep movsb', None), ('mov', 'ecx, eax'), ('shr', 'ecx, 2'), ('je', None), ('rep movsd', None)],
    }
    def sites(ins, pat):
        return [ins[k].address for k in range(len(ins)-len(pat)+1)
                if all(ins[k+j].mnemonic == m and (s is None or ins[k+j].op_str == s)
                       and (j == 0 or ins[k+j-1].address+ins[k+j-1].size == ins[k+j].address)
                       for j, (m, s) in enumerate(pat))]
    result = []
    for name, p in patterns.items():
        osites, csites = sites(oi, p), sites(ci, p)
        if len(osites) > len(csites):
            result.append(dict(helper=name, dos_sites=[fmt(start+a) for a in osites],
                               dos_count=len(osites), candidate_count=len(csites),
                               explicit_source_uses=len(re.findall(r'\b'+name+r'\s*\(', source_body)),
                               evidence='HYPOTHESIS: signature deficit; no new helper gate proven'))
    return result


def unit_worker(name, destination):
    work = destination.parent / ('tmp-unit-' + name)
    census, explain, match, omf, semir, wcc = init_tools(work)
    unit = units()[name]
    source = ROOT / unit['source']
    key = fingerprint(name)
    targets = {f for f, e in unit['functions'].items() if e['status'] != 'STRICT'}
    orc = census.Oracle()
    # census.Oracle.starts also contains CODE *data* (e.g. snd_sqrt_table).
    # The requested extent is explicitly next bound FUNCTION, not next symbol.
    function_starts = sorted({addr(e['addr'])[1] for e in read(ROOT/'config/symbols.json')['gog_v121_us']['functions'].values()
                              if addr(e['addr'])[0] == 1} | {a[1] for a in orc.binds.lib.values() if a[0] == 1})
    prof = wcc.profile(unit['profile'])
    obj = work / 'unit.obj'
    before = hashlib.sha256(source.read_bytes()).hexdigest()
    try:
        rc, log = wcc.build(source, obj, prof['flags'], prof['install'])
        if rc:
            raise RuntimeError('compile failed: ' + log[-2000:])
        result = []
        text = source.read_text(encoding='latin1')
        callees = semir.CalleeModel(orc)
        for mod in omf.load(obj):
            rows = match.verify_object(orc.img, mod)
            bases = semir.seg_bases(rows)
            binds = match.Bindings(orc.img)
            for r in rows:
                if r['function'] not in targets:
                    continue
                f = r['function']
                if not r.get('oracle'):
                    raise ValueError(f + ': no binding')
                start = addr(r['oracle'])[1]
                k = bisect.bisect_right(function_starts, start)
                end = function_starts[k] if k < len(function_starts) else len(orc.img.obj[1])
                if not is_hmi(unit):
                    end = min(end, GAME_END)
                extent = end-start
                cside = semir.CandSide(orc, mod, r, bases)
                cside.fbase = start-r['seg_offset']
                oside = semir.OracleSide(orc, start, max(extent, r['size']))
                oside.hi = end  # use exact next bound start, never the tools' heuristic cap
                oins, otables, olimits = decode_reachable(oside)
                cins, ctables, climits = decode_reachable(cside)
                ometric, cmetric = code_measure(oins, start), code_measure(cins, cside.lo)
                ci = [relative_instruction(i, cside.lo) for i in cins]
                oi = [relative_instruction(i, start) for i in oins]
                # Resolve candidate references using only candidate bindings (same helper as explain.py).
                linked = explain.relocated_code(mod, r, binds)
                linked_ins = {}
                for i in ci:
                    parsed = list(census.MD.disasm(linked[i.address:i.address+i.size], i.address))
                    if parsed:
                        linked_ins[i.address] = parsed[0]
                ci = [linked_ins.get(i.address, i) for i in ci]
                pairs = explain.align(ci, oi)
                diffs = [(c, o, a) for c, o, a in pairs
                         if c is None or o is None or (c.mnemonic, c.op_str, c.size) != (o.mnemonic, o.op_str, o.size)]
                alignment = [dict(candidate_offset=c.address if c else None,
                                  dos_address=fmt(start+o.address) if o else None,
                                  candidate=(c.mnemonic+' '+c.op_str) if c else None,
                                  dos=(o.mnemonic+' '+o.op_str) if o else None,
                                  alignment=a) for c, o, a in diffs]
                fc = census.candidate_features(orc, mod, r)
                fo, census_extent = orc.oracle_features(start, r['size'])
                tag = census.classify(fc, fo, r.get('byte_diffs', 0), r['problems']+r['unverified'])
                try:
                    semantic = semir.compare_function(oside, cside, callees, rw=semir.ret_width(text, f)) if r['size'] else dict(verdict='UNKNOWN', error='empty extent')
                except Exception as exc:
                    semantic = dict(verdict='UNKNOWN', error=type(exc).__name__+': '+str(exc)[:700])
                semir._kmemo.clear()
                semir._smemo.clear()
                # Every CODE relocation outside actual instructions is a table/data entry.
                occupied = {a for i in cins for a in range(i.address, i.address+i.size)}
                data_refs = []
                for ref in r['references']:
                    if ref['self_rel'] or not ref.get('oracle_target', '').startswith('1:'):
                        continue
                    if cside.lo+ref['site'] in occupied:
                        continue
                    actual = (start-cside.lo+ref['field']+ref['disp']) & 0xffffffff
                    otgt = addr(ref['oracle_target'])[1]
                    data_refs.append(dict(site=ref['site'], dos_site=fmt(start+ref['site']),
                                          candidate_target=fmt(actual), dos_target=fmt(otgt),
                                          candidate_owner=owner_at(ref['field']+ref['disp'], rows),
                                          owner=owner_at(otgt, rows, True),
                                          delta=actual-otgt, failed='verified_by' not in ref))
                # Detect intra-TU rel32 drift even without fixups (H13's wider carrier criterion).
                drift_fields = set()
                drift_refs = []
                for c, o, _ in diffs:
                    if (c and o and c.address == o.address and c.size == o.size and c.mnemonic == o.mnemonic
                            and c.mnemonic in ('call', 'jmp') and c.size == 5
                            and c.operands[0].type == o.operands[0].type == 2):
                        ct = (cside.lo+c.operands[0].imm) & 0xffffffff
                        ot = (start+o.operands[0].imm) & 0xffffffff
                        cn, on = owner_at(ct, rows), owner_at(ot, rows, True)
                        cr = next((q for q in rows if q['function'] == cn), None)
                        rr = next((q for q in rows if q['function'] == on), None)
                        if cn == on and cr and rr and ct == cr['seg_offset'] and ot == addr(rr['oracle'])[1]:
                            drift_fields.update(range(c.address+1, c.address+5))
                            drift_refs.append(dict(site=c.address+1, owner=on, kind='same-TU rel32 public'))
                masked = {a for ref in r['references'] for a in range(ref['site'], ref['site']+4)}
                raw = bytes(cside.data[cside.lo:cside.hi])
                original = orc.img.obj[1][start:start+r['size']]
                unexplained_bytes = [i for i in range(len(raw)) if i not in masked|drift_fields and raw[i] != original[i]]
                failures = r['problems']+r['unverified']
                # Reference-only requires identical ordinary bytes and no fixup/type/coverage failure.
                ref_only = not unexplained_bytes and all(('off32 -> seg:' in p or 'segment _TEXT reference disagrees' in p
                                                         or '-> _TEXT prefix' in p or '-> seg:_TEXT' in p
                                                         or 'contents not verified' in p) for p in failures)
                body_range = __import__('seed').find_function(text, f)
                body = text[body_range[0]:body_range[1]] if body_range else ''
                rec = dict(unit=name, function=f, source=unit['source'], profile=unit['profile'],
                           recorded_status=unit['functions'][f]['status'], match_status=r['status'],
                           dos_address=r['oracle'], dos_extent=extent, dos_end=fmt(end),
                           dos_code_size=ometric['code_size'], dos_code_span=ometric['code_span'],
                           dos_reachable_bytes=ometric['reachable_size'], our_size=r['size'],
                           our_code_size=cmetric['code_size'], our_code_span=cmetric['code_span'],
                           differing_bytes=r.get('byte_diffs'), first_diff=r.get('first_diff'),
                           bytes_equal=r.get('byte_diffs') == 0,
                           relocated_extent_equal=len(linked) == extent and linked == orc.img.obj[1][start:end],
                           aligned_instruction_differences=len(alignment), alignment_differences=alignment,
                           instruction_alignment={str(c.address): fmt(start+o.address) for c, o, a in pairs
                                                  if c and o and a == 'shape'},
                           census_tag=tag, census_extent=census_extent,
                           census_features=dict(frame=[fc['frame'], fo['frame']], jcc=[fc['jcc'], fo['jcc']],
                                                calls_missing=list((collections.Counter(fo['calls'])-collections.Counter(fc['calls'])).elements()),
                                                calls_extra=list((collections.Counter(fc['calls'])-collections.Counter(fo['calls'])).elements()),
                                                fields_missing=sorted(set(fo['fields'])-set(fc['fields'])),
                                                fields_extra=sorted(set(fc['fields'])-set(fo['fields']))),
                           semir=semantic, explain={}, carrier=bool(ref_only and (failures or drift_refs)),
                           carrier_owners=sorted({t['owner'] for t in data_refs if t['failed'] and t['owner']}
                                                 | {t['owner'] for t in drift_refs}),
                           reference_failures=failures, failing_table_entries=sum(t['failed'] for t in data_refs),
                           table_entries=data_refs, internal_reference_drifts=drift_refs,
                           quality=unit['functions'][f].get('quality', 'NATURAL'),
                           helper_candidates=helper_candidates(oi, ci, body, start),
                           switch_tables=dict(dos=list(otables.values()), candidate=list(ctables.values())),
                           limitations=olimits+climits,
                           verifier=r)
                if orc.extent(start) != end:
                    rec['limitations'].append(f'census next-symbol boundary {fmt(orc.extent(start))} differs from next function {fmt(end)} (CODE data bindings)')
                if census_extent != extent:
                    rec['limitations'].append(f'census extent heuristic returned {census_extent}, exact bound extent {extent}')
                if not ref_only and r.get('byte_diffs') == 0:
                    rec['limitations'].append('zero non-fixup differences but reference failure is not established as layout-only')
                result.append(rec)
        if hashlib.sha256(source.read_bytes()).hexdigest() != before or fingerprint(name) != key:
            raise RuntimeError('inputs changed during measurement')
        if {r['function'] for r in result} != targets:
            raise ValueError('compiled function set differs from requested set')
        write(destination, dict(key=key, source_sha256=before, records=result))
    finally:
        shutil.rmtree(work, ignore_errors=True)


def trace_worker(name, function, destination):
    import cgtrace
    import explain
    work = destination.parent / ('tmp-trace-' + name + '-' + function)
    trace_dir = work / 'capture'
    init_tools(work)
    u = units()[name]
    src = ROOT / u['source']
    key = fingerprint(name)
    result = dict(status='UNTRACEABLE', mechanisms={}, key=key)
    try:
        manifest = cgtrace.trace(src, trace_dir, u['profile'], function, schedule=True, focus=True)
        captured = read(trace_dir / (function+'.json'))
        report = explain.explain_object(trace_dir / 'observed.obj', function, captured, u.get('oracle'))
        counts = collections.Counter(f['mechanism'] for d in report['differences'] for f in d['findings'])
        examples = collections.defaultdict(list)
        for d in report['differences']:
            for f in d['findings']:
                if len(examples[f['mechanism']]) < 2:
                    examples[f['mechanism']].append(dict(candidate_offset=d['candidate_offset'], dos_address=d['dos_address'],
                                                        confidence=f['confidence'], detail=f['detail'][:900]))
        if report.get('schedule'):
            counts['schedule'] = len(report['schedule'])
        result = dict(status='TRACED', mechanisms=dict(counts), mechanism_examples=dict(examples),
                      schedule=report.get('schedule', []), extent=report['extent'],
                      whole_omf_equal=manifest['whole_omf_equal'], observed_omf_sha256=manifest['omf_sha256'],
                      aligned_instruction_differences=len(report['differences']),
                      capture_disk_bytes=sum(p.stat().st_size for p in trace_dir.rglob('*') if p.is_file()),
                      limitations=report['limitations'], key=key)
    except Exception as exc:
        result['error'] = type(exc).__name__ + ': ' + str(exc)[:1600]
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if fingerprint(name) != key:
        result = dict(status='UNTRACEABLE', mechanisms={}, error='inputs changed during observation', key=key)
    write(destination, result)


def classify(r):
    evidence = {}
    def add(cat, reason, level='HYPOTHESIS'):
        evidence.setdefault(cat, []).append(dict(level=level, reason=reason))
    m = r['explain'].get('mechanisms', {})
    v = r['semir'].get('verdict')
    fd = r['semir'].get('first_difference', {})
    if v == 'MISMATCH' and not r['carrier']:
        add('COMPUTATION', 'semir first difference: '+str(fd.get('kind'))+'; computational-IR disagreement, not a behaviour-error certificate', 'PROVEN diagnostic')
        if fd.get('kind') in ('terminator', 'join') or fd.get('kind', '').startswith(('effect', 'branch')):
            add('CONTROL_FLOW', 'block alignment/effect placement may explain semir clue')
        if 'memory_order' in fd.get('kind', ''):
            add('SCHEDULING', 'semir equal only when intervening stores are ignored; alias model also possible')
            add('TOOL_LIMIT', 'semir conservative alias/memory-history clue', 'PROVEN limitation')
    elif v == 'MISMATCH' and r['carrier']:
        add('TOOL_LIMIT', 'semir computational clue occurs in a reference-only carrier; resolve placement before interpreting it', 'PROVEN diagnostic limitation')
    if v == 'EXACT_LOCAL_EQUIVALENT' and r['aligned_instruction_differences'] and not r['carrier']:
        add('EQUIVALENT_LOWERING', 'semir local effects agree under its recorded assumptions', 'STRONG')
    if any(x in m for x in ('colour tie', 'colour decision', 'byte/word rover', 'Score substitution')) or r['census_tag'] == 'REGALLOC':
        add('ALLOCATION', 'explain register mechanisms: '+', '.join(x for x in m if x in ('colour tie', 'colour decision', 'byte/word rover', 'Score substitution'))+'; census '+r['census_tag'])
    regs = r'\b(?:e?[abcd]x|[abcd][lh]|e?[sd]i|e?bp|e?sp)\b'
    if any(d['alignment'] == 'shape' and d['candidate'] and d['dos']
           and re.findall(regs, d['candidate']) != re.findall(regs, d['dos']) for d in r['alignment_differences']):
        add('ALLOCATION', 'aligned machine operands use different registers; upstream source cause remains open', 'PROVEN symptom')
    if 'home-sort order' in m or r['census_tag'] == 'FRAME':
        add('HOMES', 'stack displacement/frame or captured home-sort disagreement')
    if any(x in m for x in ('colour tie', 'home-sort order')):
        add('LOCAL_IDENTITY', 'backend record identity/order is a possible upstream cause of the observed tie/home choice')
    if 'selection' in m or r['census_tag'] == 'TYPE_WIDTH':
        add('SELECTION', 'machine selection/width difference; source cause remains open')
    if 'schedule' in m:
        add('SCHEDULING', 'explain identified reordered machine windows with scheduler DAG analysis')
    if r['census_features']['jcc'][0] != r['census_features']['jcc'][1] or r['semir'].get('cfg_problems'):
        add('CONTROL_FLOW', 'conditional count or CFG alignment differs')
    if r['switch_tables']['dos'] or r['switch_tables']['candidate']:
        if not r['carrier'] and r['aligned_instruction_differences']:
            add('SWITCH_LOWERING', 'indirect switch present; dispatch/case/source order is a candidate cause')
    if r['helper_candidates']:
        add('INLINE_HELPER', 'documented helper signature deficit: '+', '.join(x['helper'] for x in r['helper_candidates']))
    if r['carrier'] or r['failing_table_entries'] or r['internal_reference_drifts']:
        add('LAYOUT', 'intra-object reference/table target placement differs', 'PROVEN diagnostic')
    if r['census_tag'].startswith('DIFF_') or r['census_tag'] == 'TYPE_WIDTH':
        add('RECON_ERROR', 'census '+r['census_tag']+' suggests inspecting type/ABI/bindings; false clues are documented')
    if (r['explain'].get('status') != 'TRACED' or v in ('UNKNOWN', 'STRUCTURALLY_SIMILAR')
            or r['semir'].get('cfg_problems') or any(r['semir'].get('unaligned', []))
            or any('stack addresses escape' in a for a in r['semir'].get('assumptions', []))
            or r['limitations'] or r['semir'].get('unsupported_instructions', 0)):
        add('TOOL_LIMIT', 'untraced/unsupported/unaligned/extent-limited diagnostic; inspect limitations', 'PROVEN limitation')
    if not evidence:
        add('TOOL_LIMIT', 'cause not isolated by these diagnostics', 'OPEN')
    r['cause_categories'] = [c for c in CATEGORIES if c in evidence]
    r['cause_evidence'] = evidence


def cascades(records):
    """Conservative dependencies; no object/layout rewriting or synthetic STRICT.

    Tables qualify only when every entry maps in order to the owner's aligned
    instruction with the same label identity. A repeated-target partition alone
    is insufficient. Multi-owner dependencies are an AND, never double credited.
    """
    by = {(r['unit'], r['function']): r for r in records}
    for r in records:
        owners = set(r['carrier_owners'])
        safe = r['carrier'] and bool(owners)
        reasons = []
        for t in r['table_entries']:
            if t['candidate_owner'] != t['owner'] or not t['owner']:
                safe = False
                reasons.append('table owner/order differs')
                continue
            owner = by.get((r['unit'], t['owner']))
            if not owner:
                safe = False
                reasons.append('owner is STRICT or outside inventory; placement cause unresolved')
                continue
            co = addr(t['candidate_target'])[1] - addr(owner['dos_address'])[1]
            oo = t['dos_target']
            # Candidate target is expressed at the CARRIER base. Correct to owner's own placement.
            ov = owner['verifier']
            cv = r['verifier']
            co += (addr(owner['dos_address'])[1]-ov['seg_offset']) - (addr(r['dos_address'])[1]-cv['seg_offset'])
            # Exact unchanged instructions aren't in difference list: store the full alignment map below.
            mapped = owner.get('instruction_alignment', {}).get(str(co))
            if mapped != oo:
                safe = False
                reasons.append('table label identity not established by instruction alignment')
        if r['reference_failures'] and not any(t['failed'] for t in r['table_entries']):
            safe = False
            reasons.append('non-table reference/prefix dependency unresolved')
        r['cascade_dependency'] = dict(owners=sorted(owners), qualified=bool(safe),
                                       evidence='HYPOTHESIS: same table label identity; requires owner exact bytes AND relative placement, carrier extent/other bytes preserved',
                                       limitations=sorted(set(reasons)))
    for r in records:
        closed = {(r['unit'], r['function'])}
        changed = True
        while changed:
            changed = False
            for q in records:
                k = (q['unit'], q['function'])
                dep = q['cascade_dependency']
                if k not in closed and dep['qualified'] and all((q['unit'], o) in closed for o in dep['owners']):
                    closed.add(k)
                    changed = True
        followers = [by[k] for k in sorted(closed) if k != (r['unit'], r['function'])]
        r['cascade_count'] = len(followers)
        r['cascade_bytes'] = sum(q['dos_code_size'] for q in followers)
        r['cascade_extent_bytes'] = sum(q['dos_extent'] for q in followers)
        r['cascade_followers'] = [dict(unit=q['unit'], function=q['function'], bytes=q['dos_code_size']) for q in followers]
        r['bytes_recoverable_including_cascade'] = r['dos_code_size']+r['cascade_bytes']
        r['priority_score'] = (r['bytes_recoverable_including_cascade']/r['aligned_instruction_differences']
                               if r['aligned_instruction_differences'] else None)
        unresolved = [q['function'] for q in records if q['unit'] == r['unit'] and (q['unit'], q['function']) not in closed]
        r['unit_would_be_complete'] = not unresolved


def enrich(records):
    """Record infrastructure caveats without changing any diagnostic verdict."""
    us = units()
    bindings = read(ROOT/'config/symbols.json')['gog_v121_us']['functions']
    audited = dict(AUDIT_SAMPLES)
    for r in records:
        if r['function'] in audited:
            r['manual_audit'] = dict(date='2026-12-15', note=audited[r['function']],
                                    scope='immutable DOS boundary observations; C metrics frozen at the inspected working-tree revision')
        r['carrier_owner_kind'] = 'FUNCTION_LABELS' if r['carrier_owners'] else None
        if r['carrier'] and not r['carrier_owners']:
            # An instruction reference to private initialisers before the first public
            # follows the cumulative placement of earlier functions, not one table owner.
            prefix = any('off32 -> seg:_TEXT+' in x or '_TEXT prefix' in x for x in r['reference_failures'])
            if prefix:
                r['carrier_owner_kind'] = 'CODE_PREFIX_CUMULATIVE_PLACEMENT'
                r['carrier_owners'] = sorted(f for f, e in us[r['unit']]['functions'].items()
                                             if e['status'] != 'STRICT' and f != r['function']
                                             and addr(bindings[f]['addr']) < addr(r['dos_address']))
                r['limitations'].append('private CODE-prefix target: earlier NEAR functions are a dependency group; individual size causes and prefix contents remain OPEN')
        ext = r['explain'].get('extent')
        if ext and ext['dos'] != r['dos_extent']:
            r['limitations'].append(f"explain DOS extent {ext['dos']} uses final-public candidate-size fallback; bound function extent is {r['dos_extent']}")
        if r['function'] == 'deter_num_let' and r['carrier']:
            r['limitations'].append('semir names an object-1 CODE-prefix target via nearby data symbols; its memory-order clue is secondary to reference placement')


def compact_records(records):
    """Keep the inventory reviewable; exhaustive pairs/references remain in cache."""
    for r in records:
        r['diagnostic_cache'] = 'cache/'+r['unit']+'.json'
        r['trace_cache'] = 'cache/'+r['unit']+'--'+r['function']+'.trace.json'
        r['our_segment_offset'] = r['verifier']['seg_offset']
        r['reference_failure_count'] = len(r['reference_failures'])
        r['reference_failures'] = r['reference_failures'][:5]
        r['alignment_first_differences'] = r.pop('alignment_differences')[:4]
        r.pop('instruction_alignment', None)
        r.pop('verifier', None)


def run_child(args, timeout):
    try:
        p = subprocess.run([sys.executable, '-B', str(Path(__file__).resolve()), *args], cwd=ROOT,
                           capture_output=True, text=True, timeout=timeout)
        return None if p.returncode == 0 else (p.stdout+p.stderr)[-1800:]
    except subprocess.TimeoutExpired:
        return f'worker timeout after {timeout}s (bounded subprocess)'


def run_jobs(tasks, jobs, phase):
    done = 0
    start = time.monotonic()
    with concurrent.futures.ThreadPoolExecutor(jobs) as pool:
        future = {pool.submit(run_child, args, timeout): (name, path) for name, path, args, timeout in tasks}
        pending = set(future)
        while pending:
            ready, pending = concurrent.futures.wait(pending, timeout=30, return_when=concurrent.futures.FIRST_COMPLETED)
            if not ready:
                print(f'{phase}: {done}/{len(tasks)}; {time.monotonic()-start:.0f}s', flush=True)
            for f in ready:
                name, path = future[f]
                error = f.result()
                if error:
                    write(path, dict(error=error, status='UNTRACEABLE', mechanisms={}))
                done += 1
                print(f'{phase}: {done}/{len(tasks)} {name} '+('ERROR '+error[:110] if error else 'OK'), flush=True)


def validate(records, hmi):
    us = units()
    expected = {(n, f) for n, u in us.items() for f, e in u['functions'].items() if e['status'] != 'STRICT'}
    actual = [(r['unit'], r['function']) for r in records+hmi]
    assert len(set(actual)) == len(actual), 'duplicate records'
    assert set(actual) == expected, f'record-set mismatch: missing {expected-set(actual)}, extra {set(actual)-expected}'
    bindings = read(ROOT / 'config/symbols.json')['gog_v121_us']['functions']
    expected_game = {(n, f) for n, f in expected if not is_hmi(us[n]) and addr(bindings[f]['addr'])[0] == 1
                     and 0 <= addr(bindings[f]['addr'])[1] < GAME_END}
    assert {(r['unit'], r['function']) for r in records} == expected_game
    assert all(r['dos_code_size'] <= r['dos_extent'] and r['dos_extent'] > 0 for r in records+hmi)
    assert all(set(r['cause_categories']) <= set(CATEGORIES) for r in records+hmi)
    return dict(record_set_equals_config_non_strict=True, game_record_set_equals_config_near=True,
                game_records=len(records), hmi_records=len(hmi), duplicates=0)


def render_report(data, out):
    rs, hs = data['records'], data['hmi_records']
    lines = ['# Unmatched game function inventory', '',
             f"Generated {data['generated_utc']}; HEAD `{data['head']}`; {len(rs)} game records, {len(hs)} HMI records. "
             'The measured working tree includes concurrent integrations; per-unit input fingerprints identify it.', '',
             '## Reproduction and scope', '',
             f"`python {Path(__file__).resolve().relative_to(ROOT).as_posix()} --out {out.relative_to(ROOT).as_posix()} --jobs 12`", '',
             'Use `--fresh` to remeasure everything; `--no-traces` explicitly records skipped explanations. '
             'The default retains compact content-keyed results, never compiled objects or raw compiler traces. '
             'One compile at a time per child process; unit diagnostics run with 12 workers, focused observations with '
             f"{data['trace_jobs']} workers to bound transient disk use. All writes stay under the output directory.", '',
             'The primary record array is `records`; `hmi_records` is separate and excluded from game totals/ranking. '
             'Records equal every non-STRICT config entry (also checked against the game address interval). '
             'Config status, fresh match status and source quality are retained independently.', '',
             'The inventory keeps four first aligned differences and five first reference errors per function; '
             'the complete lists and instruction maps are retained in each record\'s `diagnostic_cache`. '
             'The single script regenerates both the compact inventory and those supporting caches.', '',
             '## Measurement definitions', '',
             '- `dos_extent`: next distinct bound game/library function start minus start, capped at game end 1:6fbe6. '
             'This includes trailing padding and any following function\'s prelude table.',
             '- `dos_code_size`: sum of unique reachable non-padding instruction bytes in that bound extent. '
             'Unnormalised CFG traversal retains jumps and epilogues; externally shared tails are excluded. '
             '`dos_code_span` and `dos_reachable_bytes` expose span versus instruction-sum differences.',
             '- `differing_bytes` / `bytes_equal`: unchanged match.py non-fixup-byte metric over OUR extent. '
             'Fixup fields are excluded by that metric; equal does not imply STRICT. `relocated_extent_equal` '
             'separately compares complete candidate-bound relocation bytes and equal extent lengths.',
             '- Aligned instruction differences: explain.align shape alignment over reachable instructions, after '
             'candidate-only relocation linking, with function-relative branches. Each unequal pair/gap counts once. '
             'This is a diagnostic work estimate; alignments are hypotheses.',
             '- Categories overlap. Evidence/reasons are per category. COMPUTATION means semir IR mismatch, '
             'RECON_ERROR is a suspicion, and EQUIVALENT_LOWERING is limited by semir assumptions. None proves a C semantic bug.',
             '- Cascade counts are conservative conditional projections. A table dependency qualifies only when every '
             'failing entry preserves owner and maps to the same aligned owner instruction. Exact owner bytes AND '
             'correct owner-to-carrier placement, unchanged carrier code/extent, and preserved source label identity '
             'are required. These are not new verifier passes. Ambiguous/prefix/STRICT-owner dependencies get zero credit.',
             '- Recoverable bytes and category totals use code-only bytes, excluding tables/padding. '
             'Extent bytes are retained separately. Zero-instruction-difference layout carriers are listed separately '
             'rather than dividing by zero in the ranking.', '',
             '## Validation', '',
             '`'+json.dumps(data['validation'], sort_keys=True)+'`', '',
             f"Game code bytes: {sum(r['dos_code_size'] for r in rs):,}; bound extent bytes: {sum(r['dos_extent'] for r in rs):,}; "
             f"candidate extent bytes: {sum(r['our_size'] for r in rs):,}.", '',
             '## Overlapping categories', '', '| Category | Functions | Code bytes | Cascade followers (union) | Cascade code bytes (union) |',
             '|---|---:|---:|---:|---:|']
    by = {(r['unit'], r['function']): r for r in rs}
    for c in CATEGORIES:
        group = [r for r in rs if c in r['cause_categories']]
        followers = {(q['unit'], q['function']) for r in group for q in r['cascade_followers']}
        lines.append(f"| {c} | {len(group)} | {sum(r['dos_code_size'] for r in group):,} | {len(followers)} | {sum(by[k]['dos_code_size'] for k in followers):,} |")
    for title, field in [('Census tags', 'census_tag'), ('Semir verdicts', 'semir'), ('Explain coverage', 'explain')]:
        counts = collections.Counter(r[field].get('verdict' if field == 'semir' else 'status') if isinstance(r[field], dict) else r[field] for r in rs)
        lines += ['', '## '+title, '', '| Result | Functions |', '|---|---:|']
        lines += [f'| {k} | {v} |' for k, v in counts.most_common()]
    lines += ['', '## Differing-byte histogram', '', '| match.py differing bytes | Functions | Code bytes | Bound extent bytes |', '|---|---:|---:|---:|']
    for lo, hi in [(0, 0), (1, 1), (2, 4), (5, 16), (17, 64), (65, 256), (257, 1024), (1025, 1 << 30)]:
        g = [r for r in rs if r['differing_bytes'] is not None and lo <= r['differing_bytes'] <= hi]
        label = str(lo) if lo == hi else f'{lo}–{hi}' if hi < 1 << 30 else f'{lo}+'
        lines.append(f"| {label} | {len(g)} | {sum(r['dos_code_size'] for r in g):,} | {sum(r['dos_extent'] for r in g):,} |")
    lines += ['', '## Top 40 by recoverable code bytes / aligned instruction differences', '',
              '| Rank | Unit / function | DOS | Code bytes | Cascade count / bytes | Aligned diffs | Score | Categories |',
              '|---:|---|---|---:|---:|---:|---:|---|']
    ranking = sorted((r for r in rs if r['priority_score'] is not None), key=lambda r: (-r['priority_score'], r['dos_address']))[:40]
    for i, r in enumerate(ranking, 1):
        lines.append(f"| {i} | {r['unit']} / {r['function']} | {r['dos_address']} | {r['dos_code_size']} | {r['cascade_count']} / {r['cascade_bytes']} | {r['aligned_instruction_differences']} | {r['priority_score']:.2f} | {', '.join(r['cause_categories'])} |")
    lines += ['', '## Reference and layout carriers', '',
              '| Unit / carrier | Ordinary bytes equal | Failing table entries | Owners | Cascade qualified | Limits |', '|---|---|---:|---|---|---|']
    for r in rs:
        if r['carrier'] or r['failing_table_entries']:
            dep = r['cascade_dependency']
            lines.append(f"| {r['unit']} / {r['function']} | {r['bytes_equal']} | {r['failing_table_entries']} | {', '.join(r['carrier_owners'])} | {dep['qualified']} | {'; '.join(dep['limitations'])} |")
    lines += ['', '## Units that would become complete', '',
              'One selected owner plus qualified cascade, under the stated placement/label conditions:', '',
              '| Unit | Target | Functions including cascade | Code bytes |', '|---|---|---:|---:|']
    for r in rs:
        if r['unit_would_be_complete']:
            lines.append(f"| {r['unit']} | {r['function']} | {r['cascade_count']+1} | {r['bytes_recoverable_including_cascade']} |")
    lines += ['', 'All remaining unit completion requirements (every listed config-NEAR function must pass; '
              'matching all these functions also requires the recorded verified data segments to stay green):', '',
              '| Unit | Remaining functions | Code bytes | Qualified carrier functions |', '|---|---:|---:|---:|']
    for un in sorted({r['unit'] for r in rs}):
        g = [r for r in rs if r['unit'] == un]
        lines.append(f"| {un} | {len(g)} | {sum(r['dos_code_size'] for r in g)} | {sum(r['cascade_dependency']['qualified'] for r in g)} |")
    lines += ['', '## Tool limitations observed', '']
    untraced = [r for r in rs+hs if r['explain'].get('status') != 'TRACED']
    for error, count in collections.Counter(r['explain'].get('error', 'not traced') for r in untraced).most_common():
        lines.append(f'- Explain ({count} functions): {error.replace(chr(10), " ")[:700]}')
    limited = [(r, x) for r in rs+hs for x in r['limitations']]
    lines += [f"- {r['unit']}/{r['function']}: {x}" for r, x in limited]
    lines += ['', 'Semir\'s local certificate is not whole-function equivalence: switch/CFG matching, stack escape, '
              'FPU, call ABI inference and memory histories remain assumptions. Census feature equality is not '
              'semantic equality. Explain associations are hypotheses, even though its captured compiler decisions '
              'and normal/observed OMF identity checks are measurements.', '',
              '## Manual disassembly checks', '',
              'Frozen manual audit: 2026-12-15, HEAD d94c233. Each full extent was disassembled from its bound '
              'function start with tools/disasm.py, and inspected at the entry, first mismatch and terminal/table '
              'boundary. The commands below use hexadecimal lengths. These historical observations are not '
              'automatically renewed when source inputs change. Raw oracle disassemblies were not retained.', '',
              f"Current inventory records audited: {sum(f in {r['function'] for r in rs} for f, _ in AUDIT_SAMPLES)}. "
              'Historical samples that became STRICT during concurrent integration are retained below.', '',
              '| Function | Command | Bound / code bytes | Observation at audited baseline |',
              '|---|---|---:|---|']
    audited = {r['function']: r for r in rs}
    for function, note in AUDIT_SAMPLES:
        r = audited.get(function)
        if r is None:
            lines.append(f"| {function} | (not in current NEAR inventory) | — | {note} |")
            continue
        lines.append(f"| {function} | `python tools/disasm.py {r['dos_address']} {r['dos_extent']:x}` | {r['dos_extent']} / {r['dos_code_size']} | {note} |")
    lines += ['', 'The additional DO_BBMONT_COMMAND semir clue says an extra store while its CFG mapping aligns '
              'some C blocks twice. This is OPEN, not evidence that the source has an extra store. '
              'Eight explain reports use the final-public candidate-size fallback for their DOS extent; '
              'the inventory uses the next globally bound function instead. Focused traces and instruction '
              'associations remain useful, but their missing/extra tail differences are not authoritative.', '',
              '## HMI (separate)', '', '| Unit / function | DOS | Extent | Code bytes | Our size | Byte diffs | Census | Semir | Explain |',
              '|---|---|---:|---:|---:|---:|---|---|---|']
    for r in hs:
        lines.append(f"| {r['unit']} / {r['function']} | {r['dos_address']} | {r['dos_extent']} | {r['dos_code_size']} | {r['our_size']} | {r['differing_bytes']} | {r['census_tag']} | {r['semir'].get('verdict')} | {r['explain'].get('status')} |")
    lines += ['', '## Negative-result scope', '',
              'This run tests diagnostic coverage and bound/code/table ownership of the current sources with '
              'the pinned profile. It performs no source-shape search and makes no claim that a failed trace, '
              'alignment or signature search excludes a source solution. Zero cascade credit means the evidence '
              'was insufficient for this conservative projection, not that no cascade is possible.', '']
    (out / 'REPORT.md').write_text('\n'.join(lines), encoding='utf-8')


def main(attempt=0):
    p = argparse.ArgumentParser(description=__doc__)
    default = Path(__file__).resolve().parent if Path(__file__).resolve().parent != ROOT/'tools' else ROOT/'build/blockers'
    p.add_argument('--out', type=Path, default=default)
    p.add_argument('--jobs', type=int, default=12)
    p.add_argument('--trace-jobs', type=int, default=4)
    p.add_argument('--fresh', action='store_true')
    p.add_argument('--no-traces', action='store_true')
    p.add_argument('--unit', help='development probe; writes caches only, not a partial final inventory')
    p.add_argument('--worker-unit', nargs=2, metavar=('UNIT', 'DEST'))
    p.add_argument('--worker-trace', nargs=3, metavar=('UNIT', 'FUNCTION', 'DEST'))
    args = p.parse_args()
    if args.worker_unit:
        unit_worker(args.worker_unit[0], Path(args.worker_unit[1]))
        return 0
    if args.worker_trace:
        trace_worker(args.worker_trace[0], args.worker_trace[1], Path(args.worker_trace[2]))
        return 0
    out = args.out.resolve()
    if not out.is_relative_to(ROOT/'build'):
        p.error('--out must be inside build/')
    out.mkdir(parents=True, exist_ok=True)
    cache = out/'cache'
    cache.mkdir(exist_ok=True)
    us = units()
    wanted = {n: u for n, u in us.items() if any(e['status'] != 'STRICT' for e in u['functions'].values())}
    if args.unit:
        wanted = {args.unit: wanted[args.unit]}
    initial = {n: fingerprint(n) for n in wanted}
    tasks = []
    for n in wanted:
        dest = cache/(n+'.json')
        if not args.fresh and dest.exists() and read(dest).get('key') == initial[n]:
            continue
        tasks.append((n, dest, ['--worker-unit', n, str(dest)], 900))
    run_jobs(tasks, max(1, args.jobs), 'units')
    records = []
    for n in wanted:
        d = read(cache/(n+'.json'))
        if 'records' not in d:
            if attempt < 2 and 'inputs changed' in d.get('error', ''):
                print('Inputs changed during unit measurement; retrying coherent snapshot.', flush=True)
                return main(attempt+1)
            raise RuntimeError('unit measurement failed: '+n+' '+d.get('error', ''))
        records.extend(d['records'])
    tasks = []
    for r in records:
        dest = cache/(r['unit']+'--'+r['function']+'.trace.json')
        if args.no_traces:
            r['explain'] = dict(status='SKIPPED', mechanisms={}, error='explicit --no-traces')
        elif not args.fresh and dest.exists() and read(dest).get('key') == initial[r['unit']]:
            r['explain'] = read(dest)
        else:
            tasks.append((r['function'], dest, ['--worker-trace', r['unit'], r['function'], str(dest)], 240))
    run_jobs(tasks, max(1, args.trace_jobs), 'traces')
    for r in records:
        if not r['explain']:
            r['explain'] = read(cache/(r['unit']+'--'+r['function']+'.trace.json'))
    enrich(records)
    for r in records:
        classify(r)
    if args.unit:
        write(out/('probe-'+args.unit+'.json'), records)
        print('Probe only: '+args.unit)
        return 0
    if any(fingerprint(n) != initial[n] for n in wanted):
        if attempt < 2:
            print('Inputs changed during run; retrying affected units for coherent snapshot.', flush=True)
            return main(attempt+1)
        raise RuntimeError('inputs changed during run; rerun for a coherent snapshot')
    game = sorted([r for r in records if not is_hmi(us[r['unit']])], key=lambda r: addr(r['dos_address']))
    hmi = sorted([r for r in records if is_hmi(us[r['unit']])], key=lambda r: addr(r['dos_address']))
    cascades(game)
    cascades(hmi)
    try:
        checked = validate(game, hmi)
    except AssertionError:
        if attempt < 2:
            print('Config changed before record-set validation; refreshing snapshot.', flush=True)
            return main(attempt+1)
        raise
    checked['manual_disassembly_records_in_current_set'] = sum('manual_audit' in r for r in game)
    compact_records(game+hmi)
    head = subprocess.run(['git', 'rev-parse', '--short', 'HEAD'], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    data = dict(schema=SCHEMA, generated_utc=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                head=head, trace_jobs=args.trace_jobs, tool='blockers.py',
                input_fingerprints=initial, validation=checked, records=game, hmi_records=hmi)
    write(out/'blockers.json', data)
    render_report(data, out)
    with (out/'ledger.jsonl').open('a', encoding='utf-8') as ledger:
        for r in records:
            receipt = read(cache/(r['unit']+'.json'))
            ledger.write(json.dumps(dict(source_hash=receipt['source_sha256'], unit=r['unit'], function=r['function'],
                                         edit='baseline inventory; no source edit', status=r['match_status'],
                                         byte_diffs=r['differing_bytes'], trace_status=r['explain']['status'],
                                         normal_observed_omf_equal=r['explain'].get('whole_omf_equal'),
                                         input_key=receipt['key']))+'\n')
        ledger.write(json.dumps(dict(source_hash=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                                     edit='inventory regeneration', status='VALIDATED', byte_diffs=None,
                                     functions=len(records), validation=checked))+'\n')
    size = sum(f.stat().st_size for f in out.rglob('*') if f.is_file())
    print(f'VALIDATED {len(game)} game + {len(hmi)} HMI; directory {size/2**20:.2f} MiB')
    if size > 300*2**20:
        raise RuntimeError('worker disk budget exceeded')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
