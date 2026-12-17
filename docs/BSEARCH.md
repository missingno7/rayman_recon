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

## Reason, then search (the loop for an agent, 2026-12-15)
Measured on the six lanes of wave r2 and the five of r3: about 300 to 650 tool calls per lane at a mean context of 140,000 tokens, so
nearly all tokens were the session reading itself again (35 to 90 million input tokens per lane, 0.1 million written). The searches
themselves cost no tokens and closed several functions alone. Hence the division of work:
1. `tools/best_bodies.py` collects the best body of every open function from src, worker copies and searches into build/best.
2. `tools/bsearch_all.py` runs unattended over them. A model only gets functions on which it has stalled.
3. `tools/packet.py UNIT FUNC` prints one compact text: body, declarations, DOS code with symbols, aligned differences, the first
   computational difference, STRICT functions with the same code (tools/like.py) and earlier notes. Read it once.
4. The model writes 5 to 30 bodies that test different CAUSES. `tools/round.py UNIT FUNC VARIANTS --lane DIR` scores them in one compile,
   searches spellings and orders from the best two, keeps the best body, checks an exact one in the real unit and prints a short report.
5. A fresh session per handful of functions, about twelve calls per function. An exact body ends the function.
Capsule: round.py records every tried cause and search per function (state/UNIT.FUNC), and packet.py prints that record for any later
session. A session may therefore forget its past: lanes run with a low compaction limit (`cx run ... -- -c model_auto_compact_token_limit=45000`).
In r3 the grown context was about 70 % of the weighted cost; the fixed part is 17,000 tokens per call, so fewer calls matter next.
`tools/members.py` probes the one cause the body search cannot try, how a global is declared (separate variable or structure member).
In MDK it closed eight functions. Over all 103 open Rayman functions (2,048 views) it closed none and left one strong lead,
build_active_table (1186 to 824 with the two fields of level_obj as separate variables; the Android symbol says it is one object).
`tools/contracts.py` probes the declared effects of the inline helpers an open function uses. All eleven INT3 pragmas of load.c said
`modify exact []`, a guess no STRICT function had confirmed. The plain `"int 3"` made load_big_ray and LOAD_ALL_FIX exact and
improved load_world and load_level. Dropping or adding single registers then found the INT 21h drive check (EBX too many:
LOAD_CONTINUE_SCREEN and InitPcSoundCard exact). Over the open functions no other declaration came out better (2026-12-16).
A merged pair of edits keeps the number of calls and assignments of one parent; before, half a statement move could repeat a call.
`tools/bsearch_valid.py` finds scalar locals that some path reads before setting them. The search, round.py and best_bodies.py refuse such a body unless the function in src
has the same path (2026-12-16: 30 saved bodies of 15 open functions were invalid, and four workers had each spent rounds on one). A label reached by goto counts as
setting everything, so read goto-heavy bodies by hand.

`tools/foreign.py` lists the instructions of open functions that no STRICT plain-C function contains. Run it before searching a function:
no spelling reaches inline code, and main, DO_MAIN_LOOP_PC_X, plot2line and others compile exactly once that group is one block (2026-12-16).
A low score is not a correct body: DISPLAY_FOND_MENU was one byte from DOS while it added a row offset twice. Read the last difference.

## Named choices (tools/choices.py, 2026-12-16)

Between one hand-written body and a blind search: a template is one body with `{| a ~~ b ~~ c |}` wherever you are unsure how the original was
written (type of a local, a value kept in a local or repeated, one statement or two). `python tools/choices.py UNIT FUNC TEMPLATE` climbs over
the combinations and the declaration order, about 60,000 bodies a minute. Use it when several plain choices interact, so that trying them one at a
time shows nothing: affiche.display2 went 867 -> 108 in a minute and affiche.display_text 1467 -> 1316 with the right control structure.
Then run bsearch from the result. `--length` keeps only bodies of the DOS length, for a function whose neighbours share its tail or whose
constants follow it.

Since 2026-12-17 the population is a 4x4 torus in which versions compete and mate with their neighbours only, each declared name has its own sort key (a
choice that adds a local leaves the order of the others alone), `<<` .. `>>` marks further declarations and `<<;` .. `>>` runs of assignments whose order is
free, and without a hit the DOS instructions that NO version produced are listed: there an alternative is missing. Idea and engine come from mdk_recon through
ai_decomp. affiche.display2 668 -> 108, frame.build_line_map 202 -> 192 with three instructions named as never seen, neige.do_flocons 384 -> 0 (STRICT).

