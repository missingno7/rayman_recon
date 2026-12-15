# Batched source search

`tools/bsearch*.py` compile many variants of one function in one Watcom run. The method comes from the sister project
MDK (Watcom 10.6, decisions D43/D45) and was re-measured here before use. The search only proposes source:
`tools/match.py` / `tools/verify.py` decide, unchanged.

## Workflow
1. Draft the SIMPLEST natural C that computes what DOS computes (`tools/semir.py`, `tools/disasm.py`, PS1/Rayverse body).
2. `tools/bsearch_try.py UNIT FUNC FILE...` scores 5-40 hand-written bodies in one compile and shows the aligned
   instruction differences.
3. `tools/bsearch.py UNIT FUNC --src COPY.c --minutes 3` searches single edits, merges of up to three and declaration
   orders around the draft. Unattended: `tools/bsearch_all.py`; full unit copies dropped into `build/bsearch/ready/` are
   searched as additional starting points.
4. `tools/bsearch_min.py` ablates a hit. Then rewrite it as ordinary C (step 2 again): most hits have an exact natural form.
5. `tools/adopt.py UNIT COPY.c FUNC` moves one body into `src/` if no STRICT function is lost; then `tools/verify.py
   --accept`, `tools/semalign.py`, `tools/semantics.py refresh` and `check`, `port/tools/derive.py check`.

## How a batch works
- 150 renamed copies are inserted at the function's own place in its translation unit, so the same declarations, macros,
  pragmas and string order are visible. Each copy is compared with DOS: bytes outside fixups, every fixup target,
  string/CONST contents, and the function's own jump-table entries relative to its start.
- **Each copy has its own code segment** (`#pragma code_seg("zvNNNNN_TEXT", "CODE")`). Watcom shares equal tails only inside
  a segment, so no copy depends on another one (found 2026-12-15; not used by the MDK version of the method).
- Score = 0 only if all of that agrees. A zero is rebuilt alone in the real unit and judged by match.py with every STRICT
  function of the unit protected. Only that verdict counts.
- Variants that read an unset local are rejected before compiling. This is a lexical check; the reviewer still reads each
  adopted function for undefined behaviour (special `oldest_planted` is refused for this reason, B19).
- Selection is lexicase over (bytes, distance, mask, table entries), not one summed score, because coupled edits are often
  harmful alone (docs/CAUSES.md H12).

## Fidelity
`python tools/bsearch.py --control` compiles 60 identical copies of every game function and compares them with the function
in place (writes build/bsearch/control.json). Status 2026-12-15:

| layout of a batch | NEAR: all copies equal the in-place code | STRICT: all copies equal |
|---|---:|---:|
| copies appended in _TEXT (first port of the MDK method) | 198 of 207 | 1,182 of 1,362 |
| own code segment, at the function's own place | 188 of 189 | 1,330 of 1,392 |

On 574 distinct random variants of 48 NEAR functions the first layout agreed 542 times (of 574); every miss was in three
functions whose copies shared a return tail. The remaining STRICT deviations are mostly tiny functions that fall through
into, or share a tail with, their neighbour in the real unit; they are matched already and not searched.

`batch_probe` (2026-10-24) had measured 86 of 484 deviating copies and concluded that batching is impossible. The number was
right, the conclusion was not: it mixed tail merging of identical copies with real deviation and was not split by
function. One full-unit compile per candidate then stayed the rule for seven weeks, at roughly a hundredth of the throughput.
A negative result on infrastructure needs the same controls and scope statement as a match.

Two scorer errors found the same day by scoring all STRICT functions (they must score 0; run this after every change):
string literals of 8 or more characters always counted as a wrong reference, so functions that print or open files could
never be reported as exact; and initialisers after a function's last return were compared as if they were its code.

## What the closures have in common
See docs/CAUSES.md H15. Our own invented temporaries, snapshots and labels were the most frequent obstacle.

## Limits
- It does not repair wrong structure. Starts above a score of roughly 600 rarely close by themselves.
- Pure layout carriers have no edits of their own; use `tools/layout_graph.py` and work on the table owner.
- Bodies with preprocessor conditionals are refused (resolve them first).

## Benchmark against tools/permute.py (2026-12-15)
28 functions that are STRICT today were restarted from their last NEAR source: 13 closed in wave 7 and 15 drawn at
random. All were closed before bsearch.py existed. Each tool got about 240 s and four jobs. "Exact" means score 0 of the function's own code; peers were not
judged, because the surrounding unit is the old one. Nobody chose edits by hand.

| | bsearch.py | permute.py |
|---|---:|---:|
| refused (conditionals in the body, unsupported context) | 3 | 8 |
| already exact at the start (layout carriers) | 4 | 1 |
| attempted | 21 | 19 |
| exact, over the 19 both attempted | 11 | 0 |
| ... of the wave 7 functions (11) | 6 | 0 |
| ... of the random functions (8) | 5 | 0 |
| variants per attempt | 500-185,000 | 100-2,850 |

On the eight that neither closed, bsearch was nearer on seven and permute.py on one (RecaleRayPosInJumelle 220 against
243), both measured with bsearch's scorer. The two tools' own scores use different scales and must not be compared.

Scope: one seed and one run per tool, on a loaded machine. bsearch's edits were written later, with
past closures in view, which may favour it; permute.py may have been tried on some of these functions before, which counts
against it. permute.py first refused eight functions only
because unit-local headers were not copied next to the source; those were run again with the headers present.
