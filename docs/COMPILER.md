# Compiler and toolchain evidence

Evidence levels: PROVEN (measured, reproducible command), STRONG (several consistent observations),
HYPOTHESIS, OPEN. Probe sources live in `scratch/probe/` (ignored); conclusions here.

## Matching rules (read this first)
Distilled from ~100 worker notes (2026-10-21; counts = distinct units where the fix recurred). `tools/census.py`
prints the rule IDs to try for each NEAR function. One hypothesis at a time; record failures in your NOTES.md.

**Triage order - check the cheap outside causes before touching the body:**
1. **W-LAYOUT** code bytes already equal, only call/jump-table/self references fail (census `REFS_LAYOUT`, or a
   "missing call" whose target is in the same object): the cause is a *neighbour* - an earlier function's size, a
   missing/empty function, a switch table, a shared `ret`. Fix that function; leave this one. (~30 units, 60+
   functions; start_cd_gameover took ~40 variants before the missing empty start_cd_continue was found.)
2. **W-PROTO** caller-side difference (`test al/ax/eax`, extra `movsx/and 0xff`, wrong arg count/registers): fix the
   *callee's prototype in this unit*. Prototypes legitimately differ between original objects (BTYP is `u8` in blocs
   but `s16` in ray; instantSpeed `s16` in basic, `s32` elsewhere - a shared prototype header regressed 3-143 STRICT),
   so copy the declaration from a STRICT unit that calls the same helper the same way (`census --brief` lists them).
   (~20 units; on_block_chdir/test_allowed `s16` was re-derived 8 times.)
3. **W-BIND** a global/field reference differs: check the binding (true start, true type, Rayverse address
   conversion, Android size can be wrong) and the -5 short load (`mov r,[x-2]; sar r,16` = plain `short x`).
   (~15 units of wrong bindings; ~10 where a -2 addend was misread as another global.) The same trick loads a
   promoted *signed byte*: `mov r,[x-3]; sar r,24` reads `(s8)x` (collision1 slope, PROVEN) - a -3 displacement
   is not another field.
4. **W-PORT** size or calls differ substantially: remove Rayverse/PS1 port additions (debug, clamps, `&0x7f`, guards),
   restore DOS-only calls, missing (empty) functions. (~25 units)
Only then shape the body:

| ID | Symptom in the diff | Try | Not when / note |
|---|---|---|---|
| W-RETW | prologue push set differs; `cwde`/`movsx`/`and eax,0ffh` vs `xor ah,ah` | narrower **own return** (s16/u8/u16) | ~25 units (get_proj_x, but*pressed, MURDUR) |
| W-WIDTH | `cmp ax` vs `cmp eax`, movzx vs movsx, frame size | narrower/wider locals, loop index (s16), params, signed vs unsigned | ~25 units |
| W-UNUSED | extra EDX/EBX save, `ret 4` | add/remove an unused formal parameter as the DOS callers pass it | 7 units |
| W-OPORD | load order, `jbe`/`jae` swap, ESI vs EDI | write operands in the binary's load order (`a<b` vs `b>a`, `x+y` vs `y+x`) | ~25 units |
| W-THRESH | `cmp 2/jbe` vs `cmp 3/jb`, `test ax` vs `cmp ax,1` | other spelling of the same bound: `>9`/`>=10`, `>0`/`!=0`/`>=1`, `-x+c`/`c-x`, `/2` vs `>>1`, `~m` vs `0xff-m` | ~11 units |
| W-BRANCH | inverted jcc / swapped blocks | reorder if/else (often "death/zero-HP case first"); independent `if`s vs `else if`; keep DOS guards | ~22 units |
| W-STORE | store/mov scheduling | DOS statement order of field/global stores | ~20 units |
| W-TEMP | saved-register set, extra spill, reloads | usually *remove* a cached local/pointer (re-read `obj->x`, globals); sometimes a block-scoped s16/s32 snapshot. -oa caches and writes back globals itself - never add a manual writeback | ~28 units |
| W-DECL | stack slot / register colouring only | local declaration order or block scope; prefer block scoping - exhaustive permutation sweeps (24-720 orders, ~20 functions) succeeded ~2 times | ~15 units |
| W-BITF | and/shift vs `test byte`, clear/store sequences | bitfield view (union with `raw`) instead of mask arithmetic; `!flip` not `^` | ~13 units; shared views in obj.h/map.h/game.h |
| W-BOOL | `setne`/`and`, byte-register choice | natural boolean forms: `b=1; if(x) b=0;`, `!(a&&b)` vs `!a\|\|!b`, s32 flag local | casts that only force bytes (`?(s16)1:(s16)0`, `(u8)(a!=b)`) are rejected (OPEN) |
| W-LOOP | counter register, saved regs, `__STOSB` call | pointer walk with cached count; `for(;c;)` vs `while(c)` vs do/while; advance at bottom | ~16 units |
| W-SWITCH | extra tables, reloads | grouped labels vs duplicated bodies; remove DOS-absent empty cases (each emits a table entry); `case 0:` vs `case 0: default:`; a one-case switch is not an if | ~16 units |
| W-ABS | `cdq/xor/sub` vs `test/jge/neg` | Abs macro or ternary on a promoted `(s32)` operand; never `<stdlib.h>` abs/labs | ~11 units |
| W-COPY | `rep movsd` forms, `memset_` call | `memcpy` with `<string.h>` (intrinsic, F2 prefix) vs struct assignment per site; memset is a call; C zero loop -> `__STOSB`; `strcpy(x,"")`/`strcmp(x,"")` add CONST slots | F3 STOSD has no known source (OPEN) |
| W-ABI | wrong argument registers, caller saves around asm calls | ABI-only `#pragma aux parm [...] modify exact [...]` (src/include/lowlevel.h; docs/reference/lowlevel_abi.h) | 8 units |
| W-INTR | port/interrupt code as calls | `<i86.h>` `_disable`/`_enable` (adds CLD), `inp`/`outp`, `_dos_getvect`/`_dos_setvect`, `__interrupt __far`; else ORIGINAL_INLINE pragma (AGENTS.md) | 5 units |
| W-CONST | CONST segment mismatch | string literal order = first appearance in source; duplicates merged | input, worldmap |

**Do not try (measured dead ends):**
- Compiler options: `-on/-oi/-ol/-ol+/-om/-or/-oc/-ou` were probed in ~40 units / 100+ functions with **zero STRICT
  gain**; `-oe`/`-oe=N` (~12 units) always inlines and regresses; `-oh/-ok/-oi+` are rejected. Releases 10.0/10.5:
  identical to 10.6; 10.0a worse (~15 units). Measured over all 121 units / 1,497 functions (ai_decomp review
  2026-10-21): `-d1` no change; `-d2` changes every function, 0 gains; `-j` 1 loss (load GetStringTxt), 0 gains;
  `-ei` no change. The profile is settled: `-zq -oaxt -s -5r -fpc`.
- `inline`/`__inline`/`static __inline` (E1022) and C99 declarations: rejected by Watcom 10.6 (~11 units retried).
- `register` keyword: no effect in most of ~8 units.
- Exhaustive declaration-order or width grids on a function whose residue is a helper idiom (ashr16 toward zero,
  sgn, CL-count shifts, inclusive-range booleans, fill/copy): plain C never produces these; they are original
  inline helpers - use src/include/inline_helpers.h (AGENTS.md exception, section "Original inline helpers").
- Byte-forcing constructs (dead redundant init, empty cases, scratch clobbers, type-forcing block-scope externs)
  make bytes match but are rejected.

## Original inline helpers (ORIGINAL_INLINE, user decision 2026-10-21)
Five fixed-register byte sequences recur across the game and never occur in a STRICT function (counts against the
oracle, `python scratch/helpers_sites.py -v`): plain C never produces them (constant shifts through CL, constant bounds
loaded into registers, identical registers and jump distances at every site, materialised 0/1 results). They are
original inline helpers, declared once in src/include/inline_helpers.h (contracts and proofs:
build/workers/w6_helpers/REPORT.md; source of the finding: the ai_decomp review handoff, section 1).
| helper | DOS bytes (core) | sites / functions | contract | proof |
|---|---|---|---|---|
| ashr16 (shift toward zero) | `66 85 c0 78 05 66 d3 f8 eb 09 66 f7 d8 66 d3 f8 66 f7 d8` | 58 / 29 | AX value, CL count -> AX; `modify exact [ax cx]` (`[ax cl]` fails: frame) | DO_BAT_FLASH, frapsol STRICT |
| inrange (signed inclusive) | `39 d8 7c 0b 39 c8 7f 07 b8 01 00 00 00 eb 02 31 c0` | 44 / 26 | EAX in [EBX, ECX] -> EAX 0/1; `modify exact [eax ebx ecx]` | fades, mereDenisCanAttak STRICT |
| sgn | `83 f8 00 74 09 b8 01 00 00 00 7f 02 f7 d8` | 46 / 22 | EAX -> -1/0/1; `modify exact [eax]` | DoPoissonBleuRaymanZDD, DO_SURF_CHANGE_HAIRS STRICT |
| fill (64000-byte zero, no CLD) | `b8 00 00 00 00 b9 80 3e 00 00 f3 ab` | 11 / 9 | EDI; `modify exact [eax ecx edi]` | 4 effect1 functions, DEPART_LEVEL, confirmation_msg STRICT |
| copy (CLD; bytes then dwords) | `fc 89 c8 83 e1 03 74 02 f3 a4 89 c1 c1 e9 02 f3 a5` | 15 / 10 | EDI, ESI, ECX; advertised clobbers OPEN | bytes reproduce; full functions still NEAR |
Rules: use the header as declared (no per-unit redefinitions, no new helper pragmas); the CL/bounds setup is caller
code. UPDATE 2026-10-22 (build/workers/w10_proofs): the bare `shl eax,cl` form is now the accepted helper **ashl32** (proofs
set_ball_pos/breakout, RAY_GOING_BALANCE/ray); the sar32 JE-form and copy_guarded still have one proof each (OPEN).
Earlier status - OPEN candidates (one STRICT proof each, both in breakout; build/workers/w7_shift32/REPORT.md):
bare `shl eax,cl` after `mov cl,N` (4 sites / 2 functions; set_ball_pos STRICT in scratch) and a 32-bit
`sar r32,cl` JE-form body (9 bodies / 4 functions; move_ball STRICT in scratch), both EAX,CL -> EAX. They block
moteur instantSpeed and breakout set_ball_pos; accept only with a second-unit proof. Added 2026-10-21 (w8_mine, user approval): **palette_output** (`29 c1 41 6b c9 03 66 ba c8 03 ee 6b c0 03 ...` - OUT,
CLI, REP OUTSB, STI with the count arithmetic through fixed registers; EAX first, ECX inclusive last, ESI palette;
`modify exact [eax ecx edx esi]`; STRICT proofs InitPlasma, SYNCHRO_LOOP_PALETTE, actualize_palette) and
**min32/max32** (`39 d8 7e/7d 02 89 d8`, EAX/EBX, constant kept in a register by the caller; STRICT proofs
ChangeDeltaSizeJumelle, ChangeDeltaPosX/YJumelleWithoutLimit, effect_prepare_rows; advertised EBX clobber OPEN).
CORRECTION: the earlier note "clamp family is ordinary C" was wrong - its two STRICT counterexamples were a 16-bit
`66 39 d8` hit and a hit outside the function's true extent; plain C min/max ternaries fold the constant into the
compare instead. Families shown to be ordinary C (no helper): flag bitfield extraction `c0 e0 04 ... c0 e8 07`
(W-BITF), animation index arithmetic `8d 04 95 .. 29 d0` (struct indexing), menu screen call setup.
First integration (2026-10-21): +13 STRICT in bat, moteur, meredenis, poisson, ray, effect1, menu, cheat, 0 losses.

