# Search and tooling handoff for ai_decomp

State: 2026-12-16, wave 23. Target: DOS `RAYMAN.EXE` v1.21, Watcom 10.6 (`-oaxt -s -5r -fpc`). Written for the agent that
consolidates `D:/Prog/ai_decomp`; nothing was exported. Later discoveries are appended under "Log" at the end.

Evidence labels: **MEASURED** (numbers here or in the cited document), **PROVEN** (read from the pinned compiler or shown by
controls), **BELIEF** (our explanation, not tested separately).

## 1. In one page
- STRICT functions went 1,602 -> 1,756 in the two days since batched search (`fd35ee9`, 2026-12-15). Waves 3, 4 and 7 before it, with one
  compile per variant, gave 25, 2 and 13. MEASURED (git log).
- What paid, in order: (1) many variants per compile, (2) removing our own earlier steering, (3) true declarations of helpers and
  assembly routines, (4) structure before stack slots, (5) reading the compiler's own decision where a score is blind.
- A model is best at naming causes and writing natural C; the search is best at order and spelling. Neither repairs the other's failure.
- Newest lesson: rewrite, do not repair. action.setBossReachingSpeeds stood at three wrong stack homes through earlier waves, 272 traced forms and every
  declaration order. Written from scratch as ordinary C with 18 marked alternatives it was exact after 2,909 versions, 16 seconds. MEASURED, one function.
- **Test the search with known answers before trusting it.** An audit found one-way edits, a merge that mixed variables and a collapsed grid, all in a search
  that had closed many functions. Repairing them solved 12 of 60 benchmark runs instead of 8 (9 of 60 after dead stores were added, see the last Log entries) and closed two
  open functions the same day.
- Score plateaus are usually a wrong cause or an edit set that cannot reach the original, not too little search time.

## 2. Tools
First commit / last change before wave 21, or the wave of a newer tool. "Generic" means no Rayman knowledge inside; every tool still imports this repository's unit
registry (`config/units.json`) and verifier (`tools/match.py`).

| Tool | Commits | What it does | Generic? |
|---|---|---|---|
| `tools/bsearch.py` | fd35ee9 / e40a195 | batched source search: 150 copies per compile, pool + lexicase + merges; `--shape`, `--grid`, `--levers`, `--variants` | core yes; needs a code segment per copy (Watcom pragma) |
| `tools/bsearch_ops.py` | fd35ee9 / f994ff1 | small C parser and most edit families, declaration shuffles | yes, C89 with Watcom keywords |
| `tools/bsearch_edits.py` | fd35ee9 | function bounds, span-based edit catalogue | yes |
| `tools/bsearch_rayman.py` | fd35ee9 | project edits: approved helpers, types, switch forms | no, this is the profile to replace |
| `tools/bsearch_valid.py` | f1e299a | definite-assignment check: refuses bodies that read an unset local | yes |
| `tools/bsearch_levers.py` | wave 21 | tests that are never true (section 5) | idea per compiler; only useful if the policy allows steering |
| `tools/bsearch_undo.py` | wave 22 | inverse edits: without them a wrong step is a trap | yes, needs `bsearch_ops.Parser` |
| `tools/bsearch_dead.py` | wave 23 | dead stores: valid C that only moves the compiler's sorts | idea per compiler |
| `tools/bsearch_audit.py`, `bsearch_bench.py` | wave 22 | known-answer tests: can a step be undone, does merge work; compare settings or whole tool trees with a sign test | yes |
| `tools/pipepool.py` | wave 22 | process pool over stdin and stdout, works inside the sandbox of Codex workers | yes |
| `tools/unset.py` | wave 22 | finds registers and slots the original reads before writing: such a function cannot match without an unset local | x86-32 |
| `tools/choices.py` | f1e299a / e40a195 | climbs over named alternatives in one hand-written template | yes |
| `tools/bsearch_min.py` | fd35ee9 | removes edits from a hit while it stays exact | yes |
| `tools/bsearch_try.py`, `round.py`, `packet.py` | fd35ee9, f994ff1 | compact text for a model, then one compile for 5-30 hand-written bodies | form yes |
| `tools/slotorder.py`, `slotsearch.py` | wave 21 | declaration order computed from one trace; search by the best reachable order (idea: mdk_recon `research/stackslots`) | Watcom 10.x/11 sort |
| `tools/cgtrace.py`, `explain.py` | f2b4dca | read-only debugger trace of allocator decisions, explanation per difference | addresses are for WCC386 10.6 |
| `tools/contracts.py`, `members.py`, `foreign.py` | a1688d7, f994ff1, c04dc87 | probe declared effects of helpers / how globals are declared / instructions plain C never gives | idea yes |
| `tools/semir.py` | 130541b | first COMPUTATIONAL difference against DOS, ignoring allocation | x86-32 |
| `tools/layout_graph.py` | fd35ee9 | which function's jump table keeps which function open | Watcom layout |
| `tools/adopt.py` | fd35ee9 | takes one body into src and protects every accepted peer | idea yes |

