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
117 game functions are open (99,374 code bytes; docs/STATUS.md). In this order:
1. **Last mile**: 21 functions below a score of 100. One wrong construct each, and the search has already run on most of them.
   Find the construct from the disassembly and from STRICT peers with the same idiom.
2. **100-999**: 60 functions. Structure is mostly right; correct the first real instruction difference, then search.
3. **1,000 and more**: 36 functions, most of the remaining bytes. Write the body anew in DOS order, one worker per unit.
4. **Jump-table owner still open**: prepareNewMoskitoAttack (setMoskitoAtScrollBorder has equal code and waits for its table).
   Adopt owner and waiting function together; the owner alone can score worse in the version that closes the pair.
5. **Triage** the 17 functions whose census tag is not SHAPE: they may hold a real difference in meaning.
6. **Ordinary source build.** Keep the natural link and the port green after each wave (docs/LINK.md, port/README.md).

Adoption rules learned from the waves: a better score is not proof of meaning, so run tools/difftest on every NEAR body first;
never trade an exact jump table or constant for a better score (INIT_OBJECTS); keep addresses pointer typed.

Known ends (do not retry without new evidence): special.oldest_planted (B19), box.CalcTab (B17), MOVE_OBJECT's fist path (B20), DO_RAYMAN_IN_WLD_MAP's unset speed (B21).

## Deliberately postponed (do not start without a concrete reason)
- Byte-identical whole-image work: original linker placement, relocation ordering, packed-EXE identity (PMWLITE /C4
  reproduction is already PROVEN on oracle data). Pursue only where it unblocks reconstruction.
- Matching the HMI SOS vendor source (the original library is pinned and linked).
- Isolated compiler anomalies: box CalcTab's exact double constant (B17). (LOAD_CONTINUE_SCREEN left this list on 2026-12-16: STRICT with
  its service MOV in plain C, as the user decision requires; the blocker was one register too many in the INT 21h declaration.)
- New compiler-internals research. The allocator, Score pass, byte rover, compare selection and scheduler are
  recovered (docs/COMPILER.md). Reopen only with a concrete unexplained observation, a falsifiable hypothesis and a
  payoff across several functions.
- Historical identity questions without reconstruction value: language_txt's exact capacity (defined at the proven
  237 entries), central BSS declaration groups, TU boundaries that end exactly on 16 bytes.

## Working loop
`tools/semir.py` / `tools/explain.py` (cause) -> edit a unit copy in build/workers/<you>/ -> `tools/bsearch_try.py` ->
`tools/bsearch.py` -> `tools/adopt.py` -> gate -> record `quality`. tools/permute.py stays for single small residues.