**Low scores mislead near the end (2026-12-17).** The choice that gives the last wrong instruction often costs more elsewhere than it gains, because
the rest was tuned around the wrong form. What closed seven functions that had not moved for days (CalcSpeed, DISPLAY_ANYSIZE_PICTURE, build_line_map,
prepareNewMoskitoAttack, gauge, INIT_AFFICHE_GRAPHIC_SCREEN and, as a by-product, setMoskitoAtScrollBorder):
1. Write the template from the DOS code in plain C, not from the best body found so far (CalcSpeed: a body at 10 never moved, the plain one went 256 -> 0).
   Take the spelling of exact functions that do the same job: the graphics menu ends like its sibling screens, and their forms gave 8 -> 0.
2. Run choices.py and read the lines `score 147 had jle 0x1f WITH Y=2, w=1`. If that instruction is one DOS has and the best body lacks, repeat the search
   with `--pin 'Y=2, w=1'` although the score is worse, and add alternatives around it.
3. If no version ever had an instruction (the list "no version had"), the cause may lie outside the body. gauge needed `u32` instead of `s32` parameters
   in the prototypes of the two assembly routines it calls: with a signed parameter the compiler reuses the widened argument, with an unsigned one it
   widens again (`movsx` twice), and all other functions of the unit stay exact. Flip both prototypes together; one alone looked worse (191 -> 886).
Since then every second new population also keeps one instruction that the best version lacks (`missing`), so part of step 2 happens by itself.
`tools/slotsearch.py` settles the rest when only stack homes differ (gauge 33 -> 0).

## Templates without hand work (tools/autotpl.py, 2026-12-17)

`python tools/autotpl.py UNIT FUNC [COPY.c] --run --minutes 8 --jobs 10 --out BEST.c` makes the template from the body itself: types and scopes of locals, one
or two names for two roles, a value kept or repeated, for / while, one statement or steps, order of assignments and operands, an assignment after the branches or in
each of them. It starts near the given body (`--near`), so a close body stays close. `--rounds N` makes the template again from the best body.
The default leaves out spellings that rarely matter and ties x/y and w/h pairs together; `--full` has everything. Control: do_flocons from its old best body
(384) became exact in 13,380 versions with the default, stayed at 141 with another seed, and reached only 168 to 176 with `--full`. Starting far from the body
(`--near` below .7) was worse (1,031 to 2,040).
Best use: in turns with bsearch.py, each from the best body of the other, until neither moves. bsearch finds single edits, autotpl finds forms that need
several changes at once. First run over 52 open functions (2026-12-17, 2.5 minutes a turn): four exact (DO_FRUIT_REBOND, init_briques, DO_SOL_ENFONCE and, with
one more template, FonduOption), and INIT_OBJECTS 416 -> 82, calc_gros_type 86 -> 19, gauge 406 -> 220, collision_briques 659 -> 385.
Meaning is not checked, as in bsearch: only equal bytes count. A statement form that the generator does not know still has to come from reasoning.

## Counting the rotating register lists (tools/rovers.py, 2026-12-17)

`python tools/rovers.py UNIT FUNC [COPY.c]` lists every request to the rotating lists in order, with the register given and the instruction it served. If DOS
has the next register of the list at one place and all later ones agree again, look for one request more or less directly before it; if everything after it is
shifted as well, the original has a different number of such instructions (a constant store, a compare, an update in memory) from there on.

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