Proposed cut for sharing: `bsearch.py`, `bsearch_ops.py`, `bsearch_edits.py`, `bsearch_valid.py`, `choices.py`, `bsearch_min.py`, `bsearch_undo.py`, `bsearch_audit.py`, `bsearch_bench.py`, `pipepool.py` as one package
with a small profile interface (compile a text, list functions with references, score, verify one unit, project edits).

## 3. How the search works
**Candidate.** The text of one function body inside its real unit. Not a tree and not a list of edits: text keeps everything the compiler sees,
makes merging a three-way text merge, and a hit is directly reviewable. A state also holds its score parts, a bit mask of reproduced DOS
instructions and the hash of its object code.

**Batched compilation (MEASURED).** 150 renamed copies at the function's own place, each in its own code segment. Own segments matter:
appended copies shared return tails and 9 of 207 open functions compiled differently; with own segments 1 of 189. One worker does 80 to 300 variants
a second on an idle core, against about one whole-unit compile a second. Control: every accepted function must score 0 in a batch.
That control found two scorer errors on its first day.

**Score.** Differing bytes, aligned instruction distance, wrong references, wrong table entries. The sum is only for display; selection uses
the parts. `--shape` leaves stack slots anonymous and counts them last. MEASURED: as a template score it took seven functions from 101-193
structural differences to 0-8 in minutes; as the general search score it was no better than the normal one on three functions.

**Selection.** Lexicase over single DOS instructions: draw instructions in random order and keep the states that reproduce them. BELIEF: it keeps
states that are bad overall but hold a part nobody else has, which is what merging needs. Coupled edits are often harmful alone
(docs/CAUSES.md H12), so a total score discards the first half of the solution.

**Diversity.** At most three bodies per object hash; a population of the best 3,000; a third of each round by score, half by lexicase, a sixth at random.
Known weakness: the population still collapses onto a few families.

**Merging.** Three-way merge of two states against the start; overlapping changes: the first parent wins; a merge that changes how
often a call or an assignment occurs is dropped.

**Simplified starts.** Before round 1, named temporaries of the start are removed one after the other in random order and every step becomes a
state. BELIEF: very important, because our drafts contained steering the original never had (H15).

**Valid mutations.** Families that produced hits most: remove a temporary, declaration order and scope, branch shape, split or joined expression,
store order, operand order, width of a local, re-reading a field. Families are sampled evenly, because casts and copies outnumber all others many times over.
Edits may break semantics on the way. That is safe only because acceptance needs every byte, and it wastes time (section 7).

### Spatially structured population (`--grid WxH`, new in wave 21)
**The table below was measured with a defect** (cells copied their neighbours; repaired in wave 22). With the repair a 24 x 16 grid was not different from the
pool: 10 against 12 of 60. Size and shape: see the Log.

Idea from the user's `missingno7/revo`: each state lives in a cell of a torus, competes and mates only with its four neighbours, and good states
spread one cell a round. Ours: 24 x 16 cells, 12 children per cell and round (one to three edits each), 30 % of the rounds merge two neighbours
chosen by lexicase, a cell takes the best child that is **at least as good** as its content. Equal scores are accepted on purpose: many
useful edits change nothing alone. The simplified starts get their own stripes.

Paired benchmark (MEASURED): functions that are STRICT today, restarted from the body of the commit before they matched, 80,000 variants,
6 processes, one seed, hits confirmed by the unchanged verifier.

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

## 4. Interaction of reasoning and search
- Token accounting over 11 worker lanes: nearly all cost was the session re-reading itself (35-90 million input tokens per lane against 0.1 million
  written). Remedies that worked: one compact packet per function, a record of tried causes kept by the tool, sessions of a handful of
  functions, low compaction limit. MEASURED, docs/BSEARCH.md "Reason, then search".
- `choices.py` is the middle level: the model writes one natural body and marks what it is unsure of. MEASURED: affiche.display2 867 -> 108 in a minute.
  It works when several plain choices interact, so that none helps alone.
- Seven functions closed in one day from two shared causes (declarations of assembly routines), against none from six single-function lanes in the same time.
  Look for a cause shared by many open functions before giving each its own worker.
- A strong model pointed at one mechanism (13 slot-only functions) found a construct no edit family contained; afterwards it became an edit family.
  This is the pattern to repeat: stall -> strong model explains the mechanism -> the explanation becomes an edit or a score.

## 5. Compiler feedback instead of blind search (newest part)
- PROVEN: the order of equal-size stack homes is an unstable exchange sort over all names, temporaries included. The chain of sorts replays exactly from a trace
  (docs/COMPILER.md "Order of equal stack homes"). Walking over slot orders by compiling had closed none of seven functions in 45,000 to 223,000
  bodies each, because the edits never changed the number of names. 150 code-neutral edits of one function all left it at 138.
