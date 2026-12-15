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

## What Rayman adds (candidates for D:/Prog/ai_decomp, not exported)
- One code segment per copy, at the function's own place.
- Scorer self-test: every STRICT function must score 0 in a batch and in place. It found two scorer errors in one run.
- `semir` (first computational difference) before any search, and `layout_graph` for functions that only wait for another one.
- The port's ABI audit as a review step: source that is exact on DOS can still truncate an address on a 64-bit host. The
  bytes do not change when the address stays a pointer.
- A negative result about infrastructure must state its controls and scope, or it stops work for weeks (batch_probe).