### Structure first (`--shape`, 2026-12-16)
With many locals the stack slots dominate the score and hide whether the source is right. `--shape` compares the instructions with the slots
left anonymous and counts the slots only afterwards. Order of work: template, `--shape` until nothing but slots differs, then bsearch or
another round of `choices.py` (it varies the declaration order all the time) for the slots. Differences besides slots, before and after (minutes of search, not hours):
basic.snapToSprite 101 -> 0 (then STRICT), affiche.DISPLAY_DEFORMATION 177 -> 0, menu.INIT_AFFICHE_ECRAN_OPTIONS 193 -> 8,
load.LoadPcxInVignet 154 -> 0, load.LoadPcxOptions 123 -> 0, load.LoadPlan0InVignet 159 -> 0, moteur.INIT_RAY 183 -> 0 (then STRICT). What to read off the remaining difference:
- loads that DOS does before the first store to a local whose address is taken: the original keeps them in locals (DISPLAY_DEFORMATION width/height);
- `shl r8,n; shr r8,7`: a one-bit bitfield read, not a mask (snapToSprite);
- an addition after two branches meet: it stands after the `if` in the source;
- **a slot among smaller ones gives the type**: homes are sorted by size, so a parameter stored between 16-bit locals is 16 bits wide even when
  the store is a dword (snapToSprite `x_offs`, declared s32 until then; with s16 the search closed in three minutes, without it not in twenty).
- a run of independent assignments (INIT_RAY, 35 of them): the scheduler hides the source order, so permute the statements themselves with the
  structural score; 150,000 orders (6 minutes) found one that reads naturally, and bsearch closed the rest in 28 seconds;
- two homes for what looks like one pointer or counter: two variables in the source, often one per branch or loop (the PCX loaders);
- a counter that DOS keeps next to a stepped pointer: `if (i < n) { p = buf; do {...; p++; i++;} while (i < n); }` keeps both, an indexed loop loses the counter.
`bsearch.py --shape` uses the same score for the general search; on three functions it was no better than the normal score (4 jobs, 7 minutes), so it
is an option and not the default.

## Walking over stack-home orders (NEGATIVE, 2026-12-16)
Seven open functions differ from DOS only in which stack slot holds which local (display_text_sin, INIT_AFFICHE_PAD_SCREEN, effect_helper_348a4,
PlaySnd, Bresenham, AFFICHE_ECRAN_OPTIONS, setBossReachingSpeeds). A walk that keeps every slot arrangement it meets, instead of the best score,
and goes on from all of them closed none: 4 to 8 minutes each, 45,000 to 223,000 bodies, 11 to 5,178 arrangements. Not adopted as a tool. The
order depends on all backend names (docs/COMPILER.md, stack homes), so the missing piece is a local or temporary we do not have, not an order.

**Why (PROVEN 2026-12-16).** The sort was read from the pinned compiler (RVA 70330, comparator 5eb49: flag 0x200 first, smaller size first, same id by
larger offset) and simulated; the simulation reproduces all five recorded sorts. Asking which single change of the name list gives the DOS slots:
AFFICHE_ECRAN_OPTIONS needs one name more, almost anywhere (2,633 places); LoadPcxOptions one more beside the hoisted loop constants;
display_text_sin and effect_helper_348a4 have five possible moves each. But 150 traced code-neutral edits of AFFICHE_ECRAN_OPTIONS all leave the
count at 138. The edit set cannot reach the original, so more search time on slot-only functions is wasted until a construct that adds a name is known.

**Follow-up (2026-12-16).** The declaration order is now computed instead of searched (`python tools/slotorder.py UNIT FUNC [COPY.c]`, about two
seconds for a trace, then thousands of orders a second; needs numpy and numba). `tools/slotsearch.py` judges source forms by the best homes any order can
reach. `--template T` takes the forms from a template, otherwise they are edits of the copy. A form that uses one home for two of DOS is penalised:
merging two variables lowers the number of wrong pairs and can never be right. Results: no order closes Bresenham (2 pairs left), PlaySnd (5),
setBossReachingSpeeds (3), LoadPcxInVignet (7), effect_helper_348a4 (7), LoadPlan0InVignet (19), DISPLAY_DEFORMATION (13), calc_gros_type (9), and edits of
those drafts closed none. setBossReachingSpeeds closed at once from a plain rewrite (docs/CAUSES.md H17). **Use it as a diagnosis: if no order works,
write the function again instead of searching on.**

## Testing the search itself (2026-12-16)
A search with a broken part still finds things, so a success proves nothing about the parts. Two tools ask questions with a known answer:
- `tools/bsearch_audit.py OUT.json`: breaks STRICT functions with one edit of the search and asks whether one more edit repairs them; breaks them twice and
  asks whether merge() joins the two repairs. Run it after every change of the edits or of merge(). Values now: 782 of 926 steps can be undone; before
  `tools/bsearch_undo.py` 648 of 889.
