"""Fresh whole-unit layout census. From the repository root:
python -B tools/layout_graph.py [UNIT ...] [--copy UNIT=SOURCE] [--out FILE]
"""
import argparse
import bisect
import collections
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import sys

HERE = Path(__file__).resolve().parents[1] / "build" / "layout"
HERE.mkdir(parents=True, exist_ok=True)
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import match
import omf
import wcc
from image import Image, parse_addr

UNITS = json.loads(Path('config/units.json').read_text('utf8'))['units']
IMAGES = {}


def compile_unit(unit, source=None, edit='baseline'):
    cfg = UNITS[unit]
    src = Path(source or cfg['source']).resolve()
    prof = wcc.profile(cfg['profile'])
    obj = HERE / f'trial{os.getpid()}.obj'
    wcc.BUILD = HERE
    sha = hashlib.sha256(src.read_bytes()).hexdigest()
    rec = dict(unit=unit, sha256=sha, edit=edit, status='error', byte_diffs={})
    try:
        rc, log = wcc.build(src, obj, prof['flags'], prof['install'])
        if rc:
            raise RuntimeError(log)
        oracle = cfg['oracle']
        if oracle not in IMAGES:
            IMAGES[oracle] = Image(oracle)
        img = IMAGES[oracle]
        data = []
        mods = [(m, match.verify_object(img, m, None, data)) for m in omf.load(obj)]
        rows = [r for m, rr in mods for r in rr]
        rec.update(status=dict(collections.Counter(r['status'] for r in rows)),
                   byte_diffs={r['function']: r.get('byte_diffs') for r in rows if r['status'] != 'STRICT'})
        return img, mods, data, sha
    finally:
        obj.unlink(missing_ok=True)
        with (HERE / 'ledger.jsonl').open('a', encoding='utf8') as fp:
            print(json.dumps(rec, separators=(',', ':')), file=fp)


def pos(r):
    return parse_addr(r['oracle'])[1]


def add(f, seg):
    return f.disp + struct.unpack_from('<i', seg.data, f.off)[0]


def segments(m, rows):
    for si, seg in enumerate(m.segments):
        if seg and seg.cls.upper() == 'CODE' and seg.size:
            rr = sorted((r for r in rows if r['segment'] == seg.name), key=lambda r:r['seg_offset'])
            if rr:
                yield si, seg, rr


def decode(code):
    # Recover after undecodable bytes in inline data. Only used for diagnostics.
    at, out = 0, []
    while at < len(code):
        for pc, size, op, arg in match.MD.disasm_lite(code[at:], at):
            out.append((pc, size, op, arg))
            at = pc + size
        if at < len(code):
            out.append((at, 1, 'db', hex(code[at])))
            at += 1
    return out


def key(ins):
    pc, size, op, arg = ins
    if op.startswith('j') or op == 'call':
        return op, '[' in arg
    arg = re.sub(r'\b(e?[abcd][xhl]|e?[sd]i|ebp)\b', 'R', arg)
    return op, re.sub(r'0x[0-9a-f]{4,}', 'address', arg)


def align(dos, ours):
    # Match normalized instructions, pairing residual substitutions in order.
    # Limit the ambiguity of repeated blocks using independent label anchors.
    sm = difflib.SequenceMatcher(None, list(map(key, dos)), list(map(key, ours)), autojunk=False)
    for tag, a, b, c, d in sm.get_opcodes():
        for j in range(max(b-a, d-c)):
            yield (dos[a+j] if a+j < b else None, ours[c+j] if c+j < d else None, tag)