- **abs32_inline / ashr32_inline** (accepted 2026-10-23, co_ray; supersedes the 2026-10-22 abs-helper rejection):
  all 190 branching absolute sequences (TEST EAX,EAX / JGE / NEG EAX) in DOS game code use EAX - a C macro would let
  the allocator pick other registers at some of 190 sites; the zero-tested shift (TEST/JZ/SAR/JMP/NEG/SAR/NEG) occurs 4
  times, always EAX/CL. Two-site gates and contracts in inline_helpers.h. First use closed 6 functions (+2,740 bytes;
  poing 11/11). The C ternary reproduces the instructions but not the fixed register (CAUSES H11 abs experiment).
- **add_row320** (accepted 2026-11-14, wave 7 w7_render): `shl ebx,6; add eax,ebx; shl ebx,2; add eax,ebx`
  (`c1 e3 06 01 d8 c1 e3 02 01 d8`) = x + y*320, 8 sites in 4 functions (movie sub_3A2D8/sub_3A30C/sub_3A34C/sub_3AFB4,
  effect_helper_34760, effect_helper_6c9bc), always EAX/EBX, no other register variant in game code. Watcom 10.6 C
  compiles y*320 as `lea [y*4]; add; shl 6` (also present in DOS, 1:1637e); ~25 spellings never gave the helper form.
  First use: sub_3A2D8 and sub_3AFB4 STRICT (movie 36 -> 38/45), effect_helper_34760 0 code-byte differences (still
  NEAR: it carries effect_helper_348a4's jump table), effect_helper_6c9bc 89 -> 57. Sites and contract in inline_helpers.h.
- **select_read_plane / select_write_planes** (accepted 2026-12-16): `mov edx,3ceh; mov al,4; out dx,ax` with the plane in AH
  (SaveScreen 1:282d4, CaptureVideo 1:1498c) and `mov edx,3c4h; mov al,2; out dx,ax` with the mask in AH (RestoreScreen
  1:2834e, the only C site; same bytes in four original DrawSprite*X assembly routines, so STRONG, not PROVEN). Made
  SaveScreen and RestoreScreen STRICT.
- **fill_bytes, fill_words, fill_zero, copy_rect, copy_rect320, fill_cld_count, copy_cld_count, clear_planes, mask_keyboard_irq**
  (user decision 2026-12-16). Scan of the whole code object: fill_zero has 4 sites, all in plot2line; the copy_rect prologue 2 sites
  (sub_3AA08, sub_3ABE4, one form each); every other helper exactly one site (sub_3A30C, sub_3A34C, effect_helper_63838 twice,
  DO_MAIN_LOOP_PC_X, PC_keyboard_interrupt_handler). They do not meet the two-function rule; the user accepted them because the
  sequences contain instructions the compiler never selects (CLD, PUSHAD/POPAD, REP STOSB plus REP STOSD, `mov eax,0`) and because
  all eight functions became STRICT, with natural bodies around them. Sites and contracts in inline_helpers.h.
- **fill_cld** (2026-10-23, idiom census): `CLD; XOR EAX,EAX; MOV ECX,16000; REP STOSD` is the complete body at
  sub_3A1C0 1:2a1ce, sub_3A238 1:2a291 and sub_3A9F4 1:2a9f8 (movie), distinct from `fill` (MOV EAX,0, no CLD).
  Ten plain-C spellings (memset decimal/hex, byte and dword for/while/do loops, `#pragma intrinsic(memset)`,
  `_fmemset`) reproduced 0/3 bodies; the helper closes all three (+168 bytes), 0 losses in the 54 TUs that include
  the header. The 320-dword variant at 1:045d8 is original assembly, not a helper site.
- **Idiom census, negatives** (build/workers/idiom_mine, 1,739 recurring fixed-encoding windows over 1,650 extents):
  string/memcpy intrinsics, signed division by 2^k (`SAR/SHL/SBB/SAR`, ordinary `x / (1<<k)`), IDIV cores, compound
  global predicates, constant-return branches and switch lowering are ordinary C (already exact at most sites; the
  residues are layout/lowering, OPEN, no helper). Guarded memset prefix (sub_3A30C, plot2line) ends with live flags
  and has no second identical complete body: OPEN, no helper. VGA `MOV EDX,3C4h; MOV AL,n; OUT DX,AX` is produced by
  a 32-bit union plus outpw in calibration, full sites OPEN. **BIOS tick wait** (`STI; MOV ESI,46Ch; MOV AH,[ESI];
  loop MOV AL,[ESI]; CMP AH,AL; JE loop`, PcMain 1:08455/08463, load_world 1:34e1e/34e2c) passes the STI gate and
  a helper reproduces 4/4 bodies, but both callers stay NEAR (load_world 945 -> 1450 diffs): not integrated; the
  advertised AX/EAX width is OPEN.

## Evidence log (established facts, with their proofs)
- **Watcom C, 32-bit flat, register calling convention** [PROVEN]: args in EAX, EDX, EBX, ECX; callee saves used
  registers (`push ebx/ecx/edx`); symbols `name_` for functions, `_name` for data (OMF from wcc386 matches).
- **Runtime = Watcom CLIB3R + MATH387R** (register-convention libs) [PROVEN, tools/libscan.py]:
  v1.21 links **10.6** libraries (116 CLIB3R + 1 MATH387R members exact incl. fixup sites; 11 members exact only
  with 10.6, 0 only with 10.5); v1.12 links **10.5** libraries (112 exact; 10 only with 10.5, 0 only with 10.6).
  10.0/10.0a: 41-44 members only. Copyright string "1988-1995" fits 10.5 and 10.6.
- **Game profile `-oaxt -s -5r` with wcc386 10.6 reproduces the rand object exactly** [PROVEN]:
  `python tools/verify.py` -> myRand, MakeMyRand STRICT (111 bytes, whole object `_TEXT`). Discriminators:
  - `-5` (Pentium scheduling): short array element load as `mov edx,[i*2+arr-2]; sar edx,16` (`-4r` gives `movsx`).
  - `-oa` (relaxed aliasing): the global `RandomIndex` is kept in EBX and written back at exit *after* the return
    value is in EAX; without `-oa` every access goes to memory (41 byte diffs).
  - `-ot` required together with `-oa` (`-oxa` does not reproduce it, `-oaxt` does).
  - `-s` (no stack checks): no `__CHK` calls anywhere in game code.
- **Object layout** [PROVEN on rand and mathutil (whole objects contiguous); 83 decode-validated boundaries]: `_TEXT` paragraph aligned (OMF align 3);
  functions inside 4-aligned with nop padding (90, 8bc0, 8d4000); WLINK pads between objects with 00.
- **Structure packing 1 by default** [PROVEN, wcc386 10.6 probe]: `struct {char a; int b;}` -> b at +1, size 5;
  no `-zp` flag or pragma is needed for the packed game structures (src/include/obj.h).
- **`_DATA` items are naturally aligned** [PROVEN probe + oracle]: `-zp1` packs struct members only; file-scope
  initialised objects are aligned to their type (short 2, int 4, double 8). Oracle: `u8 joy_done` at 2:02994 is
  followed by one pad byte before `s16 zonediffx[]` at 2:02996 (src/data_coll.c VERIFIED).
- **Bitfields allocate LSB-first in `unsigned char` units** [PROVEN]: BAT_ray_in_zone (STRICT) clears `flip_x`
  (4th field) with `and byte ptr [obj+0x81],0xf7`.
- **Data reference encoding**: wcc386 keeps the addend in the fixup field (`RandArray-2` -> field -2); PMW1 stores
  absolute object offsets, so `match.py` checks bound address + field.

- **`_BSS` order rule = kegg_recon's Watcom 10.0 rule** [PROVEN for 10.6 and 10.5]: 30 random TUs (2,457
  uninitialised globals, mixed sizes/arrays/names) laid out exactly as predicted (size rank, declaration-index group
  of 25, hashpjw(name) % 241, later declaration first). Probe: `tools/probes/bss_rule.py` (uses kegg's bssorder.py).
- **Intrinsics are on (part of `-ox`/`-oaxt`)** [PROVEN]: with `#include <string.h>`, `memcpy(dst, src, 3)` compiles
  to Watcom's inline copy `push edi; mov eax,ecx; shr ecx,2; repne movsd; mov cl,al; and cl,3; repne movsb; pop edi`
  (note the `f2` prefix), exactly as in the original deter_num_let (1:0efb4). Adding `-oi` changes nothing.
  The runtime has no memcpy_/strlen_/strncpy_ members: such calls in Rayverse/PS1 bodies must become the intrinsic
  form (include the Watcom headers; do not hand-declare memcpy/strlen, which disables the intrinsic).
- **Local aggregate initialisers live in `_TEXT` at the start of the object** [PROVEN]: `char t[4] = {0};` puts a
  4-byte constant at `_TEXT` offset 0 (loaded `mov eax,[const]; mov [esp],eax`). The basic.c object therefore starts
  at 1:0d070 with that constant, and EOA is at 1:0d074 (probe scratch/oi/p.c reproduces the prologue and copy).
- **No `-oe`** [STRONG]: with `-oe` (alone or inside `-oneatx`/`-otexan`) `DoCdRap` inlines `cd_playing` from the
  same object, while the original calls it; audiocd drops from 8 to 7 STRICT. rand and mathutil are unaffected.
- **Watcom 10.5 and 10.6 compilers give identical code** on all accepted units (rand 2/2, audiocd 8/11,
  mathutil 12/12 with both) [non-discriminating so far].

- **Floating point is software (`-fpc`)** [PROVEN, jumelle InitMatriceJumelle 372 bytes STRICT]: the original calls
  the CLIB3R helpers `__I4FD`, `__FDN`, `__FDM`, `__FDI4` and MATH3R `exp` (IF@DEXP, not MATH387R) in double
  precision: `ExpPoint[i] = (s32)(exp(-(double)i / 1024.0) * 65536.0)`. `-fpi` (default) / `-fpi87` emit x87 code
  plus a `__CHP` call (absent from the image). With `-fpc`, `-fp3`/`-fp5` and `-on` are non-discriminating.
  `-fpc` is now part of the game profile; all previously accepted units are unchanged by it (verify: 0 regressions).
- **Adjacent-function fallthrough** [PROVEN, jumelle]: ChangeRealPosJumelle compiles to a 28-byte prefix that falls
  through into ChangeJumelleVariable (1:33670), without `-oe`.
- **Empty same-TU callees vanish from callers** [PROVEN, jumelle]: an empty PrepareJumelleZoom body removes its call
  from DefaultJumelleVariable (which then regresses) - reconstruct non-empty callees before judging callers.
- **Hand-written drawing ABI** [PROVEN, jumelle DisplayJumellesFondNormal]: DisplayAnyPictureNormal takes ESI src,
  EDI dst, EAX/EBX src x/y, ECX/EDX dst x/y plus three callee-popped stack args; declared with an ABI-only
  `#pragma aux ... parm [esi] [edi] [eax] [ebx] [ecx] [edx]`.
- Release check on jumelle: 10.0, 10.5, 10.6 identical; **10.0a differs** in four bodies (none of them STRICT-relevant).

- **Grouped case labels vs duplicated case bodies** [PROVEN, objupdate2 DoPoingPowerupRaymanCollision]: identical
  C semantics, different Watcom code (grouped labels reload pointers and share stores across switches).
- OPEN, not accepted: objupdate2 TEST_SIGNPOST is reproduced only by a materialised boolean inside `&&`
  (`ray.main_etat == 2 && (ray.sub_etat != 8 ? 1 : 0)` or `(u8)(ray.sub_etat != 8)`); the plain form (as in the PS1
  matching source) and a local flag do not. No source evidence for that form (a macro/helper is possible) -> kept
  NEAR rather than forcing bytes. Same class (input, 2026-10-20): one joystick-recording function matches only
  with operand-typed ternaries `(buttons & 0x10) ? (s16)1 : (s16)0`; `? 1 : 0`, `!= 0`, TRUE/FALSE macros and an
  outer cast do not -> kept NEAR. Materialised-boolean shapes recur; an original typed-constant macro is a
  hypothesis to test when more cases accumulate.

- **Bitfield views of packed bytes** [PROVEN, basic]: `sprite_t.sprite_pos` low/high nibbles (calc_let_Width2) and
  `flags[type]` byte-1 bits 4/5 move_x/move_y (makeUturn, 1324 bytes) only match as bitfield reads - mask arithmetic
  on the raw byte compiles differently (same lesson as block_flags). Shared as unions with a `raw` view.

- **Callee body moved beside a later caller, cold epilogue left behind** [PROVEN, cdaudio 2026-10-21]: with the game
  profile, a non-adjacent earlier-defined callee can have its entry/fall-through body emitted next to a later wrapper,
  leaving only a cold common epilogue at its own definition position; branch nesting decides which body moves. DOS:
  cold code 1:1a493..1a49c, late entry 1:1a734 (same in v1.12 at 1:1a2e8/1:1a048, so not a GOG patch). Consequence for
  W-LAYOUT: a function's DOS extent may include another function's cold return - measure extents from the disassembly,
  not from symbol spacing. Probes: build/workers/w4_cdaudio (before_pool_probe.c, pool_location_probe, pool_nested).

- **Unused prefix vs postfix decrement of a short differ** [PROVEN, ray_pc 2026-10-21]: a statement `--x;` and `x--;`
  on an s16 whose value is unused compile to different code under the game profile; DOS updateLogo (1:61940) needs the
  postfix form (312 -> 304 bytes, STRICT). Treat `++x/x++` spelling as a shape choice to read off the DOS bytes (W-TEMP).

- **TEST register after a copy** [OPEN, r_testreg 2026-10-21]: DOS tests EAX where candidates test EDX/ECX in
  DO_STONEWOMAN_COMMAND, IS_MIT_PAF, Display_and_free_luciole, RAY_BALANCE_ANIM (1-2 bytes from STRICT). Observed rule:
  Watcom may test the SOURCE register of a preceding copy even when the condition names the destination variable.
  Negatives (no fix): assignment-in-condition, value widths, liveness after the test, compound updates. Evidence:
  build/workers/r_testreg/REPORT.md. Do not re-probe these spellings.

- **Register/stack-slot allocation residue** [OPEN, r_regalloc 2026-10-21]: 46 probes over 15 residues in 8 units found
  no rule with two cross-unit STRICT proofs: no universal EBX/ESI/EDI/ECX order, no source-level slot formula. The
  later Open Watcom allocator ranks conflicts by estimated savings (bld/cg/c/regalloc.c) - consistent with the
  observations, not proof of 10.6's costs. Further declaration permutations repeat the documented dead end; a new
  discriminator needs the 10.6 allocator's cost/tie behaviour. Evidence: build/workers/r_regalloc/REPORT.md.

- **Stack homes: ascending raw size, rounded to 4** [PROVEN, r_owcg 2026-10-22]: Watcom 10.6 assigns stack homes to
  locals sorted by ascending raw size (allocations rounded to 4 bytes), not by first use; declaration order only breaks
  ties among equal sizes (probe p_size: char[3], short[3], int[3] -> homes 20, 12, 0, frame 24, all exact). Use it to
  read a DOS frame: the slot order tells the size ranks of the locals (W-DECL/W-WIDTH). Also PROVEN: register choice
  is use/savings-sensitive (a value with more post-call uses avoids spilling; reversing a consuming expression swaps
  EDI/EBP), byte-typed values can recolor earlier inputs, stack reuse needs non-address-taken temps (lexical braces
  alone do not reuse). OW2's general register order list is REFUTED for 10.6. Evidence: build/workers/r_owcg/REPORT.md.
  Applied to 9 units (r_slots): 0 new STRICT - DOS dword accesses do not prove a wider declaration, and parameter
  homes / split aliases block simple rank inversion; useful to read frames, not a fix by itself.

## Undetermined / next discriminators
- `-oi`, `-ol`/`-ol+`, `-om`, `-on`: non-discriminating on ~40 units (see "Do not try"); only revisit with concrete new
  evidence (e.g. an FP function whose residue changes under `-on`: box CalcTab 71 -> 64 diffs, still NEAR).
- OPEN: the DOS `CLD; REP MOVSB` + dword copy sequence in jumelle is not produced by Watcom 10.6 inline memcpy (F2
  strings) - a different helper or source idiom.
- Compiler release for v1.21 game code: 10.0, 10.0a, 10.5 and 10.6 give identical code on everything tested
  (only the 10.6 libraries match the v1.21 runtime). The 10.5 compiler was recovered from the CD's packed
  `DISKIMGS` set (`C:\tools\watcom-10.5-pck`, docs/TOOLCHAIN.md).
- `-ei` enums, `-j` char signedness: settled - `-ei` no change, `-j` 1 loss / 0 gains over all units (see "Do not
  try").
- Toolchain pitfall: WCC386 10.6 (BINNT) crashes with a register dump when source/working paths are ~150
  characters long (fine at ~50). Keep worker scratch paths short (build/workers/<short>/, build/tmp).
- Linker: WLINK version/options, object order, `_DATA`/`_BSS` order not studied yet.
- v1.12 rand variant is STRICT with the 10.6 compiler against v1.12 (scratch), although its runtime is 10.5.

- **Prototype return width shapes the caller** [PROVEN, bonus do_perfect_bonus]: declaring `but0pressed()..but3pressed()`
  as returning `short` instead of `int` changes the caller's test sequence (4 bytes) and is required for STRICT.
- **Return width is visible in the callee's own prologue** [PROVEN, basic get_proj_x]: `s16 get_proj_x(s16, s16)` is
  STRICT; Rayverse's `s32` return (also in the PS1 headers and the Android x86 build) is not - the narrower return
  changes the saved-register set and turns `movsx ecx,ax; ...; add ecx,0x100` into `cwde; lea ecx,[eax+0x100]`.
  Rayverse/PS1/Android widen return types; only the DOS code decides. When a function's first difference is in the
  register-save prologue or a sign extension, test narrower return/parameter types first.
- **Bitfield reads are distinguishable from mask arithmetic** [PROVEN, basic on_block_chdir]: only a bitfield read of
  bit 5 of `block_flags[]` is STRICT; `(x & 0x20) != 0`, `x & 0x20`, `(x & 0x20) >> 5` all differ. Hence block_flags is
  declared as a union with a bitfield view (src/include/map.h); flags[] stays u32 (shift/mask reads match there).
- **Declaration order, predicate grouping and switch-case order affect code** [basic_sol: EOA, GET_BB1_ZDCs, switchOff].
- **Comparison operands are evaluated in source order** [PROVEN, basic obj_hurt]: the original loads
  `target->hit_points` first, i.e. `if (target->hit_points < poing.damage)`; Rayverse's equivalent
  `poing.damage > target->hit_points` swaps the loads and the branch (`jbe` vs `jae`). Read the operand order and the
  branch condition off the binary.
- **Index operand order affects register allocation** [PROVEN, bonus calc_left_time]: `index = level_index +
  world_index` vs the reverse selects ESI vs EDI at entry.

- **Empty functions share the preceding function's aligned return** [PROVEN, audiocd]: start_cd_gameover's
  "extra `mov eax,eax`" was the alignment no-op before the `ret` of a missing empty function, start_cd_continue
  (1:0d024; DOS caller MAIN_CONTINUE_PRG 1:5a7ea; name from Android + PS1). Watcom falls through to the shared `ret`.
  Lesson: an unexplained no-op before `ret` can mean a missing (empty) function, not a codegen quirk.
- **String literals go to CONST in order of first appearance; duplicates are merged** [PROVEN, input load_record]:
  the oracle order FILE NOT FOUND / "DANY" / greeting / prompt / ".REC" is reproduced only when "DANY" appears
  before the greeting in the source (`char *default_name = "DANY";` at the top of load_record); the CONST segment
  (113 bytes) then VERIFIES. The literal order is evidence for the statement order.
- **Identical adjacent function bodies are merged** [PROVEN, objupdate1]: `u8 readNoArg(obj_t*){return 0;}` followed
  by an identical `skipNoArg` compile to one `xor al,al; ret` at 1:50afc; wcc386 emits readNoArg as a size-0 public at
  the same offset. Two C functions, one address - the binding is a compiler alias, not a duplicate symbol.

## Negative results (keep)
- Before start_cd_continue was found, ~40 variants of start_cd_gameover itself failed (return types, conventions,
  -d/-o flags, four compiler releases) - correctly: the cause was outside the function.
- `-ox`, `-oxa`, `-os`, `-ot`, `-oil`, `-or`, `-otr`, `-olr`, `-omr`, `-oir`, `-oxe`, `-oxn`, `-oxl+`, `-ox -oe=100`:
  myRand not STRICT. `-ob*` is not a 10.6 option.
- `myRand` with a local index (Rayverse shape) is never STRICT: 3-10 byte diffs (store/return order).
- `extern` vs defining the globals in the TU: no effect on these functions.

- NEGATIVE / not accepted (user decision 2026-10-22): absolute value `85 c0 7d 02 f7 d8` (test eax,eax; jge; neg eax)
  occurs at 200 sites, 34 of them in 26 STRICT functions generated by plain C. Plain-C forms tested at the three blocked
  sites (dark DARK_phase1 +0x15, DO_DARK_SORT_COMMAND +0x11, hybrid doMOSAMScommand +0x10c): stdlib abs/labs with and
  without intrinsic, `#pragma function`, ternary forms, s16/s32 operands - none close them. An EAX-only helper would, but
  is rejected as allocation steering (build/workers/r_abs). The blocker there is context (allocation), not the idiom.

## Cross-unit register/stack allocation investigation (2026-10-22; build/workers/ra_tax, ra_probe, ra_pairs)
- Taxonomy (ra_tax, PROVEN mechanical classification of all 301 NEAR): register renaming only 0; stack displacement
  only 3; instruction order only 7; extra/missing instructions only 2; reference/layout only (bytes equal) 17; mixed
  272. There is no pure register-permutation class: register choice is entangled with instruction selection and
  frame layout, so no single colouring rule can close a group of functions.
- TEST/CMP after a register copy (ra_probe, STRONG scoped predictor, 44/44 sites in 33 STRICT functions / 23 units):
  for `mov dst,src` immediately followed in the same machine basic block by `test r,r`/`cmp r,imm`, the comparison
  uses the SOURCE register's part at the comparison width; at a join (branch target) it uses the destination; if the
  source is EBP and the comparison is word-sized, the destination (BP is not a selectable word register: 5,938 word
  operands in 71 units, zero BP). It predicts from emitted MOVs, not the MOV's allocation from C, and does NOT explain
  the five OPEN residues (DO_STONEWOMAN_COMMAND, IS_MIT_PAF, Display_and_free_luciole x2, RAY_BALANCE_ANIM).
- Spill cost (PROVEN probes, STRONG interpretation): uses inside one more loop level weigh about 20x (crossover at
  20/21 uses at depth 0 vs 1 and again at 1 vs 2). Not a validated source-rewrite rule.
- Stack homes: ascending raw size (rounded to 4) stays PROVEN, but equal-size ties are NOT a declaration-order rule -
  removing an unrelated array or changing the width of a register-resident local flips tie order (hidden backend
  records participate). Incoming stack parameters keep 4-byte ABI slots (22/22 accesses, 33/33 callee pops).
- NEGATIVE (ra_pairs, 12 NEAR in 12 units, 72 trials with STRICT controls): staging temporaries broke 10/12 controls,
  operand reordering 6/12, predicate extraction 12/12; 0 functions closed. NEGATIVE (ra_probe): moving branch results
  before a join (RAY_BALANCE_ANIM) and naming the scanner lookahead pointer (deter_num_let) - no gain.
- Reference/layout-only NEAR (ra_eclass, PROVEN for all 17): 13 functions in 11 units carry a FOLLOWING function's
  switch jump table inside their extent; the table entries fail because that later function's internal blocks
  differ, even when object base and the table owner's bytes agree - they close only when the later body is fixed
  (W-LAYOUT refinement, not a binding fix). The other 4 (basic deter_num_let, cheat LOAD_CREDITS_VIGNET, menu
  AFFICHE_BUTTON_JOYSTICK, AFFICHE_VIDEOMODE_SCREEN) reference automatic-aggregate initialisers at the object's _TEXT
  prefix, which are correct; earlier size drift moves the implied base. Class b (3 displacement-only functions, 26
  differences mapped): no source fix validated.
- Switch layout (sw_layout, PROVEN on 13 blocked owners / 17 tables / 202 entries and 85 tables in 68 STRICT functions):
  our case-entry order, grouping (shared targets incl. repeated defaults), table placement and RET counts already equal
  DOS for all 13 table owners of reference-only NEAR functions; their wrong table destinations come from local
  instruction-LENGTH changes inside the bodies: byte-register choice changes encodings (accumulator AL/AX absolute
  loads/stores and AL immediate compares are 1 byte shorter: 8 of 13 owners), [esp] vs [esp+4] homes, scaled
  addressing vs LEA/SHL, CSE snapshots, predicate lowering. So B1 reduces to allocation/lowering (no case-order fix).
  W-SWITCH limits: case bodies are not sorted by value (moskito tellNextMoskitoAction 2,3,5,12,default); grouped and
  duplicated bodies may be indistinguishable after optimisation (blocs init_calcbloc_func); no 4-byte case alignment
  (573 entries unaligned); a case block may lie OUTSIDE its public extent via tail sharing/fallthrough into the next
  function (neige DoNeigeRaymanCollision: case 31/default -> previous RET 1:4c3ab, case 30 -> after set_SNSEQ_list).
- Special instructions in C code (h_int, PROVEN): 209 sites / 54 functions / 19 units scanned; 194 already reproduced
  (all IN/OUT, REP OUTSB, CLI/STI, debug registers, INT3, PUSHFD/POPFD, IRETD). Watcom 10.6 intrinsics: inp/outp inline
  through DX (even for immediate ports), _disable = CLI, _enable = STI;CLD, int386 = marshalling call. Six real INT
  sites; only LOAD_CONTINUE_SCREEN 1:2662a/2663f missing (DRM disk check, AX/BX results: every tested C carrier spills -
  OPEN, kept out of src). 13 CLD sites (movieprefix x7, luciole plot2line x4, effect633e0 x2) are missing in our builds:
  a CLD-only pragma reproduces them but gains no function (the surrounding clear/copy bodies differ) - NEGATIVE.
  outpw for effect1 SaveScreen/RestoreScreen: NEGATIVE (adds promotion, 10->84 diffs).
- REP string instructions (h_fill, PROVEN inventory: 287 sites / 99 functions / 26 units; 156 in 56 STRICT functions):
  plain-C origins in STRICT code are the `<string.h>` memcpy intrinsic (`57 89 c8 c1 e9 02 f2 a5 8a c8 80 e1 03 f2 a4
  5f`, 94 sites), str* intrinsics (F2 SCASB, 32), and aggregate assignment / automatic aggregate initialisation
  (F3 MOVSD, 14 sites in 8 functions / 4 units - this answers the earlier OPEN "F3 rep movs" question: F3 MOVSD comes
  from struct/array aggregate copies, not memcpy). Watcom's 386 string.h does NOT make memset intrinsic; explicit
  `#pragma intrinsic(memset)` emits F2 word/byte stores. The remaining NEAR fill/copy variants (PC main-loop clears 16008
  and 4000 dwords, movieprefix CLD/XOR/STOSD x3 in one unit, luciole zero-tail x4 in one function, colour fills,
  rectangle PUSHAD copies, guarded copy) are singletons or single-unit: no helper meets the gate; seven bounded plain-C
  trials (zero aggregates, colour fills, guarded copies, zero-tail fills) gained nothing - NEGATIVE, source OPEN.
- Byte-register choice (ra_byte, corpus 5,910 byte instructions in 729 STRICT functions): PROVEN probe facts - a
  direct memory predicate/increment (`if (a==2||a==3)`, `++a`) uses AH where the same code through an explicit `u8 x = a`
  snapshot uses AL; independent byte values share one dword's lanes (AL/AH, DL/DH, CL/CH - 70 witnesses in 61 STRICT
  functions); a byte surviving an opaque call goes to DL, then BL, then CL, then a stack home as more byte arguments
  occupy registers. High-byte registers are first-class allocation results (AH does not imply a packed word). NEGATIVE:
  "reserve AL, take the next free byte register" predicts 220/834 (26%); no general predictor. Applying snapshot
  removal reproduced DOS's DH (collision1 1:1e0e2) and AX (meredenis) locally but neither owner closed (0/8 switch owners).
- Cross-version NEAR check (v112_near, all 301 NEAR mapped to DOS v1.12): 0 functions STRICT on v1.12 but NEAR on v1.21;
  275 have identical DOS bytes in both versions (our mismatch is ours, no version information); 26 differ between the
  versions only by already-reproduced edits (glyph ABI, protection, archive banks, palette state). NEGATIVE as a lever.
- Assemblers (asm_id, t_tasm): HMI's two assembly modules differ from WASM only in 73 reg-reg ModRM directions
  (DOS `8b ec`, WASM `89 e5`); MASM 5.10/5.10A/6.x and TASM 1.0-2.01 all emit DOS's direction; TASM 2.0 /ml /op reproduces
  both complete contributions (TASM 2.01 differs in an operand-size prefix) and emits Phar Lap-style LOC=5 32-bit fixups
  (tools/omf.py reads them only for proven TASM 2.0 /op modules). The game's low-level block matches WASM 10.6 (identity
  still OPEN).