- `tools/bsearch_bench.py make | run | show DIR`: STRICT functions broken by K edits that each made the object worse. Compares settings or whole tool
  trees (`--root`) with equal numbers of variants and several seeds.

20 functions, 4 edits, 3 seeds, 20,000 variants (a run may finish its last round, so some use more):

| Search | solved of 60 | final score against the old search |
|---|---|---|
| before the audit | 8 | |
| + inverse edits, repaired merge | 12 | better 19, worse 3 (p = 0.001) |
| + every child of a state is tried, edits that never compile are skipped | 12 | better 23, worse 5 (p = 0.001) |
| the last one as a 24x16 grid, after the collapse was repaired | 10 | better 30, worse 15 (p = 0.04) |
| wave 23: + dead stores, place in the memory of failures | 9 | better 21, worse 9 (p = 0.04) |
| wave 23 + penalty for one home that stands for two | 10 | score has another meaning, not comparable |

Wave 23 solved fewer cases than the version before it (1 more, 4 fewer, p = 0.38): this can be chance, or the price of the extra edits. These cases never need
a dead store, so the benchmark can only show their cost, not their use (Bresenham was closed by one).

Grid against pool with the same tools: 2 cases more and 4 fewer solved, final score better in 19 pairs and worse in 25 (p = 0.45): no difference.

The three seeds of one function are not independent, so the p values are somewhat too good. The second step alone shows no difference (better 13, worse 8,
p = 0.38); it stays because it removes a blind spot. The cases are easier than open functions in one way: here the right edits certainly exist.

Dead stores (`tools/bsearch_dead.py`) are part of the edits since the first function that needs them. Always in use: they cost 3 to 5 variants per statement.
Whether they should wait until a body is close is open (see the table above).

## The population on a grid (`--grid WxH`, 2026-12-16)
**The table below was measured with a defect:** neighbouring cells copied each other, and after 40 rounds 384 cells held 8 different objects. Now a cell is
mostly its own parent, and a cell does not take an object that one of its neighbours already holds.

Every state lives in a cell of a torus and competes and mates only with its four neighbours (idea: github.com/missingno7/revo). A cell takes the
best of 12 children that is at least as good as its content; 30 % of the rounds merge two neighbours. Paired benchmark on functions that are STRICT
today, restarted from the body before they matched: 80,000 versions, 6 processes, seed 1.

| Function (start score) | pool | grid | grid, crowding limit |
|---|---|---|---|
| DISPLAY_ALL_OBJECTS (30) | exact at 49,221 | 30 | 30 |
| mereDenisExplodeBombs (20) | 10 | 20 | 20 |
| LOAD_CONTINUE_SCREEN (55) | 55 | exact at 73,800 | exact at 64,563 |
| SET_ACTIVE_FLAG (61) | 61 | 61 | 61 |
| determineRayAirInertia (76) | 76 | 76 | 76 |
| ChangeDeltaPosXJumelleWithLimit (112) | 100 | exact at 9,269 | exact at 13,898 |
| restore_gendoor_link (184) | exact at 13,507 | exact at 9,332 | exact at 9,328 |
| sub_3A7B4 (220) | exact at 36,994 | exact at 9,467 | exact at 9,463 |
| effect_helper_15e60 (275) | 226 | 230 | 238 |
| sub_19790 (338) | 191 | 191 | 191 |
| AFFICHE_PAD_SCREEN (419) | 139 | 84 | 205 |
| set_rubis_list (471) | 186 | 186 | 186 |
| sub_35F70 (542) | exact at 15,697 | exact at 4,753 | exact at 4,753 |
| pcmain main (599) | 549 | 563 | 534 |
| **solved** | **4 of 14** | **5 of 14** | **5 of 14** |

One seed, so this shows no general winner. The two modes solve partly different functions, and where both solve one the grid needed 25 to 70 % of the
versions. On six functions that are still open (60,000 versions each, from our old drafts) the grid gained nothing. The crowding limit (`--crowd N`: an
object may fill N cells) added nothing either.
Use the pool first and the grid as a second opinion.

Also new: `--variants N` stops after N versions. Compare modes by versions, not minutes: other programs on the machine changed our speed by a
factor of ten. The check for unset locals moved into the workers; in the main process it took a third of the run time. `--levers` adds tests that are
never true (docs/COMPILER.md, SYNTHETIC, last resort).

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