def length_map(dos, ours, labels):
    ds, cs = decode(dos), decode(ours)
    di, ci = ({i[0]: k for k, i in enumerate(s)} for s in (ds, cs))
    anchors = [(0, 0)]
    pairs = sorted(set((e['dos'], e['ours']) for e in labels if None not in (e['dos'], e['ours'])))
    ordered = all(a < c and b < d for (a,b),(c,d) in zip(pairs,pairs[1:]))
    if ordered:
        anchors.extend((di[x], ci[y]) for x,y in pairs if x and y and x in di and y in ci)
    anchors.append((len(ds), len(cs)))
    boundaries, aligned = [], {}
    x = y = 0
    for (a,b),(c,d) in zip(anchors, anchors[1:]):
        for left, right, mode in align(ds[a:c], cs[b:d]):
            if left and right:
                aligned[right[0]] = left[0]
            ls, rs = (i[1] if i else 0 for i in (left, right))
            if ls != rs:
                lt, rt = (' '.join(i[2:]) if i else None for i in (left, right))
                boundaries.append(dict(dos=x, ours=y, dos_insn=lt, our_insn=rt,
                                       lengths=[ls,rs], alignment=mode, step=rs-ls, drift=y+rs-x-ls))
            x += ls
            y += rs
    assert (x,y) == (len(dos), len(ours))
    for e in labels:
        if e['delta'] is None:
            continue
        k = sum(t['dos']+t['lengths'][0] <= e['dos'] and t['ours']+t['lengths'][1] <= e['ours']
                for t in boundaries)
        drift = boundaries[k-1]['drift'] if k else 0
        e.update(boundaries_through=k, residual=e['delta']-drift,
                 on_instructions=e['dos'] in di and e['ours'] in ci)
    result=dict(order_and_partition_equal=ordered, boundaries=boundaries)
    if not ordered:
        # A reordered table cannot share a monotone alignment across slots.
        # Also show independent prefix alignments ending at the actual targets.
        paths={}
        for e in labels:
            x,y=e['dos'],e['ours']
            if x not in di or y not in ci:
                continue
            path=f'{x}:{y}'
            if path not in paths:
                paths[path]=length_map(dos[:x],ours[:y],[])[0]['boundaries']
            e['independent_prefix']=path
        result['independent_prefixes']=paths
    return result, cs, aligned


def extent_limit(img, rr, number):
    # Final public has no following TU-local binding. Cap analysis at next
    # known global. Never infer a verified TU size from this cap.
    return min((p for o,p in match.Bindings(img).game.values() if o == number and p > pos(rr[-1])),
               default=len(img.obj[number]))


def entries(si, seg, rr, m, img, number, limit):
    """Recover tables independently from OMF and oracle absolute relocations.
    Index a table by byte distance back from its owner, even if the carrier
    changed size. Never look up the DOS relocation at a drifted candidate site.
    """
    starts = [r['seg_offset'] for r in rr]
    bound = [pos(r) for r in rr]
    sites = {f.off:add(f,seg) for f in m.fixups if f.seg==si and not f.self_rel
             and f.target[0]&3==0 and f.target[1]==si}
    base = bound[0]-starts[0]
    osites = {x:img.fixups[number,x][2] for x in match.oracle_sites_in(img, number, base, limit)
              if img.fixups[number,x][1]==number}
    def locate(s, adr, end, lower):
        out = collections.defaultdict(dict)
        for site,target in s.items():
            i = bisect.bisect_right(adr,site)
            if i<len(adr) and lower<=site and adr[i]<target<(adr[i+1] if i+1<len(adr) else end):
                out[i][site-adr[i]] = target-adr[i]
        return out
    c = locate(sites, starts, seg.size, 0)
    d = locate(osites, bound, limit, base)
    groups = {}
    for i in sorted(c.keys() | d.keys()):
        slots = sorted(c[i].keys() | d[i].keys())
        # A dispatch references the start of its table (multiple switches
        # can produce adjacent arrays in one carrier).
        def anchors(s,adr,end):
            return {target-adr[i] for site,target in s.items()
                    if adr[i]<=site<(adr[i+1] if i+1<len(adr) else end) and target-adr[i] in slots}
        cuts = anchors(sites,starts,seg.size) | anchors(osites,bound,limit)
        labels = []
        table = -1
        for j,k in enumerate(slots):
            if not j or k in cuts or slots[j-1]+4 != k:
                table += 1
                first = j
            x, y = d[i].get(k), c[i].get(k)
            labels.append(dict(index=j, table=table, slot=j-first, site=k, dos=x, ours=y,
                               delta=y-x if None not in (x,y) else None))
        groups[i] = dict(carrier=rr[i-1]['function'] if i else '<prefix>', owner=rr[i]['function'],
                         entries=labels, failing=sum(e['delta']!=0 for e in labels))
    return groups, sites, osites