- HMI assembler identity (2026-10-22): the vendor library sosdw1cr.lib names **Turbo Assembler 3.1** in the asm modules'
  translator records (not available locally). Reproducers tested (asm_id2): TASM 4.0/4.1 emit standard LOC=9 OFF32
  fixups that link correctly but differ in 15 prefixes (timer 8/10, DPMI 36/40); MASM 6.0b/6.11 give timer 10/10 and
  DPMI 39/40 (F2 vs F3 MOVSB); MASM 6.14 untested (its OS/2 patcher fails under MS-DOS Player). TASM 2.0 /op stays the
  byte reproducer for src/hmi (50/50); the natural link uses the original library instead.
- String-literal pooling (idx_credits, PROVEN): Watcom 10.6 merges identical string literals of <= 28 content bytes
  within a TU, but a repeated literal of 29..32 bytes is emitted as separate CONST copies (and takes two frontend index
  entries per occurrence). Relevant for CONST-run layouts with repeated long literals (docs/DATA.md).

## Order of equal stack homes (PROVEN 2026-12-16: the whole chain replays exactly on every sort of the traced functions)

Homes are given out smallest size first. Which of two equal sizes comes first is decided by an exchange sort that is not stable, so it depends
on the place of every name in the compiler's list, temporaries included:
1. Every declaration gets a number. Within one block the last declaration gets the lowest. Parameters come first. The list starts with the highest number.
2. Two or three passes sort it by conflict savings (comparator 62ba5: flag 0x100 last, names with savings before names without, more savings first, without
   savings the higher number first). Between passes new names enter at the front and unused ones drop out. Savings are about 20 to the power of
   the loop depth for each reference.