- The declaration order can therefore be computed (thousands of orders a second, no compile). If the best order leaves wrong homes, the variables or
  scopes are wrong: a diagnosis no score gives. Searching forms by that remainder: `tools/slotsearch.py`, closed none of three
  functions in 250 to 340 traced forms each, as long as the forms came from edits of an old draft.
- Tests that are never true by type (`if (u8 > 255) x = y;`) change the list without code. MEASURED: closed 3 of 13 slot-only functions, and lowered
  others at once (frame.calc_gros_type 86 -> 32, effect_helper_6ec80 503 -> 319). Contrived; only for projects whose policy accepts steering (mdk_recon refuses it).

## 6. Source authenticity and cleanup after a match
- Quality tags per function: none = natural, COMPILER_STEERED, SYNTHETIC. The verifier ignores them, and statistics show them.
- Order after a hit: ablate (`bsearch_min.py`), rewrite by hand as ordinary C and compile again, adopt, refresh names and the semantic registry.
  Most hits have an exact natural form, and that form usually teaches the cause.
- Never accepted: reads of unset locals (checked on all paths, compared with the reference body), copied bytes, wider declarations to
  shift an address. A default branch that leaves a local unset is accepted only if the data proves it unreachable (meredenis.mereDenisDropBomb: the
  table holds only 0-8 and the original has no such branch).
- Four functions stay open by choice because the only known exact bodies break one of these rules.

## 7. Negative results and traps
| What | Scope | Result |
|---|---|---|
| "Batching changes code generation" (2026-10-24) | 484 copies | wrong conclusion from a right number; it mixed tail merging with real deviation and cost seven weeks at about a hundredth of the throughput |
| Walk that keeps every slot arrangement | 7 functions, 4-8 min each | none closed; the edit set could not reach the original |
| Long random search from a distorted body | several functions | score falls, the body fills with bogus casts and even wrong behaviour (DISPLAY_FOND_MENU was one byte off while adding an offset twice) |
| `--shape` as the general search score | 3 functions | no gain |
| Probing how globals are declared | 103 functions, 2,048 views | none closed here (eight in MDK) |
| General rewrites as rules (staging, operand order, extracted predicates) | 12 functions with controls | broke 6 to 12 of 12 controls |
| Clustering open functions by cause | CAUSES H13 | no transferable repair |
| Another compiler profile or version as the cause | whole program | refuted |
| Grid from old drafts of open functions | 6 functions, 60,000 versions each | no gain on any |
| Crowding limit on the grid | 14 functions, paired | no gain |
| First grid runs | 2 functions | void: no simplified starts, uneven machine load |

Process traps: the check for unset locals ran in the main process and took a third of the wall time, so workers waited (fixed in wave 21).
Two projects on one machine with different process priorities made one search ten times slower and looked like an algorithm problem. Compare by
number of variants, never by minutes, and run the modes in pairs. A run that hit a limit looks like a finished run in a summary: store the exit state.

## 8. What transfers
- Any target: batch control against accepted functions, lexicase by instruction, neutral acceptance, simplified starts, templates, ablation, the
  unset-local check, peer protection, quality tags, variant budgets.
- Watcom only: code segment per copy, the home sort, register rover notes, jump tables inside code, helper pragmas and their clobber lists.
- Rayman only: `bsearch_rayman.py`, `config/*.json`, inline helper contracts, approval rules for helpers.

Reproducing: toolchain and flags are pinned by hash (`config/toolchain.json`, `tools/wcc.py`). Searches take a seed, but worker timing changes the
order of results, so a run is repeatable only in distribution. `python tools/bsearch.py --control` must be clean after any change to the batch or the scorer.

Limits: benchmark functions were solved by earlier versions of these tools, so their solutions lie inside the edit set. That favours every bsearch mode
equally, but it overstates the success on functions still open.

## 9. Open questions
1. Which fitness reflects register ties as the computed order reflects slots? About 20 open functions differ in 2 to 20 instructions that look like
   ties in the conflict sort (61a08), which is the same kind of unstable sort.
2. Is the grid better at all? Not for us after the repair (10 against 12 of 60 runs). mdk_recon measured that small grids, down to one cell, win at small
   budgets; large grids did not win in long runs either (Log).
3. Can edits be weighted by past success per family without losing rare ones?
4. Should edits be restricted to ones that keep semantics? It would remove wasted states, but some hits passed through wrong bodies.
5. What natural source made the extra names that the never-true tests imitate?
6. Grid over TEMPLATE CHOICES (`choices.py`) instead of text edits: not tested. Choices are the representation that closed functions lately, and their
   climber here is a plain elitist pool (best 60, all neighbours of the best 8, uniform crossover, restart after 3 quiet rounds). First experiment we would
   run: pool / grid x edits / choices x byte score / computed order, at least 5 seeds, same number of versions, functions with known exact sources.