def inspect(img, m, si, seg, rr, data):
    num = parse_addr(rr[0]['oracle'])[0]
    cap = extent_limit(img,rr,num)
    limit = cap
    g, _, osites = entries(si,seg,rr,m,img,num,limit)
    starts = [r['seg_offset'] for r in rr] + [seg.size]
    bound = [pos(r) for r in rr] + [cap]
    base = bound[0]-starts[0]
    drift = [starts[i]-bound[i]+base for i in range(len(rr))]
    func = [r['function'] for r in rr]
    changes = {func[i]:drift[i+1]-drift[i] for i in range(len(rr)-1) if drift[i+1]!=drift[i]}
    def between(i,j):
        return {func[k]:drift[k+1]-drift[k] for k in range(min(i,j),max(i,j)) if drift[k+1]!=drift[k]}
    result = dict(prefix_size=starts[0], implied_base=base, extent_deltas=changes,
                  functions={}, edges=[], cascades=[], controls=0, prefix_refs=[], literals=[], calls=[])
    prefix_errors = match.code_prefix_problems(img,m,si,(num,base),match.Bindings(img),{si:(num,base)})[0]
    if prefix_errors:
        result['prefix_errors']=prefix_errors
    def code_end(i, side, offsets):
        tail = [e['site'] for e in g.get(i+1,{}).get('entries',[]) if e[side] is not None]
        return offsets[i+1]+min(tail,default=0)

    result['drift_sources'] = {}
    result['label_controls'] = []
    bysite = collections.defaultdict(list)
    for f in m.fixups:
        if f.seg == si:
            bysite[bisect.bisect_right(starts,f.off)-1].append(f)
    for i,r in enumerate(rr):
        fn=func[i]
        begin, p = starts[i],bound[i]
        near = r['status']!='STRICT'
        if near:
            result['functions'][fn] = dict(status=r['status'], address=p, size=r['size'], drift=drift[i],
                    dos_extent=bound[i+1]-p if i+1<len(rr) else None,
                    byte_diffs=r['byte_diffs'], first_diff=r.get('first_diff'),
                    verifier_problems=r['problems'], unverified=r['unverified'])
        if near or (i in g and (g[i]['failing'] or (i and rr[i-1]['status']!='STRICT'))):
            de,ce = code_end(i,'dos',bound),code_end(i,'ours',starts)
            if i+1==len(rr):
                # Stop at an independent known upper bound or following entry.
                de = min(de, p+max(r['size']+512,2*r['size']))
            dc = img.obj[num][p:de]
            cc = bytes(seg.data[begin:ce])
            labels = g.get(i,{}).get('entries',[])
            detail,insns,aligned = length_map(dc,cc,labels)

            if i in g:
                g[i].update(detail)
                g[i]['last_public_cap'] = de-p if i+1==len(rr) else None
            if near:
                item=result['functions'][fn]
                item['length_changes']=len(detail['boundaries'])
                if fn in changes:
                    result['drift_sources'][fn]=dict(body_steps=detail['boundaries'],
                        body_delta=len(cc)-len(dc),tail_delta=changes[fn]-len(cc)+len(dc))
                item['references']=[]
                # Classify OMF fields within aligned instructions. These are
                # diagnostics only: raw, unaligned verifier failures stay above.
                pc=[t[0] for t in insns]
                for f in bysite[i]:
                    at=f.off-begin
                    if f.size()!=4 or at>=len(cc):
                        continue
                    k=bisect.bisect_right(pc,at)-1
                    rel=aligned.get(pc[k]) if k>=0 else None
                    field=dict(site=at,target=m.target_name(f),addend=add(f,seg),
                               kind='rel32' if f.self_rel else 'off32')
                    item['references'].append(field)
                    if rel is None:
                        field.update(state='unaligned')
                        continue
                    ao=rel+at-pc[k]
                    if ao+4>len(dc):
                        field.update(state='outside aligned instruction stream')
                        continue
                    field.update(dos_site=ao,site_delta=at-ao)
                    ofx=img.fixups.get((num,p+ao))
                    if f.self_rel and not ofx and cc[at-1:at]==dc[ao-1:ao]:
                        dest=(num,p+ao+4+struct.unpack_from('<i',dc,ao)[0])
                    elif not f.self_rel and ofx:
                        dest=tuple(ofx[1:])
                    else:
                        field.update(state='no corresponding field at aligned site')
                        continue
                    field['dos_target']=dest
                    target=None
                    if f.target[0]&3==2:
                        target=match.Bindings(img).lookup(field['target'])[0]
                    elif f.target[0]&3==0:
                        if f.target[1]==si:
                            target=(num,p-begin)
                        else:
                            segname=m.segments[f.target[1]].name
                            place=next((x.get('oracle') for x in data if x['segment']==segname),None)
                            if place:
                                target=parse_addr(place)
                    if target:
                        actual=target[0],target[1]+field['addend']
                        field.update(ours_target=actual,state='same target' if actual==dest else 'different target')
                        if actual[0]==dest[0]:
                            field['target_delta']=actual[1]-dest[1]
                    else:
                        field.update(state='unresolved base')
            # Fully resolved E8/E9 instructions can lack an OMF fixup.
            fixed = {f.off for f in bysite[i]}
            for off,n,op,arg in insns:
                if n!=5 or op not in ('call','jmp') or begin+off+1 in fixed or off not in aligned:
                    continue
                target=begin+off+5+struct.unpack_from('<i',cc,off+1)[0]
                if target not in starts[:-1]:
                    continue
                j=starts.index(target)
                ao=aligned[off]
                if dc[ao:ao+1]!=cc[off:off+1] or ao+5>len(dc):
                    continue
                orig=p+ao+5+struct.unpack_from('<i',dc,ao+1)[0]
                if orig==bound[j] and (drift[i]!=drift[j] or off!=ao):
                    result['calls'].append(dict(function=fn,owner=func[j],site=off,dos_site=ao,op=op,
                        delta=drift[j]-drift[i]-(off-ao),extent_deltas=between(i,j),source_step=off-ao))
        for f in bysite[i]:
            if f.self_rel or f.target[0]&3 or f.size()!=4:
                continue
            t=add(f,seg)
            rel=f.off-begin
            if f.target[1]==si:
                if t>=starts[0] or t<0 or f.off>=code_end(i,'ours',starts):
                    continue
                dos_target=base+t
                candidates=[s-p for s,v in osites.items() if p<=s<bound[i+1] and v==dos_target]
                result['prefix_refs'].append(dict(function=fn,site=rel,prefix_offset=t,delta=-drift[i],
                    dos_target=dos_target,ours=dos_target-drift[i],dos_sites=candidates,
                    extent_deltas=between(0,i),prefix_ok=not prefix_errors))
            else:
                s=m.segments[f.target[1]]
                if not s.name.startswith('CONST'):
                    continue
                report=next((x for x in data if x['segment']==s.name),{})
                rec=dict(function=fn,site=rel,segment=s.name,offset=t,segment_status=report.get('status'))
                if 'oracle' in report:
                    o,b=parse_addr(report['oracle'])
                    rec['target']=b+t
                    rec['dos_sites']=[x-p for x in match.oracle_sites_in(img,num,p,bound[i+1])
                            if img.fixups[num,x][1:]==(o,b+t)]
                    rec['text_drift_dependency']=False
                elif s.size and bytes(s.covered)==bytes([1])*s.size:
                    # Independent diagnostic for e.g. moteur: site shifted, so
                    # match.py has no placement vote at the candidate site.
                    hits=[]
                    for x in match.oracle_sites_in(img,num,p,bound[i+1]):
                        _,o,a=img.fixups[num,x]
                        if a>=t and img.obj[o][a-t:a-t+s.size]==bytes(s.data):
                            hits.append((x-p,a))
                    if hits and len({a for _,a in hits})==1:
                        rec.update(target=hits[0][1],dos_sites=[x for x,_ in hits],
                            diagnostic='whole segment equals bytes implied by DOS sites',
                            text_drift_dependency=False)
                rec['site_deltas']=[rel-x for x in rec.get('dos_sites',[])]
                result['literals'].append(rec)
    for i,e in g.items():
        if not e['failing'] and (not i or rr[i-1]['status']=='STRICT'):
            result['controls']+=1
            result['label_controls'].append(dict(carrier=e['carrier'],owner=e['owner'],entries=len(e['entries'])))
            continue
        r = rr[i-1] if i else None
        e['carrier_extent_delta']=drift[i]-drift[i-1] if i else 0
        e['owner_address']=bound[i]
        e['owner_status']=rr[i]['status']
        e['carrier_status']=r['status'] if r else 'prefix'
        e['cascade_bytes']=0
        e['failed_indices']=[x['index'] for x in e['entries'] if x['delta']!=0]
        for x in e['entries']:
            x['placed_delta']=x['delta']+e['carrier_extent_delta'] if x['delta'] is not None else None
        if i:
            rsites={starts[i]+x['site']-starts[i-1] for x in e['entries'] if x['delta']!=0}
            errors=r['problems']+r['unverified']
            solely=(not r['byte_diffs'] and not e['carrier_extent_delta'] and len(errors)==len(rsites)
                    and all(any(a.startswith(f'+{k:x}: off32 -> seg:') for a in errors) for k in rsites))
            if solely and rsites:
                e['cascade_bytes']=r['size']
                result['cascades'].append(dict(owner=e['owner'],function=e['carrier'],bytes=r['size'],
                        failures=e['failing'],cost=len(set((x['dos'],x['ours']) for x in e['entries'] if x['delta']!=0)),
                        condition='owner labels'))
        result['edges'].append(e)
    for ref in result['prefix_refs']:
        fn=ref['function']
        if fn in result['functions'] and ref['delta'] and ref['dos_sites'] and ref['prefix_ok']:
            f=result['functions'][fn]
            if not f['byte_diffs'] and not f['unverified'] and all(any(a.startswith(f"+{q['site']:x}: off32 -> seg:")
                 for q in result['prefix_refs'] if q['function']==fn and q['delta']) for a in f['verifier_problems']):
                if not any(a['function']==fn for a in result['cascades']):
                    result['cascades'].append(dict(owner=list(ref['extent_deltas']),function=fn,bytes=f['size'],
                        condition='preceding extent sum reaches zero'))
    return result