3. Temporaries of the register allocation enter at the front. The last sort (5eb49) puts flag 0x200 first, then smaller sizes, then equal
   numbers by larger offset.
All passes use the same gaps: g = g/2 + u with u alternating 0, 1 (at least 1), each repeated until nothing changes.

So for names of equal weight the declaration order decides, and it can be computed from one trace instead of searched for:
`tools/slotorder.py` (idea from mdk_recon). It also says when no order can help: then a variable, a scope or a temporary differs from the
original. `tools/slotsearch.py` uses that as the score of a source form. A new order may also change registers; then the prediction does not hold.

Dead stores take part too (PROVEN 2026-12-16 on INIT_AFFICHE_PAD_SCREEN): `w = -1;` before `w` is set again, or a local that is only written, gives no
instruction but a name in these lists. Without either of its two dead stores the function is no longer exact. `tools/bsearch_dead.py` proposes them.

Correction (PROVEN 2026-12-17): a name with flag 2 in the last sort is an alias (the byte or word part of a wider name) and never gets a home of its own.
slotorder.py counted it, so it saw 14 wrong pairs in INIT_AFFICHE_GRAPHIC_SCREEN where 3 were wrong. Without aliases it reports 0 wrong pairs, as it must, on all
72 exact functions with three or more homes in a random sample of 700. Results of slotorder/slotsearch from before this date may be wrong where shorts or arrays have homes.