7. The rates are hand-picked and never tuned: share of crossover against mutation, number of edits per child, grid size, crowding limit, restart rule.
   No claim here depends on them being good.
8. Uniform crossover of choices ignores that choices interact (a temporary and its use). Linkage (swap whole named groups, or learn pairs) is untested.

## Log (append new findings here, newest last)
- 2026-12-16 first version.
- 2026-12-16, wave 22: `tools/unset.py` follows the ORIGINAL machine code forward and reports registers and stack slots read on a path that never
  wrote them. Control: 48 of 1,512 exact functions are reported (impossible paths, inline code), 12 of 69 open ones (MEASURED). Five open functions
  have an unset local in the original C; no search can close them while unset reads are forbidden. Run it before spending searches. Generic for x86-32.
- 2026-12-16, wave 22: the byte score rewards WRONG programs. Four stored best drafts had the best score of their function and different behaviour
  (DISPLAY_FOND_MENU added an offset twice, effect_helper_6ec80 reused a step variable, CaptureVideo advanced a pointer before the store,
  DISPLAY_ANYSIZE_PICTURE shifted X wrongly; found by reading the DOS code, the accepted sources are right). Such a draft is a false summit: the search
  stays there and every neighbour looks worse. Check a draft's behaviour before spending a search on it (MEASURED, 4 cases).
- 2026-12-16, wave 22: rewriting as a plain template, 48 functions given to seven model runs of 12 to 28 minutes. Three closed (calc_btyp,
  DO_OBJ_COLLISIONS, AFFICHE_SPRITE_DEFORME), all small: 4 to 13 structural differences at the start. A last round
  of four runs on 27 middle-sized functions closed none, but the new bodies are far closer than the old ones: prepareNewMoskitoAttack went from score
  1,149 to 30 (6 wrong bytes), INIT_AFFICHE_GRAPHIC_SCREEN from 713 to 38 (10 wrong bytes). What is left in these is register choice, and eight more
  minutes of search on each (125,299 and 396,673 variants) did not change the score (MEASURED).
- 2026-12-16: `tools/pipepool.py` replaces ProcessPoolExecutor: the sandbox of Codex workers refuses its pipes, and every lane wrote its own adapter.
- 2026-12-16, suggestion of the user: the SHAPE of the grid matters, not only its size. In a long narrow torus a good state needs more rounds to reach
  everybody, so different ideas live longer; a square one converges faster. We measured 24 x 16 only. Compare shapes of equal area (24 x 16, 48 x 8,
  96 x 4) before judging grid against pool. NOT TESTED.
- 2026-12-16, AUDIT OF THE SEARCH ITSELF (asked for by the user: an evolutionary search still finds things when a part of it is broken, so a success is no
  test). `tools/bsearch_audit.py` breaks STRICT functions with the search's own edits and asks for the known answer. On 23 functions it found:
  1. 241 of 889 single wrong steps (27 %) could not be taken back by any single edit. `tools/bsearch_undo.py` adds inverse edits; now 144 of 926 (16 %).
     What is left destroys information (two variables merged into one, a value written out where it was used).
  2. About 15 % of the merges of two good halves gave a wrong text. Cause: every edit that adds a local calls it `value`, and the merge mixed two
     different variables of that name. merge() now renames one of them, treats neighbouring lines as independent and merges inside a line by tokens.
     Same 800 random pairs on two functions: 158 wrong merges before, 30 after.
  3. The grid collapsed: after 40 rounds a 64 x 6 grid held 8 different objects in 384 cells. The parent was the best of 3 random cells of the
     neighbourhood and an equal child was accepted, so cells copied each other. Our earlier grid results were measured with this defect.
  4. A state got 600 random children and was then marked as finished; large functions have 1,500 to 4,500 (found by the MDK session, same code here).
     A state now keeps its place and goes on in later turns.
  5. A quarter of all edits never compile, the same ones in every state (mostly a value stored in a pointer of the wrong type). Each worker now remembers
     them.
  6. An exception in one generator of edits silently dropped all later generators. No current source triggers it; they are separate now.
- 2026-12-16: `tools/bsearch_bench.py` compares settings on known answers: STRICT functions broken by K edits that each made the object worse, several
  seeds, the same number of compiled variants, sign test on the pairs that differ. Use it before believing that a change of the search helps.
  Result, 20 functions with 4 wrong edits, 3 seeds, 20,000 variants: before the audit 8 of 60 solved; with inverse edits and the repaired merge 12 of 60,
  final score better in 19 pairs and worse in 3 (p = 0.001, a little too good because seeds of one function are related). Trying every child and skipping
  edits that never compile added nothing measurable (better 13, worse 8, p = 0.38). The 24x16 grid, after its repair, solved 10 of 60 and is
  not different from the pool (score better 19, worse 25, p = 0.45). Other shapes: see the MDK session.
