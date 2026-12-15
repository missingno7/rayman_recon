# Rayman and MDK: methods compared (2026-12-15)

MDK (`D:/Prog/mdk_recon`, read-only here) and Rayman use the same compiler family. This page records which methods were
taken over, which were not, and why. MDK state seen: commit 8f7418d, 1,181 functions / 429,925 bytes STRICT.

| Topic | MDK | Rayman before | Rayman now |
|---|---|---|---|
| Source search | batched, 120 copies per compile, ~3,000 variants/s (its D43) | one full-unit compile per variant (permute.py) | batched, own code segment per copy, 150 copies (docs/BSEARCH.md) |
| Fidelity of a batch | copies appended to the unit; hits rebuilt alone | declared impossible (batch_probe) | measured for every function; 188 of 189 NEAR functions agree |
| Selection | total score, random subsets, merges | total score | lexicase over four scores, merges of up to three |
| Publishing a hit | reduced, natural C only, no integer holding a pointer | COMPILER_STEERED accepted | reduce, then look for a natural spelling first; steering remains allowed by the user's policy |
| Inline assembly | six original routines in one hash-pinned header (its D45) | approved helpers in inline_helpers.h | unchanged; no further helper met the evidence rule (build/workers/a1_idiom) |
| Data before a function | typed template objects (its D44, D46) | CONST/_DATA verified by binding | not needed: no open function is blocked by that class |
| Compiler state | WC11 path length pinned (its D42); state does not explain open functions | isolated environment, pinned by hash | unchanged. WC11 findings were not assumed to hold for 10.6 |
| Layout | BSS/alignment rules | jump-table owner/carrier pairs (H12) | `tools/layout_graph.py`, owners drafted first |
| Acceptance | gate rebuilds every accepted peer | verify.py over all units | unchanged |

## What transferred
1. Throughput changes the kind of question that can be asked: coupled edits of two or three statements are found by
   search, not by insight.
2. Reducing a hit and then rewriting it by hand. In both projects the natural form usually exists and teaches the cause.
3. Structure first. Neither search repairs a wrong structure; both projects draft from disassembly and related source.

## What did not transfer
- MDK's number of inline routines. The same census on Rayman found recurring sequences, but plain C or an approved helper
  already generates them, or the sites differ.
- Copies appended at the end of the unit. Watcom merged their return tails here and gave false scores.

## What Rayman adds: candidates for the shared D:/Prog/ai_decomp (proposed, nothing exported)
| Candidate | Here | Project-specific part | Evidence |
|---|---|---|---|
| Batched source search, one code segment per copy at the function's own place | tools/bsearch.py, bsearch_ops.py, bsearch_edits.py, bsearch_min.py | tools/bsearch_rayman.py (approved helpers, types, reference bodies) and the unit/verifier bindings | docs/BSEARCH.md: 11 of 19 solved functions again exact in 4 minutes, permute.py none |
| Scorer self-test: every STRICT function must score 0 in a batch and in place | docs/BSEARCH.md "Fidelity" | none | found two scorer errors the day it was introduced |
| Jump-table owner/carrier graph; adopt both functions together | tools/layout_graph.py | symbol and unit tables | four waiting functions closed with their owner in one lane (r2d); the owner's own score can be worse in the pair |
| Per-function adoption that protects STRICT peers | tools/adopt.py | unit registry | several lanes per unit without undoing each other |
| Behaviour gate for bodies that do not match yet | tools/difftest | memory map, stubs, input domains | a worker's draft scored better after losing a store |
| Pointer-width audit of matching source for a 64-bit port | port/tools/abi_audit.py | reviewed site list | several units hold addresses in 32-bit integers that only the audit reports |

| Reason-then-search loop with one compact packet and a short round report | tools/packet.py, round.py, best_bodies.py | symbol and unit tables | token accounting in docs/BSEARCH.md; taken back from MDK: tools/like.py and members.py |

Rules worth sharing:
- Remove earlier compiler steering before searching (docs/CAUSES.md H15).
- A negative result about infrastructure must state its controls and scope, or it stops work for weeks (batch_probe).
- Compare two search tools with one scorer, and read the exit state before calling a run a result: time limits and refusals
  look like finished runs in a summary table.
- Verified data can be lost while the code score improves; the adoption check has to include jump tables and constants.
- Ask reviewers of old C for an ordinary correctness review in small parts; two long review sessions ended early.

Before a move to ai_decomp: split the generic search from Rayman's profile at the bsearch_rayman.py import, and run the
self-test on a second project (MDK uses Watcom 11, where the segment pragma has to be measured again).