## A byte pointer plus a product: u32 sums give a three-operand add (PROVEN 2026-12-17, DISPLAY_FOND_MENU and FonduOption)

`p = buffer + x + y * 320;` adds into a register that is already there (`add`). `p = (u8 *)(x + (u32)buffer + y * 320);` gives `lea r, [a + b]`, also for the product
first, `y * 320 + (buffer + x)`. Exact functions of the same unit (apparition_prg, FonduPixel_prg, fondu_prg) are written like this. Look for it when DOS has a
`lea` with two plain registers where ours has an `add`. tools/autotpl.py proposes the forms. The port needs the pointer form (64 bits).

## Tests that are never true (PROVEN 2026-12-16, by traces and by three exact functions)

A test that the type of its variable makes false, with a body, as in `if (u8_local > 255) x = y;` or `if (unsigned_local < 0) x = 0;`, leaves no
instruction, but the back end has by then counted its references and made its names. It therefore changes the sorts above and equal register priorities.
Without effect on the list: unused locals, dead stores, `if (0)`, an empty body, `do {} while (0)`, unused labels, redundant casts, `register`.
Real code (not folded): `u8 == 256`, `s16 >= 40000`, `k & 0x100`, `x != x`.
Valid C with no effect at run time, but nobody would write it: the function is tagged SYNTHETIC and the line carries a comment. Used in
menu.AFFICHE_ECRAN_OPTIONS, affiche.display_text_sin and load.LoadPcxOptions. The original must have had something else there that made one more name; an
unsigned value through a clamp or ABS macro is a candidate (HYPOTHESIS). Search option: `bsearch.py --levers` (tools/bsearch_levers.py), off by default.

## Watcom 10.6 allocator internals (PROVEN from the WCC386 10.6 binary, build/workers/cg_re, 2026-10-22)
- Stack homes: an UNSTABLE Shell exchange sort over ALL backend names of the function, then filtering to the names that
  need homes; no declaration-order key; same-ID aliases sort by descending offset (168/168 real sorts; 19/19 homes in
  four NEAR functions). Hence tie order depends on the complete set/order of backend names (incl. temporaries and
  locals later optimised away) - this is the "hidden backend records" effect.
- Global conflicts are sorted by unsigned savings only, through the same unstable sorter (218/218 sorts).
- Colouring (GiveBestReg): maximise full/half-size move affinity, then prefer a fully contained GivenRegisters choice,
  then the first eligible list entry (3,575/3,575 decisions). 10.6's dword list has EBX before ECX (OW1.4: ECX before
  EBX; table at RVA 7f674); byte/word lists equal OW1.4 (AH=1, AL=2 order index).
- LdStAlloc::FindRegister uses per-width rovers that advance BEFORE testing: with no exclusions its first byte choice is
  AH, while an unconstrained global temp gets AL - explains direct-predicate AH vs explicit-snapshot AL (ra_byte).
- Loop cost = 20^min(depth,5) (SetLoopCost table 1,20,400,8000,160000,3200000).

## C constructs and backend records (inv_shape, Watcom 10.6 game profile, 2026-10-22)

**PROVEN, scoped measurements:** 58 synthetic functions in `build/workers/inv_shape/probes/constructs.c`, observed through the cg_re/inv_alloc read-only debugger harness. Compiler = pinned wc106 `-zq -oaxt -s -5r -fpc`. The complete observed OMF equals the normal same-path OMF. This table is a set of calibrated examples, not a C-to-IR predictor or a matching recipe.

Counts are **R/H**, the numbers of ALL backend names entering the first rough sort and final home sort. H is NOT the number of stack homes. The following partition refers to the first rough input: C = a surviving user master identified through AllocUserTemp, anon = anonymous name, alias = flag-2 alias, opt = optimizer symbol. A nonzero symbol field alone does not establish a C local; loops also synthesize symbol-tagged constants. Numeric IDs are function-local. The raw records, savings/conflicts, rover choices and five IR phases are in `probes/summary.json` and the adjacent traces/listings.