def run(unit, copy=None):
    # A worker copy can refer to quoted headers next to the original.
    if copy and Path(copy).parent.resolve()==HERE:
        import shutil
        local=[]
        try:
            for inc in set(re.findall(r'#include\s+"([^"]+)"', Path(copy).read_text('utf8'))):
                original=Path(UNITS[unit]['source']).parent/inc
                if Path(inc).name==inc and original.is_file() and not (HERE/inc).exists():
                    shutil.copyfile(original,HERE/inc)
                    local.append(HERE/inc)
            img,mods,data,sha=compile_unit(unit,copy,'copy')
        finally:
            for f in local:
                f.unlink()
    else:
        img,mods,data,sha=compile_unit(unit,copy,'copy' if copy else 'baseline')
    rr=[r for m,rs in mods for r in rs]
    verified={r['function']:r['size'] for r in rr if r['status']=='STRICT'}
    lost=[fn for fn,f in UNITS[unit].get('functions',{}).items() if f['status']=='STRICT' and fn not in verified]
    out=dict(source=str(copy or UNITS[unit]['source']), sha256=sha, profile=UNITS[unit]['profile'], oracle=img.name, strict=len(verified),
             strict_bytes=sum(verified.values()), count=len(rr), lost=lost, segments=[])
    for m,rs in mods:
        for si,seg,seq in segments(m,rs):
            out['segments'].append(inspect(img,m,si,seg,seq,data))
    return out


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('units',nargs='*')
    parser.add_argument('--copy',action='append',default=[])
    parser.add_argument('--out',type=Path,default=HERE/'layout.json')
    args=parser.parse_args()
    copies=dict(s.split('=',1) for s in args.copy)
    units={}
    for name in args.units or UNITS:
        u=units[name]=run(name,copies.get(name))
        if u['lost']:
            print('regression',name,u['lost'])
        for s in u['segments']:
            if s['edges'] or s['cascades'] or s['calls']:
                print(name, [(e['carrier'],e['owner'],e['failing']) for e in s['edges']],
                        [c['function'] for c in s['cascades']],len(s['calls']),flush=True)
    totals={k:sum(u[k] for u in units.values()) for k in ('count','strict','strict_bytes')}
    ranking=[dict(unit=name, **c) for name,u in units.items() for s in u['segments'] for c in s['cascades']]
    ranking.sort(key=lambda c:(c.get('cost',1),c.get('failures',1),-c['bytes']))
    totals.update(potential_functions=len(ranking),potential_bytes=sum(c['bytes'] for c in ranking))
    print(len(units),totals)
    report=dict(ranking=ranking, convention='Offsets in bytes from owner entry for labels, function entry for sites. Delta ours minus DOS.',
                totals=totals, units=units)
    args.out.write_text(json.dumps(report,indent=1)+'\n',encoding='utf8')


if __name__=='__main__':
    main()
