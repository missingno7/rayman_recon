# Next steps (current priorities; updated 2026-12-15)

Goal: a faithful, source-complete DOS Rayman that the historical toolchain builds, as the base for the native port.
Acceptance (docs/MATCHING.md "Acceptance policy and roadmap"): any valid, semantics-preserving C that the unchanged
verifier reports STRICT; mark compiler-steered or synthetic source with `quality`. Never patch compiled output.

## Method (since 2026-12-15; replaces the permuter waves)
Structure by hand, spelling by search. Yield of the first day: more closures than waves 3-7 together, at 0 losses.
1. Pick a function from `python tools/blockers.py --out DIR` (causes, sizes) and the batched score.
2. Score above ~600: the structure is wrong. Write the body anew in DOS order from `tools/disasm.py`, the PS1/Rayverse body
   and `tools/semir.py`; remove earlier steering first (docs/CAUSES.md H15).
3. Below ~600: `tools/bsearch.py`, then `tools/bsearch_min.py`, then rewrite the hit as ordinary C with `tools/bsearch_try.py`.
4. `tools/adopt.py`, then the gate: verify, semalign + semantics, port derivatives, port ABI audit, port tests, unit tests.

## Priorities
1. **Jump-table owners** whose preceding function only waits for the table (`tools/layout_graph.py`): DO_BBMONT_COMMAND,
   DO_BBMONT2_COMMAND, DO_DARK_PHASE2_COMMAND, RAY_RESPOND_TO_DIR, prepareNewMoskitoAttack, lance_couteau_lineaire and the
   table of effect_helper_34760. The waiting functions have equal code today; each owner closes two.
2. **Functions below ~300.** Their structure is right. Search first, then hand variants of the last differing instructions.
3. **Units with one to three open functions**: each closed unit ends layout drift for its neighbours in the link.
4. **Large functions above ~1,500** (about 60, most of the remaining bytes). One worker per unit, whole function in DOS order.
5. **Ordinary source build.** Keep the natural link and the port green after each wave (docs/LINK.md, port/README.md).

Known ends (do not retry without new evidence): special.oldest_planted (B19), box.CalcTab (B17), MOVE_OBJECT's fist path (B20),
LOAD_CONTINUE_SCREEN (user decision).

## Deliberately postponed (do not start without a concrete reason)
- Byte-identical whole-image work: original linker placement, relocation ordering, packed-EXE identity (PMWLITE /C4
  reproduction is already PROVEN on oracle data). Pursue only where it unblocks reconstruction.
- Matching the HMI SOS vendor source (the original library is pinned and linked).
- Isolated compiler anomalies: box CalcTab's exact double constant (B17), LOAD_CONTINUE_SCREEN's service MOV (user
  decision: stays NEAR).
- New compiler-internals research. The allocator, Score pass, byte rover, compare selection and scheduler are
  recovered (docs/COMPILER.md). Reopen only with a concrete unexplained observation, a falsifiable hypothesis and a
  payoff across several functions.
- Historical identity questions without reconstruction value: language_txt's exact capacity (defined at the proven
  237 entries), central BSS declaration groups, TU boundaries that end exactly on 16 bytes.

## Working loop
`tools/semir.py` / `tools/explain.py` (cause) -> edit a unit copy in build/workers/<you>/ -> `tools/bsearch_try.py` ->
`tools/bsearch.py` -> `tools/adopt.py` -> gate -> record `quality`. tools/permute.py stays for single small residues.
