# Status (2026-12-17)

Live numbers: `python tools/verify.py && python tools/status.py` (config/units.json and the verifier are the record).
Priorities: docs/NEXT_STEPS.md. Blockers: docs/BLOCKERS.md. Causes: docs/CAUSES.md. Compiler facts: docs/COMPILER.md.

## Coverage (kept separate)
| level | state |
|---|---|
| game code 1:00000-1:6fbe6 | **400,381 of ~457,702 bytes STRICT (87.5%)**; every range has a unit |
| remaining game NEAR | 49 functions (the inventory below was taken at 117). Census then: 100 SHAPE (calls, globals, fields and constants equal DOS), 17 with a tagged difference that still needs triage. Inventory with causes: `python tools/blockers.py --out DIR` |
| how far off (bsearch score of the best stored body, 0 = exact) | below 100: 16; 100-299: 12; 300-999: 11; 1,000 and more: 10 (2026-12-17) |
| behaviour of NEAR bodies | every NEAR body adopted since wave 11 is run against DOS (tools/difftest) or, at a harness limit, read; this is test evidence, never a match |
| source quality of STRICT functions | 1,603 natural, 147 COMPILER_STEERED, 15 SYNTHETIC (all 1,765, vendor and assembly included) |
| HMI SOS vendor library | original library pinned and linked; src/hmi is a separate reconstruction (12,737 bytes STRICT, 11 functions NEAR; not counted as game code) |
| Watcom runtime | pinned CLIB3R/MATH3R/MATH387R, linked as-is |
| initialised data / CONST | 194,296 bytes VERIFIED; 98.8% of game `_DATA` mapped by named, sized bindings |
| BSS layout | 151,803 bytes VERIFIED (incl. language_txt at its proven 237-entry minimum) |
| natural link | complete since 2026-10-23: all units + pinned libraries -> WLINK 10.6, no unresolved symbols; not byte-identical (NEAR drift/layout). Not re-run for this page |
| native port | compiles the same source with 25 reviewed derivatives; 23 port tests pass |
| packer | PMWLITE 1.22 /C4 rebuilds the original file from its decoded objects (PROVEN) |

The verifier's total (STRICT code bytes) includes the HMI reconstruction; use `python tools/status.py` for the game share.

Profiles: game C Watcom 10.6 `wcc386 -zq -oaxt -s -5r -fpc`; game asm WASM 10.6. Tests: `python -m unittest discover -s tests`.

## Policy and baseline
Since 2026-10-23 any valid, semantics-preserving C that the unchanged verifier reports STRICT is accepted
(docs/MATCHING.md); per-function `quality` records COMPILER_STEERED or SYNTHETIC source. The readable reconstruction
before that change is tag `semantic-baseline-2026-10-23`.

## Tools in use
explain.py (allocator/Score/rover/home/colour/selection/schedule mechanisms per difference), cgtrace.py, census.py
(SHAPE vs DIFF classification), bsearch.py (batched source search, docs/BSEARCH.md; permute.py is kept for single residues),
layout_graph.py (jump-table owners), blockers.py (inventory), difftest (behaviour against DOS), match.py / verify.py
(strict gate), link.py / manifest.py (natural link), seed.py (new objects from PS1/Rayverse).

## References used
Rayverse and the PS1 decomp (CC0) as semantic and structural sources; Android Rayman Classic symbols for names and
data sizes; v1.12, the v1.12 Preview, FR v1.21 and five demo builds for cross-version evidence (docs/VERSIONS.md).