| ID / construct | Probe functions and R/H; first-input partition | Record consequence and limits |
|---|---|---|
| S1: Name a sum: `return x+w-bx` -> `t=x+w; return t-bx` | `add_expr`: 8/8; 3 C, 5 anon, 0 alias, 0 opt; `add_named`: 8/8; 4 C, 4 anon, 0 alias, 0 opt | 8 records remain 8; the ADD result becomes a C master. Naming is not an extra-record operation. |
| S2: Copy then compound-add: `t=x; t+=w; return t-bx` | `add_expr`: 8/8; 3 C, 5 anon, 0 alias, 0 opt; `add_compound`: 7/7; 4 C, 3 anon, 0 alias, 0 opt | 8 -> 7: the promoted left operand is the named destructive ADD destination; the separate ADD-result name disappears. Short a=a+b versus a+=b is instead identical in this probe (short_assign/short_compound, 2/2). |
| S3: Name the left or right promotion | `add_expr`: 8/8; 3 C, 5 anon, 0 alias, 0 opt; `add_named_left`: 8/8; 4 C, 4 anon, 0 alias, 0 opt; `add_named_right`: 8/8; 4 C, 4 anon, 0 alias, 0 opt | Same total, different owner and creation order. Naming the right operand creates its CONVERT before the left CONVERT, without commuting ADD operands. Full-unit ECLAIR shows that this does NOT guarantee the required conflict order. |
| S4: Reuse an existing result for the second calculation | `two_sums`: 9/9; 5 C, 4 anon, 0 alias, 0 opt; `second_reuse`: 8/8; 5 C, 3 anon, 0 alias, 0 opt | 9 -> 8: one second-expression name disappears. Reusing the variable is distinct from adding a new local. Two ETINCELLES trials confirm count reduction, but neither closes. |
| S5: ?: versus if/else assignment | `choose_ternary`: 4/4; 3 C, 1 anon, 0 alias, 0 opt; `choose_init`: 4/4; 3 C, 1 anon, 0 alias, 0 opt; `choose_if`: 4/4; 4 C, 0 anon, 0 alias, 0 opt | All have 4 surviving records. The initialized ternary discards the C result local and retains an anonymous merge; if/else retains the C master instead. AllocTemp calls differ (5,6,5), despite equal surviving totals. choose_short_init/choose_short_if likewise 4/4 with anonymous versus named result. |
| S6: Ternary absolute value versus in-place update | `abs_ternary`: 2/2; 1 C, 1 anon, 0 alias, 0 opt; `abs_inplace`: 1/1; 1 C, 0 anon, 0 alias, 0 opt | 2 -> 1 surviving records: the ternary merge disappears. This is already a documented failed source direction for the constrained moskito case; it was NOT recompiled here. Not an ABS-helper justification. |
| S7: Repeated expression versus snapshot | `repeated_sum`: 9/9; 3 C, 6 anon, 0 alias, 0 opt; `snapshot_sum`: 6/6; 4 C, 2 anon, 0 alias, 0 opt | 9 -> 6, including a named shared value. This probe uses value parameters, so the call cannot change those operands. repeat_word/snapshot_word separately produce 4 -> 5, but are NOT interchangeable when consume can change the global. |
| S8: Direct byte predicate versus byte snapshot | `predicate_byte`: 1/1; 0 C, 1 anon, 0 alias, 0 opt; `snapshot_byte`: 2/2; 1 C, 1 anon, 0 alias, 0 opt | 1 -> 2, with a useful C byte master. Allocation/rover history changes. This is the established stackRay/ra_byte direction, not a new closure here. |
| S9: Byte offset update: direct / byte / promoted short / wide snapshot | `adjust_direct`: 3/3; 2 C, 1 anon, 0 alias, 0 opt; `adjust_snapshot`: 4/4; 3 C, 1 anon, 0 alias, 0 opt; `adjust_promoted`: 3/3; 3 C, 0 anon, 0 alias, 0 opt; `adjust_wide`: 4/4; 3 C, 0 anon, 1 alias, 0 opt | 3 / 4 / 3 / 4. The byte snapshot adds a C byte record; the short snapshot replaces the anonymous conversion; the wide snapshot creates a 2-byte alias of the named 4-byte master. adjust_wide has only 3 AllocTemp events but 4 surviving records: alias creation is not covered by AllocTemp counts. |
| S10: `sum+=*p++` versus `sum+=*p; ++p` | `ptr_post`: 7/7; 3 C, 2 anon, 0 alias, 2 opt; `ptr_pre`: 6/6; 3 C, 1 anon, 0 alias, 2 opt; `ptr_bottom`: 6/6; 3 C, 1 anon, 0 alias, 2 opt | 7 / 6 / 6: *p++ retains the old-value pointer name (flag 8); reading *p then ++p or p=p+1 does not. Two optimizer-symbol records are also present in all three. Unused prefix/postfix scalar results are a separate question. |
| S11: Equivalent element-address spellings | `addr_index`: 5/5; 2 C, 3 anon, 0 alias, 0 opt; `addr_plus`: 5/5; 2 C, 3 anon, 0 alias, 0 opt; `addr_bytes`: 5/5; 2 C, 3 anon, 0 alias, 0 opt | All 5/5. p[i], *(p+i), and byte-address arithmetic with the element scale do not change the set in this context. No reason to repeat those spellings on a constrained target without another discriminator. |
| S12: `a+b<c`, `c>a+b`, or `t=a+b; return t<c` | `cmp_sum_left`: 10/10; 3 C, 7 anon, 0 alias, 0 opt; `cmp_sum_right`: 10/10; 3 C, 7 anon, 0 alias, 0 opt; `cmp_named`: 10/10; 4 C, 6 anon, 0 alias, 0 opt | All 10/10. Naming the sum changes ownership; reversing operands changes comparison source order, not the count. compare_if/compare_ternary/compare_assign also all have 5/5 after frontend temporary removal. |
| S13: Redundant promotion cast versus unsigned cast at a call | `argument_byte`: 2/2; 1 C, 1 anon, 0 alias, 0 opt; `argument_short_cast`: 2/2; 1 C, 1 anon, 0 alias, 0 opt; `argument_unsigned_cast`: 3/3; 1 C, 2 anon, 0 alias, 0 opt | 2 / 2 / 3 surviving records. The intermediate s16 cast creates an extra transient AllocTemp but disappears before sorting. The unsigned cast prevents reuse of the signed-int promotion across the call, retaining a distinct conversion for the return; values still fit int for the u8 domain. |
| S14: Narrowing a sum versus promoting operands | `cast_sum`: 4/4; 2 C, 2 anon, 0 alias, 0 opt; `cast_operands`: 5/5; 2 C, 3 anon, 0 alias, 0 opt | 4 / 5. This changes arithmetic semantics outside the narrow range; count reduction alone is not evidence to narrow a target. add_cast/add_expr both 8/8: redundant s32 casts do nothing there. |
| S15: Name a scaled product | `product_direct`: 8/8; 2 C, 6 anon, 0 alias, 0 opt; `product_snapshot`: 8/8; 3 C, 5 anon, 0 alias, 0 opt | Both 8/8, with anonymous versus C-owned product. The full-unit UFO trial likewise keeps its counts and its typed operation/dependency graph after owner/ID normalization, but changes allocation and loses the previously STRICT table owner. Cardinality and ownership alone do not determine the desired priority. |
| S16: Short versus wide cross-call copy / difference | `narrow_copy`: 2/2; 1 C, 1 anon, 0 alias, 0 opt; `widen_copy`: 2/2; 2 C, 0 anon, 0 alias, 0 opt; `narrow_delta`: 5/5; 3 C, 2 anon, 0 alias, 0 opt; `wide_delta`: 6/6; 3 C, 3 anon, 0 alias, 0 opt | Copies both 2/2, with differing ownership; difference/Abs cases 5/5 versus 6/6. Width, owner and number of names are separate axes, and width changes require independent semantic evidence. |

**STRONG interpretation, supported by these probes and six full-unit trials:** ownership replacement, name elimination, alias creation, and global/local conflict membership must be tracked separately. Equal counts do not mean equal records; a new C spelling can preserve the local conflict prefix. Deleting one name in a frozen final list is not a prediction of a C edit that also changes earlier savings, aliases, reductions or scheduling.

**PROVEN full-unit negatives (4 functions / 3 units, six source trials):** ECLAIR named-left remains 352 B/4 differences; named-right 352 B/2 differences but retains width-before-X conflict priority. ETINCELLES result reuse (both sites / second site only) gives 556 B/83 or 33 differences. UFO named scaled offset gives 844 B/363 differences and loses test_block_chdir STRICT. FonduPixel X snapshot gives 212 B/24 differences. None gains STRICT. ECLAIR 4 -> 2 is only a byte-diagnostic improvement. No closing source is proposed.

**PROVEN conditional inverse negatives:** on the frozen slope graph, neither conversion-owner replacement at the five actual sprite-declaration positions (10 cases) nor one added byte snapshot there (5 cases) yields all five DOS homes. On the observed new pixel-X graph, seven declaration positions retain Y-before-X. These are calculations on JSON under the stated record assumptions, not C permutation compiles or impossibility proofs.

**OPEN:** original record graphs and combined colour/home/scheduling constraints. The table gives no calibrated way to suppress the late Score TEST substitution, change a call-live eligibility set, or select an original fill/helper implementation. Prior negatives and helper gates remain in force.