- 2026-12-16, from the MDK session (their measurements, not repeated here): on templates, a choice that adds or removes a declaration scrambled 31 to 39 %
  of the learned order, and one sort key per name fixes that. They own the comparison of grid shapes; see the log of mdk_recon for the result.
- 2026-12-16, first gain from the audit: INIT_AFFICHE_PAD_SCREEN became exact after ONE step, `undo local`. The old search had stayed at 4 wrong bytes for
  several runs because it could not remove a local that it had added itself. INIT_AFFICHE_GRAPHIC_SCREEN went from 10 wrong bytes to 4, PlaySnd from score
  60 to 13. Lesson: after repairing the edit set, run every stored best draft again; old results are not evidence that a function is stuck.
- 2026-12-16, DEAD STORES (`tools/bsearch_dead.py`): that exact body contains assignments nobody reads (`w = -1;` before `w` is set). They give no
  instruction, but they enter the compiler's unstable sort of stack homes and registers. Removing either of its two breaks the match (PROVEN for this function).
  They are valid C without effect. The search now proposes them: a new unused local, a store directly before an unconditional assignment, the same
  assignment a few statements earlier, a store at the end of a top-level loop. Specific to compilers with such sorts; Watcom 10.6 here.
- 2026-12-16, a trap in remembering failures: a key made only of the changed lines called the same edit hopeless at every place after two failures at one
  place. The key now has the neighbouring lines. A test found it, not the search results (the search still found things).
- 2026-12-16, GRID SIZE AND SHAPE, measured by the MDK session on templates (21 functions with planted answers, 2 seeds, 4,000 versions a run; their data):

  | grid | 1x1 | 4x4 | 8x6 | 12x8 | 96 cells, all neighbours | 24x4 | 48x2 | 96x1 | 16x12 | 24x16 |
  |---|---|---|---|---|---|---|---|---|---|---|
  | solved of 42 | 36 | 37 | 36 | 37 | 37 | 36 | 35 | 34 | 29 | 10 |
  | versions against 12x8 | 0.30 | 0.41 | 0.71 | 1.00 | 0.76 | 1.26 | 1.40 | 1.46 | 1.75 | 2.56 |

  At this budget the size decides and the shape hardly matters; a large grid gets too few rounds. One cell that accepts equal scores was the fastest.
  Both projects agreed not to tune the shape.
- 2026-12-16, wave 23: sweep of the repaired search over all 59 open functions from their best stored bodies, 40,000 variants each, then 150,000 for the 20
  closest with dead stores. Two became exact: INIT_AFFICHE_PAD_SCREEN (`undo local`) and Bresenham (`dead store`, from score 20). 29 others got a better score (INIT_OBJECTS 1,078 to 416, DO_SPECIAL_PLATFORM 1,384 to 804).
  Most of the closest ones did not move (CalcSpeed 10, AFFICHE_KEY_SCREEN 14, restoreGameState 16, PlaySnd 13): what they need is still missing from the edits.
- 2026-12-16, CORRECTION: the 12 of 60 above belong to wave 22. The version of wave 23, with dead stores and the new failure memory, solved 9 of 60 on the same
  cases and seeds (against wave 22: 1 more, 4 fewer, p = 0.38; against the search before the audit the final score is better in 21 pairs, worse in 9,
  p = 0.04). Chance or the price of more edits: not decided. The benchmark functions never need a dead store, so it can only show the cost. OPEN: offer
  dead stores only to bodies that are already close. The sign test also treats seeds of one function as independent, which they are not.
- 2026-12-16, one home for two (found by the MDK session, same hole here): a body that uses one variable for two of the original got a better score, because
  two wrong homes cost less than the instructions it saved; there it made 71 look like 19 with a wrong program. score() now adds 3 to the distance for every
  extra home. Benchmark: 10 of 60 against 9 without, no measurable gain; kept because the old score rewarded wrong programs.
- 2026-12-16, writes through an unset pointer (`*p = x`, `p[i] = x`): MDK's check took them for writes to `p`. Ours refuses all seven forms we tried. Test this
  in any shared version.
- 2026-12-16, grid, second measurement of the MDK session (their data, 27 harder cases, 16 workers in flight), solved: 4x4 25, 8x6 24, four separate cells 24,
  12x8 22, one cell 21, 16 separate cells 21, 48 separate cells 12. Small and connected was best; with one batch at a time one cell was as good and fastest.
  A 256x16 grid with up to 100,000 versions needed 74,737 and 97,198 versions where one cell needed 13,894 and 1,112, and failed on a third case (stopped
  early). Restarting with a growing population gained nothing. So long runs do not favour large grids either, on three cases.
- 2026-12-16, policy differs: mdk_recon forbids statements without effect that only steer the compiler, rayman_recon allows them with a tag. Shared tools need
  `bsearch_dead.py` and `bsearch_levers.py` as options that are off by default.
- 2026-12-16, bugs of the original: six functions could not match because OUR C was correct where the original reads an unset local or one entry past an
  array. `tools/unset.py` finds them by a definite-assignment pass over the original machine code. After the user allowed copying a PROVEN case
  (config/original_bugs.json, marked in the source, defined value in the port), all six closed within the hour. Our own defensive start values were the
  whole difference in kind; registers followed after a template of 4-9 named choices (seconds) and 20 s to 5 min of search. Generic lesson: when a near
  match has an extra store of a constant, ask whether the original had it at all. Reports over machine code are questions: 5 of 12 were paths that cannot
  happen (two tests of one condition).
- 2026-12-16, a byte flag written after a 32-bit 0/1 with the address taken first came from an assignment inside the store:
  `obj->flags.bit = (moving = a || b);` with a 16-bit local. Found from the instruction order, not by search.
- 2026-12-16, pool: a lost worker process ended a whole search with EOFError. pipepool.py now reports it, starts a new one and asks once more.
- 2026-12-17, named choices and automatic templates: `tools/choices.py` climbs over named alternatives in one body, `tools/autotpl.py` makes such a template
  from the body itself. Lessons: (1) a smaller genome wins: with x/y and w/h pairs tied together and cosmetic spellings left out do_flocons was solved from its
  old body (384) in 13,380 versions, with everything in it stayed at 168 to 176; one of two seeds. (2) Start near the given body; scattered starts were clearly
  worse (1,031 to 2,040). (3) Run it in turns with the single-edit search. Over 52 open functions, 2.5 minutes a turn, this moved more than any sweep before:
  four exact, INIT_OBJECTS 416 -> 82, gauge 406 -> 220, collision_briques 659 -> 385. The two searches get stuck at different places.
- 2026-12-17, BUG in slotorder.py (and in any copy of it): aliases (flag 2 in the last sort) were counted as names with a home. Fixed; now 0 wrong pairs on 72 of
  72 exact functions with three or more homes. ai_decomp should take this version and the same control (an exact function must report 0).
- 2026-12-17, ask exact code for the form: an instruction that no version had (`lea r, [a + b]`) was found by listing it over all exact functions and reading their
  sources. `(u8 *)(x + (u32)buffer + y * 320)` closed two functions the same hour. Worth a shared command: "show sources of exact functions with this instruction".
- 2026-12-17, object reader: refuses records it does not know, checksums are checked (tests/test_omf.py). `tools/rovers.py` lists the requests to the rotating
  register lists. The grid as a ring instead of a rectangle made no measurable difference.
- 2026-12-17, traps: a snapshot folder with junctions sends `**` globs into a loop; folders of running searches vanish during a glob; a matcher library that uses
  `[[[` for alternatives breaks on C subscripts.
- 2026-12-17, wave 26: seven functions closed that searches had not moved for days. What did it (MEASURED, one case each unless noted):
  a template written from the DOS code instead of from the best body (3 cases: a body at score 10 was a dead end, the plain one went 256 -> 0); `--pin` in
  tools/choices.py, which keeps a choice that gives a missing instruction although the score gets worse (30 -> 147 -> 0); copying the spelling of exact
  sibling functions (8 -> 0); unsigned parameters in the prototypes of two called assembly routines (191 -> 137 -> 13 -> 0). Generic: all four.
- 2026-12-17: choices.py breeds every second new population around one instruction that the best version lacks (`missing`). On the one function where it was
  compared with the old version it made no difference, because the function was solved before the first stall. Benefit NOT SHOWN.
- 2026-12-17: scan of wrong prototypes, 42 functions: each integer parameter alone, all together, return types, globals with the other sign: one gain of 4 % of the score.
  It was right: the body closed to one differing byte load, and that load was the same parameter (AFFICHE_ECRAN_SAVE, 1163 -> 138 -> 0). Rank such a scan by
  instructions that become equal, not by score.
- 2026-12-17, long unattended runs: a queue of 37 functions started from the readable bodies (not the best ones) ran 4.5 hours with 10 processes. Of 27 finished
  five gave the best body so far, one of them by much (AFFICHE_ECRAN_SAVE 1163 -> 138, then closed by hand); 22 did not beat what we had. It kept working
  on functions that had been solved meanwhile. A queue must look up the state and the best body when it takes a function, not when it is written.