## Watcom 10.6 Score pass: register-equivalence substitution (PROVEN from the binary, build/workers/cg_score)
- TryRegOp (RVA 7375a) replaces an operand by the FIRST accepted older member of its register-equivalence ring (preferred
  next-live search, then an unconditional-liveness fallback); ChangeIns (73515) checks operand size, a valid generation
  entry and CC compatibility. Replayed 1,482/1,482 captured decisions. There is no per-expression/no-score flag.
- Ordinary copies (ScoreMove/RegAdd/RegInsert) create the rings; a physical (also partial) redefinition of the source
  register severs the equivalence; rings propagate through single-input blocks and reset at multi-input joins.
- B5: the four DOS `TEST EAX` sites survive only if EAX's ring has no older member at the predicate (a join or a source
  redefinition before it). C edits that create that state flip the TEST but change other instructions (stoneman 1 ->
  470 diffs, luciole 2 -> 87) - the original differs in more than this decision. OPEN which original IR fact held.

## Byte-register rover and case source order (PROVEN 2026-10-22, fee DO_FEE_ETAPE)
- LdStAlloc's byte rover list is AL, AH, DL, DH, BL, BH, CL, CH (Watcom hw bits AL=2, AH=1, DL=0x80, DH=0x40, BL=8,
  BH=4, CL=0x20, CH=0x10); it advances one entry per request BEFORE testing and skips excluded registers. Requests are
  made in IR block order (source order), including requests whose instruction LdStCompress later folds back into a
  memory operand - those still consume a rover step.
- Consequence: one extra/missing early request shifts EVERY later byte register by one list position (DL<->DH,
  BL<->BH, AL<->AH). DO_FEE_ETAPE: the original has `case 0:` as a separate FIRST case with the same body as `default:`
  (Watcom merges the identical blocks, so the final code and jump table look like one shared block at the end); its
  store is the first request. Moving it closed DO_FEE_ETAPE and, through its jump table, wait_for_dialogue_fee.
- Tool: build/workers/inv_alloc/debug_compile.py now records the IR instruction served by each rover request
  (`instruction` field), so a register mismatch can be traced to the exact request order.
- Profile difference in the home sort (hm_inverse, PROVEN): under the HMI profile (-od, unoptimised) unused scalar locals
  KEEP stack homes and take part in the unstable home sort, unlike the game profile (-oaxt), where they create no backend
  record (h6_locals). Local declaration order derived from the traced sort closed hmi_system sosDIGIUnInitDriver and
  sosFreeVDSPage; the sample functions' homes are recovered by the same inverse but pointer-lowering differences remain.

## Compare with zero: TEST is selected, CMP reg,0 is never generated (PROVEN from the 10.6 binary, build/workers/cg_cmp)
- Comparison opcodes (all widths) select generation tables whose register-vs-constant entry with verify V_OP2ZERO
  (constant kind ABSOLUTE, fits I16, value 0) comes BEFORE the immediate CMP rows and emits G_TEST (TEST r,r). This is
  instruction selection during expansion (not a peephole); no flag-user or block-context condition exists. Hence
  Watcom 10.6 C never emits `CMP reg,0` for a register compared with an absolute zero.
- Audit of all 296 game NEAR: 150 DOS `CMP reg,0` sites - 40 inside the sgn ORIGINAL_INLINE helper, 104 in Watcom's
  strcpy intrinsic loop, 6 in protection/interrupt sequences next to DR/INT instructions (INIT_OPTIONS_CHOICE x4,
  FIN_MAP_LOOP x1, LOAD_CONTINUE_SCREEN x1). Those 6 are STRONG evidence of whole-sequence original inline assembly
  (also opaque control flow: a near JE over 14 bytes, an explicit success JMP). Not covered by the current pragma rule
  (only DR/INT themselves may be inline) - user decision pending.

## Double constants: the 10.x front end snaps to 16 significant digits (PROVEN 2026-10-23, build/workers/fpu_cw)
- Every double constant emitted by stock Watcom 10.0/10.0a/10.5/10.6 (wcc386 and wpp386, native NT loader and the
  DOS4GW/W32RUN-hosted BINW compiler under DOSBox-X) equals the correctly rounded value of its decimal rounded to 16
  significant digits: `0.10526315789473684` -> 3fbaf286bca1af25 (= 0.1052631578947368), `...685`..`...694` -> ...af2d,
  `...695`.. -> ...af34. Folded expressions (`1.0/9.5`, `2.0/19.0`, `1/(9.0+0.5)`, `L`/`f` suffixes, casts; 26 forms in
  initialisers and code) land on the same grid. Independent of the x87 control word (0x27F vs 0x37F forced in the
  compiler process: identical output). Watcom 11.0 and OW 1.4 convert exactly (...af28).
- DOS anomaly: box CalcTab (1:13f70, also v1.12 1:13b55) multiplies by 3fbaf286bca1af28 = the correctly rounded
  1/9.5, which is OFF this grid - no 10.x literal or fold can produce it. Every other double constant in DOS game code
  (6 sites: init_calcbloc_func, collision_rayman, DoneMusic, SpriteWorldBlocksFree) is on the grid. box compiled by
  11.0 matches 0/14 functions (10.6: 9/14), so the object's code generator is 10.x. OPEN: the original front end
  (a patched 10.x with exact conversion?) or a non-literal origin. CalcTab stays NEAR (1 byte); never patch the
  constant by other means.
- Also on the grid (2026-10-23): Watcom C 9.5a and 9.5b (ev_toolchain vendor-patch reconstruction, DOS host under
  DOSBox-X). No patched 10.x C compiler binary was found (ev_toolchain: 10.0b = FDIV update, 10.5a C used by POV-Ray
  but not obtained, "10.6a" = linker update, QNX 10.6 A/B = separate product stream).

## Inline code as a scheduling barrier (PROVEN 2026-12-16, load.c)
An inline pragma with `modify exact []` has no register effect for the scheduler, so independent loads such as `mov ebx,1` of a following
call move in front of it. Without a modify clause (or with `modify []`) the standard effects hold and the instruction stays first.
DOS has INT3 first at 1:36264, 1:363c4 and 1:3664a, so the original pragma was declared without `exact`. A contract counts as known only
when a STRICT function depends on it.

One register too many has the same effect as a wrong instruction (PROVEN, cheat.c): DOS LOAD_CONTINUE_SCREEN runs INT 21h AH=36h, which
changes EBX, but saves only ECX and EDX. The original declaration therefore left EBX out. With `modify exact [eax ecx edx]` the function is
STRICT with its service-number MOV in plain C, and its right length also lets InitPcSoundCard enter. Read the list off what the users save.

`MOV reg,0` (PROVEN for game code, scan 2026-12-16): no STRICT function contains one from plain C; all 8 are the `fill` helper. The other 7 in
game code stand before `REP STOSD` or before `MOV DR0,EAX`. So it marks inline code. 1:34e10..34e4d (load_world) and 1:08447..08484 (PcMain)
are the same bytes: debug watch on the BIOS tick, two waits with STI, watch off with `MOV EAX,0`. As one protection sequence
(AGENTS.md rule of 2026-10-23) both get the right length; load_world 782 -> 102, PcMain 162 (open: `MOV EDI,1` at 1:08544, never read).
`AND EAX,0FFFF1FF0h` (1:083da, main) is another mark: C narrows it to `AND AX`. main's flag and debug-register sequence 1:083c0..083ed as one
block makes main STRICT from its natural source. tools/foreign.py lists every such instruction left in open functions.

## Watcom 10.6 instruction scheduler (PROVEN from the binary, build/workers/sched, 2026-10-23)
- Runs in PostOptimize after register allocation, **inside each basic block** (blocks of <=2 IR instructions are
  skipped); it never moves code across a join or branch. Model build/workers/sched/model.py replays 118/118 block DAGs
  and 867/867 selections (11 real functions in 9 units + 12 synthetic alias probes + 3 trials).
- Dependences: RAW/WAR/WAW by name identity, not addresses or C pointer types (no TBAA). Different direct globals never
  alias, however adjacent; same global aliases iff byte ranges overlap; a store through a free pointer aliases a global
  read only if that global is address-taken (USE_ADDRESS) - otherwise -oa separates them; identical-base indexed pairs
  are separated if the index is not redefined in between. HiddenDependancy (6d1e5) also links instructions that share
  a register READ (result + operand 0 of two-operand forms; full register family, so AL/AH serialize) - validated by 23
  pair edges in 7 functions.
- Selection builds the block bottom-up: lowest StallCost against the built suffix, then highest DAG height, then the
  index-adjust preference, then stallability (+3 per indexed operand, +2 register, +1 direct memory, +3 indexed result),
  then the greatest backend instruction ID. Pentium FU table at 782e3 (CPU >= 5). The generation-table row, not the
  emitted bytes, decides FU class, so identical machine instructions need not mean identical scheduler input.
- (2026-12-17: allocate_splash and AFFICHE_KEY_SCREEN below are STRICT now. The first needed the store in every branch instead of one after them, the second
  the right data boundary. "Only the order differs" was a wrong IR both times, as this paragraph says.)
- Consequence: source statement order is not a general scheduler control. Of 306 NEAR functions, 7 differ only in
  order (allocate_splash, AllocateBonus, InitPcSoundCard, AFFICHE_KEY_SCREEN, SaveScreen,
  dos_allocate_conventional_block, effect_helper_50738). 2 are ILLEGAL schedules of our DAG (dosmem: alias/name +
  HiddenDependancy edge - an address-taken global's load cannot sink below a pointer store; effect_helper_50738:
  HiddenDependancy), so the IR differs before scheduling. 5 are LEGAL orders our build ranks differently (stall cost /
  DAG height decide), so the priority inputs differ (generation rows, edges, instruction IDs). `tools/explain.py` now
  reports this per reorder window (`schedule` mechanism, tools/scheduler.py, t_sched).
  y_floor and CalculVitesseJumelle are not scheduler cases (copy missing / placed in another block). 0 closures.