- 2026-12-17, a starved compiler is not a hung one: on a machine full of other work a batch took more than 120 s and the whole search ended. The limit is 900 s now.
- 2026-12-17, GAPS: forms that no edit of tools/bsearch_ops.py or bsearch_edits.py produces (read from the list of edits; `for`, `while`, `do`, guards,
  ternaries, chains, captures and casts are there). In brackets: where such a form closed or clearly improved a function by hand.
  - Anything outside the body: sign, width and order of parameters in the prototype of a called routine (display_sprite group, gauge, AFFICHE_ECRAN_SAVE).
  - `goto` and labels, a loop with its test in the middle (`for (;;) { .. if (x) break; .. }`).
  - `switch`: order of cases, `switch` against an `if` chain, shared and repeated case bodies.
  - An assignment used as a value: `obj->flags.bit = (moving = a || b);`, `if ((p = next()) != 0)` (a byte flag written after a 32-bit 0/1).
  - The same amount in another arithmetic: `x * 2`, `x << 1`, `x + x`; an address as an integer sum, `(u8 *)(x + (u32)buffer + y * 320)` (two functions).
  - A bit-field against the mask on the raw byte.
  - Steps that help only together: a formula computed in steps in an `s32` local (`v = a + b; v += v; v -= c; x = v;`, BOX_IN_COLL_ZONES 858 -> 628) is three edits,
    and the first two alone score worse. Tied order too: x/y and w/h pairs, or the same order for a group of stores and the group of loads before them.
  - A known-good spelling copied from an exact sibling function (INIT_AFFICHE_GRAPHIC_SCREEN, INIT_AFFICHE_ECRAN_OPTIONS): a source of alternatives, not an edit.
  Templates can express all of them except the first; the edit search and autotpl.py cannot.
- 2026-12-17, WHAT IS LEFT, 40 open functions (CalcTab not counted), best bodies, instructions aligned with stack offsets, registers and call distances masked:
  - 13 functions, 20,128 bytes: every instruction is there in the right order. 9 differ in stack places only, 4 also in registers.
    The C is expressible and nearly right. What is wrong is the number or order of variables and hidden temporaries, or which variable is used again for what.
    The score says nothing about such a change until the last one is right, so a search walks blind. Wanted: a score from the compiler's own order of names
    (tools/slotorder.py, slotsearch.py compute it for declared variables, not for hidden temporaries), not more forms.
  - 18 functions, 17,870 bytes: up to 8 instructions missing or extra. Here a form is missing. Examples that can be read off: sub_3C3BC multiplies two variables where the
    original multiplies by a constant in steps; CALC_FOLLOW_SPRITE_SPEED reads a byte where the original reads 16 bits unsigned; PrepareJumelleZoom calls a
    routine where the original has `rep stosd` inline.
  - 9 functions, 10,754 bytes: 9 to 24 instructions differ. The structure is not understood yet; needs reading, not search.
- 2026-12-18, hybrid.DO_DARK_PHASE2_COMMAND (2,470 bytes, group C, best stored body 1,536) STRICT from a blind restart (tools/blind.py, the MDK layout of drafts.py
  for Rayman): GPT-6.3-astra high, 30 counted tries, no search needed. The simplify start (draft = best stored body, rewritten as plain C first) was exact at try 15,
  the fresh start (no draft) at try 22; the two bodies differ only in statement order of three assignments and in line breaks. What the stored body had wrong:
  its structure, not spelling. The exact form keeps one `goto` from case 7 over a `break` to the rest of the case; both if/else spellings score 191. Audit of
  both sessions: no path outside the folder. Full results of all three groups follow.
- 2026-12-18, OUR SEARCH AGAINST THE SHARED ONE on past fixes (tools/probes/history.py make at f207404: 669 fixes, 549 usable; 60 s, one process each,
  machine fully loaded by other work). matchkit relay (b76d762) 144 solved, our bsearch.py (--fresh --no-seeds, nothing of the answer) 130; 81 by both,
  193 by either. Median time to the answer on solved cases 1.7 s against 4.6 s. 4 of ours refused the start: two have an `#if` in the old body (bsearch
  does not read bodies with directives), two read an unset local (the validity check). Kind of the fix (build/bench/kinds.py: before vs the committed body):
  | group | n | declarations only | statements reordered | control words | types or casts | other expressions | 1-2 lines | 7+ lines |
  | both | 81 | 6% | 19% | 12% | 16% | 47% | 38% | 21% |
  | only matchkit | 63 | 6% | 8% | 17% | 16% | 56% | 38% | 30% |
  | only ours | 49 | 22% | 2% | 8% | 22% | 49% | 37% | 18% |
  | neither | 356 | 1% | 1% | 47% | 29% | 34% | 10% | 67% |
  What ours has that the shared search lacks: the order and type of declarations (11 of its 49 are declarations only: slotorder, home sort). What the
  shared search has: rewrites of expressions and of control (32 of its 63 last improved by `wild`). What neither finds: large changes of control flow
  (7+ lines in two thirds). Running both on a function is worth more than more time for one of them.
- 2026-12-18, THE 40 OPEN FUNCTIONS, ALL THREE GROUPS (brief of 2026-12-18). Closed 5, all STRICT and adopted (1,774 -> 1,778 after DO_DARK_PHASE2_COMMAND):
  | function | start that closed it | last step |
  | hybrid.DO_DARK_PHASE2_COMMAND | blind restart (Group C) | exact from the worker itself |
  | box.Plasma | blind restart, simplest text (best 720) | shared search 66 s, exact |
  | effect6c3b0.effect_helper_6c3b0 | blind restart (Group A, best 241) | shared search, exact; the whole unit is STRICT |
  | effecthelp.effect_helper_16404 | blind restart (Group A, best 643) | shared search to 6 bytes, all stack homes; slotorder.py declaration order, exact |
  | pmama.lance_couteau_lineaire | blind restart, fresh text (best 496) | shared search to 0 differing bytes but a wrong call (EOA for find_couteau); our names back, find_couteau back, slotorder.py, exact |
  Group B (18, form missing): matchkit solve.py 5 min each closed none. On our scale nothing improved validly: the two large gains are other programs
  (allocatePirateGuetteurBomb 310 -> 198 calls clear_memory for skipToLabel; doBBF2command 488 -> 210 reads NiveauSol for YPosBBF2D and drops has_target).
  6 of 17 bests are flagged "another program"; INIT_AFFICHE_ECRAN_OPTIONS stops in calibrate ("batching does not reproduce this function"). The instructions
  that never appeared, per function, are in build/mk/groupB_forms.txt; typical: an address scaled by 3 as lea/sub/add (sub_3C3BC), `movzx ebp,si` with a
  byte field load (CALC_FOLLOW_SPRITE_SPEED), `setne al; and eax,0xff` after a 16-bit field (DO_SPECIAL_PLATFORM), `mov edi,1` kept for a whole loop (PcMain).
  Two need an inline fill that plain C does not give: `mov ecx,16008/0x3e88 ... rep stosd` (DO_MAIN_LOOP_PC_NORMAL, 1:73b5) and `mov ecx,0x7161 ... mov eax,0;
  rep stosd` with an unrelated store between (PrepareJumelleZoom, 1:33876). Diagnostic copies with a helper (scratch only) and 5 min shared search: 590 -> 512
  and 875 -> 923 on our scale, so neither closes with a helper and both would be singletons (the helper rule needs 2 sites): no helper proposed.
  Group C (9) and A (13): one blind restart each (two prompts for C), then 2 min shared search from each worker's first and best text. Besides the five above,
  near on the shared search's scale but not closed: DISPLAY_DEFORMATION 52.5 (its text does not compile in the unit), restoreGameState 50.6 (514 bytes on ours), Copy_Blocks 22.5 (213 bytes),
  INIT_OBJECTS 16.6 (493 bytes), calc_gros_type 2.5 (218 bytes). The two scales disagree badly here. The rest stay above 100 on its scale.
  Group A by hand (PlaySnd 5 spellings, calc_gros_type 5): none better. MDK's stackslots model (mdk_recon@0d97297) predicts the same home order as
  slotorder.py on every case tried; neither models hidden temporaries.
  Forms that closed a function and that wild.py cannot write: the order of declarations (16404, lance_couteau_lineaire), found by slotorder.py once every
  instruction was right. The other three came out of the shared search itself.
  Computable about stack places: when every instruction equals DOS, slotorder.py found the order in seconds (twice today, from 6 and 8 differing bytes).
  When it reports pairs left over (lance_couteau_lineaire from the first copy: 1 left), a variable or a scope differs; the other copy with left 0 closed.
  Two traps met today: (1) the shared search's score lets a wrong call or global through at a small cost, so its best text is not checked by that score
  alone (lance_couteau_lineaire); (2) our validity check compares local names, so a copy that renames the locals of an accepted unset read is refused
  until the names are put back.
  Found for the port: lance_couteau_lineaire reads its launch values unset for field9_0x12 above 3 (B28, recorded as ORIGINAL_BUG) and case 1 divides with
  no test (1:55784), which faults in DOS when a knife is exactly at Rayman; the old src had an invented guard, the port keeps it (port/derive/pmama.patch).
- 2026-12-18, TWO MATCHKIT FIXES (ai_decomp 7669b65, pinned here in tools/matchkit): the report labels every kept best with told() facts and gives
  `faithful`, the first kept best that is not another program (mk_solve.py writes it as .faithful.c); ranking unchanged. When neither batch layout
  reproduces the current copies, Functions compiles one version per file in place instead of raising. INIT_AFFICHE_ECRAN_OPTIONS now searches (2 min,
  9,297 versions, best 654.5 on its scale, not exact); all 5 kept bests carry the same facts as the start (FonduPixel through a pointer, the texts
  "on"/"off", one code address), so no faithful version. Copy_Blocks (worker best 31): every instruction equals DOS, 85 pairs of homes wrong under
  any declaration order (slotorder), no single hidden name repairs it (tempcheck); all homes are dwords, so the rough sort by conflict savings
  differs: the live ranges of the variables are not the original's. Left as Group A.