## Source forms that are not the same to wcc386 (PROVEN by STRICT functions, 2026-12-17)
- `x--;` and `--x;` as statements give the same instructions but can order the stack homes differently (aff_luciole).
- An assignment at the end of every branch is merged by the compiler into one store, and the instructions after the join are scheduled differently from one
  shared assignment after the branches (allocate_splash).
- Running variables such as `d += 2` next to a loop counter are usually the compiler's own strength reduction. Written by hand they cost registers; the plain
  formula (`y += 2*i + 1`) gave all of them at once (aff_luciole). The Android code shows the formula.
- Each loop with its own counter, or one counter for all: the homes differ (aff_luciole, do_flocons).
- `(s16)(a / 4)` against `a / 4` stored into an s16, and `x = a - b; x += c;` against `x = a - b + c`: same instructions, other registers or homes (do_flocons).
- 16-bit and 32-bit requests rotate over A, D, B, C, SI, DI; the list advances before it tests and skips registers in use (`tools/rovers.py` shows it).

## Prototypes of assembly routines (PROVEN 2026-12-16, the sprite routines)

`#pragma aux NAME parm [..]` fixes the registers of an assembly routine, but the C prototype still decides what the caller does before the
call. wcc386 evaluates the arguments right to left and converts each one to its parameter type. With a wrong parameter ORDER or WIDTH the
registers at the call are right and every caller stays NEAR, whatever its body looks like.

Reading the prototype off the DOS callers:
- the argument computed LAST before the call is the FIRST parameter, and so on backwards (a call inside an argument makes this visible);
- `xor r,r; mov r8,..` or `movzx r,r8` into the register = `u8`; `xor r,r; mov r16,r16` or `and r,0FFFFh` = `u16`; an early `movsx` or
  `sar r,16` = an `s32` parameter fed by an `s16` value; no extension at all = the value already has the width of the parameter.

Instance: the eight `DrawSprite*` routines were declared `(s32 x, s32 color, s32 y, u32 size, u8 *dest, u8 *image)`. DOS evaluates
y, x, size, dest, image, color, with a `u8` color and a `u16` size: `(u8 color, u8 *image, u8 *dest, u16 size, s32 x, s32 y)` with
`parm [edx] [esi] [edi] [ecx] [eax] [ebx]`. display_sprite, display_sprite_NoClip, DISPLAY_CYMBALE and display_etoile became STRICT;
the first two with plain nested arguments, after long searches with the old declaration had failed.

The register effects are part of the declaration too. `modify exact [..]` says which registers survive the call, so the compiler keeps
values there. We had added such clauses from the assembly ("PUSHAD: changes nothing"), but the original source did not have them: without
`modify` the compiler gives up EAX and the parameter registers, and DOS callers do leave EAX unused across the calls while spilling a counter.
With the plain `parm [..]` form map_ngawe.DRAW_MAP became exact with its existing source (score 1452 -> 0, 896 bytes), and frame.build_map and
frame.build_column_map after a short search. Control, 2026-12-16: the clause was removed from all C-visible assembly routines at once (60
declarations) and not one of the 1,726 STRICT functions changed, while a wrong parameter register is caught at once. So the plain form is the
rule. Two keep a clause because the routine really changes EDI, which is no parameter (asm_037e4, sub_1268A).

A 16-bit value loaded into a parameter register with NO extension at all (`mov r16,[mem]`) points to a small struct passed by value (STRONG, one instance): a
`u16` is extended, a 2-byte struct is copied as it is. Instance: movie.sub_3A34C takes two pixels (DOS 1:2a9ae loads CX directly, and the
callee reads the bytes separately); with the struct its caller sub_3A8A0 is STRICT.

SIGNEDNESS of a 32-bit parameter counts too (PROVEN 2026-12-17, box.gauge). With an `s32` parameter the conversion of an `s16` argument is the same
expression as any other widening of that variable, so the compiler reuses it (`mov edx,esi`); with `u32` it is a different conversion and the variable is
widened again (`movsx edx,si` after an earlier `movsx esi,si`, and a `sar r,16` load that is not shared). A value widened twice without a write in between
therefore points to `u32`. gauge needed it in both routines it calls, DrawBorderBoxNormal and DrawBlackBoxNormal (`u32 x, y, height, width`); the other
functions of box.c that call them stay exact with either form.

It holds for bytes as well (PROVEN 2026-12-17, display.AFFICHE_ECRAN_SAVE): `mov r,[x-3]; sar r,24` for a `u8` variable means that the parameter is `s8`,
`xor r,r; mov r8,[x]` that it is `u8`. The colour of display_deform_text is `u8`, like that of display_text; the definition in affiche.c stays exact with it.
The scan of the same day over the 42 open functions (each parameter alone, all together, also the globals) had shown exactly this as its only gain
(1163 -> 1121), and we passed over it because the score hardly moved. Take such a gain as a fact when it makes one instruction equal.
CORRECTION: an earlier version of this page named sub_3BEE0 as the function with that gain; the log lines of two processes were mixed.

A formula that DOS computes in 32 bits and stores in an `s16`, where ours works in 16 bits (`mov bx,[x]` against `mov ebx,[x]`), had its sum in an
`s32` local (STRONG, BOX_IN_COLL_ZONES 858 -> 628: `s32 v = a + b; v += v; v -= c + d; x = v;`). One `sub` in which a variable is widened a second time
just before it, as in gauge, points to an unsigned subtraction (INIT_AFFICHE_ECRAN_OPTIONS, not closed).

C functions called through a prototype of our own have the same effect. affiche.display_text (score 1316 -> 0) and
display.DISPLAY_STAGE_NAMES needed `s16 calc_let_Width(u8, u32)`, which is how the function is really defined. But the definition does not
always win: menu.c calls calc_largmax_text as `s32` with wide arguments although it returns `s16`; seven STRICT functions of menu.c are lost with
the real prototype, so that file did not see it. Scan of 2026-12-16 over all open functions and every C function they call (one change at a
time: each return type, each width of each integer parameter, no prototype): no further closure.

A routine is suspect when NO function that calls it is STRICT. `python tools/contracts.py --unproven` lists those.

## Tools for allocator analysis (adopted 2026-10-23 from build/workers/t_cgtrace)
`python tools/explain.py UNIT FUNC [--source FILE.c] --out build/cgtrace/<new>` traces the pinned compiler (observation
harness; refuses when the observed object differs from a normal build) and prints each difference against DOS by
mechanism with the IR instruction involved. `python tools/cgtrace.py SRC.c [--profile P] [--func F] --out DIR` writes
the raw per-function trace (IR per phase, home and conflict sorts, colour decisions, rover requests with served
instructions, Score substitutions). Validated on the fee, effect_helper_168c8 and INIT_OPTIONS_CHOICE histories.

## Source permutation (pilot 2026-10-23, build/pilot, build/workers/pilot_mine)
Throughput (2026-10-24, moteur DO_AUTO_SCROLL, 80 compiles): before 1.0 compiles/s; now 5.3/s with --jobs 1,
12/s with --jobs 4, 15/s with --jobs 8 (persistent WorkerPool). Profile showed the compiler at <5% of the old run:
whole-unit AST deepcopy per mutation, whole-unit re-parse per round trip (now a typedef-stub mini context, full
context as fallback), full-state JSON per compile (now throttled; resume reconciles from candidates.jsonl), symbol
tables re-read per evaluation, and the verifier scanning all ~22k oracle fixups per function (now indexed;
verify report byte-identical). Candidates keep only source + compact result (~50 KB instead of ~194 KB).
CORRECTED 2026-12-15 (batch_probe 2026-10-24 said that variants cannot share one compile): they can. Watcom 10.6 merges
identical code and tails across functions of a TU, so IDENTICAL copies and a few leaves deviate (the 86/484), but
198 of 207 measurable NEAR functions compile the same in every batch position. tools/bsearch.py puts 150 variants
in one compile, with separators and an in-place fallback for the deviating families (docs/BSEARCH.md).

- Three arms on 26 NEAR functions: PS1 seeding 0/16 STRICT; conservative permuter 0/26; aggressive permuter 1/26
  (ufo DO_MOVING_WITH_INDICATOR_COMMAND). The hit is repeatable: 4/4 seeds, 138..338 compiles, <= 90 s. Solvable
  functions fall fast, so short broad runs (a few minutes per function) beat long ones; conservative mode is retired.
- Coupled changes are real: 2 of 6 classified winning cores need mutations that are each harmful alone (ufo:
  declaration swap + negation temporary, 2 -> 363 -> 0; inter_box: assignment order + same-width snapshot). When
  testing source changes by hand, try promising pairs, not only single edits.
- No transferable lever is PROVEN yet (>= 3 independent functions): predicate/branch, temporary, address-copy and
  declaration-order families lower scores on 4..6 functions each, but through function-specific combinations.
- Tool defect fixed (4bad18c): pycparser's printer could let a reversed branch's nested if capture the outer else;
  emission now braces every if/else branch and refuses bodies that do not re-read as the intended tree.
- Broad sweep (2026-10-23): 62 NEAR functions with <= 100 differing bytes, aggressive, 400 compiles / 3 min each
  (14,117 compiles, 2.7 h): 1 STRICT (effect_helper_63614, found independently by an agent in the same round) and 11
  reductions. Standalone permuter yield on small residues is ~1/60 per pass; use it as a finishing aid after agent
  work, not as a primary method.

