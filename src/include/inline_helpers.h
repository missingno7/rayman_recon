/* Shared ORIGINAL_INLINE helpers (AGENTS.md exception, user decision 2026-10-21). Watcom 10.6 game profile.
 * Derived and proven by build/workers/w6_helpers (REPORT.md); sites: scratch/helpers_sites.py -v.
 * See REPORT.md: copy's original advertised clobbers remain OPEN.
 * All string forms reproduce DOS bytes: asmcheck.txt.
 * "modify exact" is the compiler contract, distinct from physical writes. */
#ifndef RAYMAN_INLINE_HELPERS_H
#define RAYMAN_INLINE_HELPERS_H
#include "rtypes.h"

/* ORIGINAL_INLINE, RAYVERSE/Android name. DOS 1:0fab0 (DO_BAT_FLASH),
 * 1:45b30 (frapsol), 1:0aa3c (display_text_sin).
 * Physically only AX/flags change; advertised CX clobber is necessary.
 * Preserve original 16-bit negation overflow at value=-32768.
 * AX value, CL shift, AX result; compiler contract destroys AX,CX.
 * Bytes: 66 85 c0 78 05 66 d3 f8 eb 09 66 f7 d8 66 d3 f8 66 f7 d8.
 * Proofs: DO_BAT_FLASH (bat), frapsol (moteur). */
s16 ashr16(s16 value, u8 shift);
#pragma aux ashr16 = \
  "test ax,ax" \
  "js short neg16" \
  "sar ax,cl" \
  "jmp short end16" \
  "neg16:" \
  "neg ax" \
  "sar ax,cl" \
  "neg ax" \
  "end16:" \
  parm [ax] [cl] value [ax] modify exact [ax cx]

/* ORIGINAL_INLINE, INVENTED name (Android absent).
 * DOS 1:45af0 (fades), 1:40bf0 (mereDenisCanAttak), 1:6e7a4.
 * Physically only EAX/flags change. Advertised EBX/ECX clobbers inferred
 * from repeated bounds reloads: EBX 1:6e7c5, ECX 1:607eb/1:6080e.
 * EAX value, EBX lower, ECX upper; signed inclusive range, EAX 0/1.
 * Bytes: 39 d8 7c 0b 39 c8 7f 07 b8 01 00 00 00 eb 02 31 c0.
 * STRICT proofs: fades (moteur), mereDenisCanAttak (meredenis).
 * Those proofs alone do not discriminate narrower modify lists; see REPORT.md. */
s32 inrange(s32 value, s32 lower, s32 upper);
#pragma aux inrange = \
  "cmp eax,ebx" \
  "jl short out_range" \
  "cmp eax,ecx" \
  "jg short out_range" \
  "mov eax,1" \
  "jmp short end_range" \
  "out_range:" \
  "xor eax,eax" \
  "end_range:" \
  parm [eax] [ebx] [ecx] value [eax] modify exact [eax ebx ecx]

/* ORIGINAL_INLINE, RAYVERSE/Android name.
 * DOS 1:577b5 (DoPoissonBleuRaymanZDD), 1:60ac1 (DO_SURF_CHANGE_HAIRS),
 * 1:4bc1c (do_flocons). ECX object pointer survives the first site;
 * EDX sign survives the second site.
 * EAX signed input/result (-1,0,1); only EAX is destroyed.
 * Bytes: 83 f8 00 74 09 b8 01 00 00 00 7f 02 f7 d8.
 * STRICT proofs: DoPoissonBleuRaymanZDD (poisson), DO_SURF_CHANGE_HAIRS (ray). */
s32 sgn(s32 value);
#pragma aux sgn = \
  "cmp eax,0" \
  "je short end_sgn" \
  "mov eax,1" \
  "jg short end_sgn" \
  "neg eax" \
  "end_sgn:" \
  parm [eax] value [eax] modify exact [eax]

/* ORIGINAL_INLINE, INVENTED name (Android absent).
 * DOS 1:27b9e (sub_37B90), 1:26a2d (DEPART_LEVEL),
 * 1:3fd58 (confirmation_msg), 1:25056 (WORLD_CHOICE).
 * No CLD: incoming DF must be zero. Count/color parameters did not reproduce.
 * Other STOSD count variants are not covered by this fixed-size helper.
 * EDI destination; fills 64000 bytes with zero; destroys EAX,ECX,EDI.
 * Bytes: b8 00 00 00 00 b9 80 3e 00 00 f3 ab.
 * STRICT proofs: sub_37B90/sub_37CDC/sub_37D90/sub_37EE0 (effect1),
 * DEPART_LEVEL (cheat), confirmation_msg (menu). */
void fill(void *destination);
#pragma aux fill = \
  "mov eax,0" \
  "mov ecx,16000" \
  "rep stosd" \
  parm [edi] modify exact [eax ecx edi]

/* ORIGINAL_INLINE, INVENTED name (Android lookup absent).
 * Complete 17-byte body, including CLD. Oracle sites: 1:6e39e and 1:6e3e9
 * (effect_copy_band/effect_copy_pause_band), 1:635b5 (effect_helper_634f0).
 * Source ESI, destination EDI, byte count ECX. Source-FIRST C interface:
 * all six formal-argument orders were tested on both band functions; only
 * [esi] [edi] [ecx] closes both complete functions (contracts.json).
 * Physical/validated compiler clobbers: EAX,ECX,ESI,EDI and flags; clears DF.
 * EAX=count; ECX=0; ESI/EDI advance count bytes; memory is written.
 * EBX and EDX remain live at BOTH band sites (subsequent ADDs without reload),
 * EBP remains live across 1:635b5 (subsequent state member accesses).
 * Full-function STRICT: effect_copy_band (76), effect_copy_pause_band (73),
 * effect_helper_634f0 (292). Fresh audit: 0 previous STRICT losses.
 * No result is consumed: void and the historical return declaration are not
 * uniquely determined by these callers. See REPORT.md for remaining callers.
 * Do NOT add EBX for effect_helper_346b4 alone: both band proofs regress.
 * Bytes: fc 89 c8 83 e1 03 74 02 f3 a4 89 c1 c1 e9 02 f3 a5. */
void copy(const void *source, void *destination, u32 count);
#pragma aux copy = \
  "cld" \
  "mov eax,ecx" \
  "and ecx,3" \
  "je short copy_dwords" \
  "rep movsb" \
  "copy_dwords:" \
  "mov ecx,eax" \
  "shr ecx,2" \
  "rep movsd" \
  parm [esi] [edi] [ecx] modify exact [eax ecx esi edi]
/* ORIGINAL_INLINE: DOS 1:54ffb (convertspeed), 1:6e63e (trompetteWind),
 * 1:0c881/0c894 (DO_DARD_PLAFOND_ALWAYS), 1:238b2/238c5 (DO_DARK_SORT_COMMAND).
 * Entire body: 98 d3 e0. AX signed input, CL count, EAX signed result.
 * Physical writes: EAX and flags. CL is advertised destroyed: repeated
 * loads at 1:0c88e and 1:238bf, despite no physical count-register change.
 * Validated compiler contract: modify exact [eax cx]. CL-only and full ECX
 * lists also pass the two proofs; the historical advertised width remains
 * OPEN. Do not claim these two closures uniquely recover that width.
 * STRICT: convertspeed (pmama), trompetteWind (trumpet), zero old STRICT losses.
 * Added 2026-10-21 (user approval); derivation build/workers/w6_shl/REPORT.md.
 * This narrow helper does not cover the bare-SHL ashl32 variant.
 */
s32 ashl16(s16 value, u8 shift);
#pragma aux ashl16 = \
  "cwde" \
  "shl eax,cl" \
  parm [ax] [cl] value [eax] modify exact [eax cx]
/* ORIGINAL_INLINE (port string output): DOS 1:2ae90..2aeab (movieprefix) and 1:2b2ed..2b308 (movie).
 * Saves all registers, selects VGA DAC entry 1 at port 0x3c8, sends 0x2fd palette bytes from ESI+3 to 0x3c9.
 * Contract `modify []` (standard implicit clobbers): proven at both sites - movie needs it (the caller reloads AH and
 * ESI each fade step, 1:2b290/1:2b2e5) and movieprefix matches identically with it (26/41 unchanged). */
void write_movie_palette(u8 *palette);
#pragma aux write_movie_palette = \
  "pushad" \
  "add esi,3" \
  "mov edx,0x3c8" \
  "mov eax,1" \
  "out dx,al" \
  "mov ecx,0x2fd" \
  "mov edx,0x3c9" \
  "rep outsb" \
  "popad" \
  parm [esi] modify []
/* ORIGINAL_INLINE (added 2026-10-21, user approval), INVENTED palette_output (Android lookup absent).
 * Entire identical body: InitPlasma 1:14049..14060,
 * InitFire 1:14472..14489, SYNCHRO_LOOP_PALETTE 1:3ff0f..3ff26,
 * start_fade_in 1:2c587..2c59e. ESI palette base, EAX first,
 * ECX inclusive last. Proofs STRICT: InitPlasma (box), SYNCHRO_LOOP_PALETTE (menu), actualize_palette (frame); build/workers/w8_mine/REPORT.md for proofs and contract limits. */
void palette_output(s32 first, s32 last, const void *palette);
#pragma aux palette_output = \
 "sub ecx,eax" \
 "inc ecx" \
 "imul ecx,ecx,3" \
 "mov dx,03c8h" \
 "out dx,al" \
 "imul eax,eax,3" \
 "add esi,eax" \
 "cli" \
 "mov dx,03c9h" \
 "rep outsb" \
 "sti" \
 parm [eax] [ecx] [esi] modify exact [eax ecx edx esi]
/* ORIGINAL_INLINE (added 2026-10-21, user approval), INVENTED min32/max32 (Android names absent).
 * min: 1:3310d (jumelle), 1:34609 (effect_prepare_rows).
 * max: 1:3311a (jumelle), 1:345d6/345e8/345fe (effect_prepare_rows).
 * EAX first and return; EBX second; signed 32-bit comparison.
 * There is NO instruction-aligned 32-bit instance in a verified STRICT extent;
 * previous menu hit is inside 66 CMP AX,BX; special hit is outside extent.
 * Proofs STRICT: ChangeDeltaSizeJumelle, ChangeDeltaPosX/YJumelleWithoutLimit (jumelle), effect_prepare_rows (effect34580); advertised EBX clobber OPEN ([eax] also passes); build/workers/w8_mine/REPORT.md for contracts, C negatives and full-function proofs. */
s32 min32(s32 a,s32 b);
#pragma aux min32 = \
 "cmp eax,ebx" \
 "jle short min_end" \
 "mov eax,ebx" \
 "min_end:" \
 parm [eax] [ebx] value [eax] modify exact [eax ebx]
s32 max32(s32 a,s32 b);
#pragma aux max32 = \
 "cmp eax,ebx" \
 "jge short max_end" \
 "mov eax,ebx" \
 "max_end:" \
 parm [eax] [ebx] value [eax] modify exact [eax ebx]
/* ORIGINAL_INLINE (gate met 2026-10-22, build/workers/w10_proofs): constant left shift of a 32-bit value through CL
 * (`mov cl,N` is caller code; plain C folds `x << N` to `shl eax,N`). Bytes: d3 e0 (shl eax,cl). Sites: 4 in 2 functions.
 * EAX value, CL count -> EAX; modify exact [eax cx] (CL reload evidence as for ashl16).
 * STRICT proofs: set_ball_pos (breakout), RAY_GOING_BALANCE (ray); 0 STRICT losses in six audited units. */
s32 ashl32(s32 value, u8 shift);
#pragma aux ashl32 =   "shl eax,cl"   parm [eax] [cl] value [eax] modify exact [eax cx]
/* ORIGINAL_INLINE, ashr32 is RAYVERSE/Android; ashr32_inline is an INVENTED
 * conflict-avoiding C spelling (tools/android.py ashr32_inline: absent).
 * DOS uses a zero test, unlike Android's negative test. For nonzero inputs
 * this is an arithmetic shift (rounding down); zero takes the negate path.
 * Exact recurrence in two currently non-STRICT C functions:
 * instantSpeed 1:45e9f..45ead and 1:45eb5..45ec3;
 * ray_inertia_speed 1:5d04d..5d05b. Additional sites 1:0f639,0f6b0,
 * 0f7b2,0f828,16e1b,16e34. EAX signed value/result, CL count.
 * EDX survives instantSpeed (used by sgn at 1:45ec5) and ray_inertia_speed
 * (a2 used at 1:5d08b); EBX/ESI/EDI survive the instantSpeed sites.
 * Count reloads 1:45eb1 and 1:5d061 establish advertised CL destruction.
 * As for ashr16/ashl16, the advertised upper count-register width is OPEN;
 * [eax cx] is the existing shared-helper convention, subject to matching.
 * All sequences and surrounding register use are in helper_evidence.txt.
 * Register uniformity: the exact 7-instruction sequence occurs 4 times (1:0f639, 0f6b0, 0f7b2, 0f828), always EAX/CL.
 * User decision 2026-10-23: accepted.
 */
s32 ashr32_inline(s32 value, u8 shift);
#pragma aux ashr32_inline = \
 "test eax,eax" \
 "jz short ashr32_zero" \
 "sar eax,cl" \
 "jmp short ashr32_end" \
 "ashr32_zero:" \
 "neg eax" \
 "sar eax,cl" \
 "neg eax" \
 "ashr32_end:" \
 parm [eax] [cl] value [eax] modify exact [eax cx]

/* ORIGINAL_INLINE, INVENTED name (Android abs32_inline: absent).
 * Two-site gate: instantSpeed 1:45e85..45e8b and RAY_BALANCE_ANIM
 * 1:5f291..5f297 have the exact TEST EAX / JGE +2 / NEG EAX sequence.
 * Neither current function is STRICT through plain C (97 and 1 bytes,
 * respectively before this worker); plain-C experiments and traces are
 * retained under build/workers/co_ray/out, manual, and perm.
 * EAX signed input/result, physically only EAX/flags change. EDX survives
 * instantSpeed through its later sgn (1:45ec5); EBX integral speed survives
 * through 1:45ed8. RAY_BALANCE_ANIM returns the EAX result at 1:5f298
 * without any intervening transformation. Exact contract: EAX only;
 * no code/register-allocation pragma is added to an individual unit.
 * Inputs at both cited sites lie within -32768..32768, excluding INT_MIN.
 * Register uniformity (supervisor scan 2026-10-23): all 190 TEST/JGE/NEG absolute sequences in DOS game code use
 * EAX (none uses another register; 27 lie in functions already STRICT) - a C macro would vary registers with
 * allocation, so the original was a fixed-EAX inline routine. User decision 2026-10-23: accepted (supersedes the
 * 2026-10-22 rejection of an abs helper).
 */
s32 abs32_inline(s32 value);
#pragma aux abs32_inline = \
 "test eax,eax" \
 "jge short abs32_nonnegative" \
 "neg eax" \
 "abs32_nonnegative:" \
 parm [eax] value [eax] modify exact [eax]

/* Additional verified DOS fixed-EAX absolute sites (co_ray):
 * RAY_BALANCE_ANIM: 1:5f291
 * determineRayAirInertia: 1:5cd1c
 * set_air_speed: 1:5ca93
 * instantSpeed: 1:45e85
 * retour_couteau: 1:5539d, 1:553af, 1:553dd, 1:553ea
 * RAY_THROW_FIST: 1:569d3
 * alter_fist_speed: 1:56cf7, 1:56d0c
 */
/* Additional retained original Abs sites: rayMayLandOnAnObject 1:5c2cd,1:5c310,1:5c8ed */
/* Additional retained original Abs sites: RAY_RESPOND_TO_NOTHING 1:5ed49 */
/* Additional retained original Abs sites: RAY_SURF 1:609de,1:60a3d */
/* Additional retained original Abs sites: DO_AUTO_SCROLL 1:4a0ec */
/* ORIGINAL_INLINE, INVENTED copy_guarded (Android lookup absent).
 * Complete identical guarded copy: effect_helper_6c7cc 1:6c853..6c866,
 * effect_helper_6c9bc 1:6c9db..6c9ee. Neither caller was STRICT with plain C.
 * ESI source, EDI destination, ECX byte count; EAX retains the byte count,
 * ECX becomes zero and ESI/EDI advance. Clears DF, writes destination.
 * EDX state/map pointers survive both sites; EBP state and EBX zero survive
 * the second. Same physical/compiler contract as copy, plus its DOS guard.
 * Worker proof and full-unit receipts: build/workers/co_fx/GUARDED_COPY.txt.
 * Accepted 2026-10-23 under the AGENTS two-function gate (resolves B7's missing second proof).
 */
void copy_guarded(const void *source, void *destination, u32 count);
#pragma aux copy_guarded = \
  "cld" \
  "mov eax,ecx" \
  "and ecx,3" \
  "je short guarded_copy_dwords" \
  "rep movsb" \
  "guarded_copy_dwords:" \
  "mov ecx,eax" \
  "shr ecx,2" \
  "je short guarded_copy_end" \
  "rep movsd" \
  "guarded_copy_end:" \
  parm [esi] [edi] [ecx] modify exact [eax ecx esi edi]

/* ORIGINAL_INLINE, INVENTED fill_cld (Android lookup absent).
 * Exact complete body: sub_3A1C0 1:2a1ce..2a1d8,
 * sub_3A238 1:2a291..2a29b, sub_3A9F4 1:2a9f8..2aa02.
 * All three were non-STRICT with plain C. Eight plain-C spellings tested
 * in the full movie TU: memset and byte/dword for/while/do loops, no hits.
 * EDI destination, clears 64000 bytes; clears DF. Physical writes EAX=0,
 * ECX=0, EDI+=64000 and flags. EBX/EDX/ESI/EBP unmodified at each site.
 * EDI is restored by the callers' epilogues at 1:2a1da and 1:2aa02;
 * EBX (surface) survives the third site's pointer load at 1:2a9f6.
 * This is separate from fill: CLD and XOR EAX,EAX are original bytes.
 * Evidence and bounded negatives: build/workers/idiom_mine/FINDINGS.md.
 */
void fill_cld(void *destination);
#pragma aux fill_cld = \
 "cld" \
 "xor eax,eax" \
 "mov ecx,16000" \
 "rep stosd" \
 parm [edi] modify exact [eax ecx edi]

/* ORIGINAL_INLINE, INVENTED add_row320 (x + y * 320 for a 320-pixel row).
 * Exact bytes c1 e3 06 01 d8 c1 e3 02 01 d8 at all 8 sites, 4 functions, always EAX accumulator / EBX row, and no
 * other register variant of the sequence anywhere in game code (oracle scan 2026-11-14):
 * sub_3A2D8 1:2a2e4, sub_3A30C 1:2a315, sub_3A34C 1:2a35e, sub_3AFB4 1:2affe (movie),
 * effect_helper_34760 1:34808, 1:34826 (effect34580), effect_helper_6c9bc 1:6ca08, 1:6ca3f (effect6c3b0).
 * None of the four was STRICT through plain C; about 25 plain-C spellings never produce it (Watcom 10.6's own
 * y*320 is lea [y*4] / add / shl 6, which DOS shows elsewhere, e.g. 1:1637e). Contract read at 1:6ca02, 1:34820 and
 * 1:6ca38: EAX x, EBX y -> EAX; EBX ends as y << 8. First use: sub_3A2D8 and sub_3AFB4 STRICT.
 * User decision 2026-11-14: accepted (wave 7, w7_render).
 */
s32 add_row320(s32 x, s32 y);
#pragma aux add_row320 = \
 "shl ebx,6" \
 "add eax,ebx" \
 "shl ebx,2" \
 "add eax,ebx" \
 parm [eax] [ebx] value [eax] modify exact [eax ebx]

/* ORIGINAL_INLINE (port output), INVENTED names: VGA plane select, register index in AL and value in AH.
 * select_read_plane: GC index 4 (read map), ba ce 03 00 00 b0 04 66 ef at SaveScreen 1:282d4 and CaptureVideo 1:1498c.
 * select_write_planes: SC index 2 (map mask), ba c4 03 00 00 b0 02 66 ef at RestoreScreen 1:2834e, its only C site. The
 * original assembly routines DrawSpriteX, DrawSpriteFlipX, DrawSpriteColorX and DrawSpriteColorFlipX have the same bytes.
 * With C statements and a bare OUT the compiler schedules the count load of the following memcpy into the sequence; in DOS
 * the three instructions stay together. First use: SaveScreen and RestoreScreen STRICT.
 * User decision 2026-12-16: both accepted, the one C site of select_write_planes known.
 */
void select_read_plane(u8 plane);
#pragma aux select_read_plane = \
 "mov edx,3ceh" \
 "mov al,4" \
 "out dx,ax" \
 parm [ah] modify exact [eax edx]
void select_write_planes(u8 mask);
#pragma aux select_write_planes = \
 "mov edx,3c4h" \
 "mov al,2" \
 "out dx,ax" \
 parm [ah] modify exact [eax edx]

/* ORIGINAL_INLINE, INVENTED names, user decision 2026-12-16: nine helpers accepted together, most with one function as their only
 * site (the rule asks for two; the user accepted these on the evidence below). Every listed body is STRICT with its helper and was not
 * STRICT through plain C. Site scan of the whole code object: docs/COMPILER.md "Original inline helpers".
 * fill_bytes: sub_3A30C 1:2a329..2a348. Byte run first, then the value doubled into all four bytes of EAX only if dwords remain.
 * fill_words: sub_3A34C 1:2a38b..2a3a6. Count in words; the caller writes the odd last byte.
 * fill_zero: plot2line 1:3876a, 1:387ae, 1:387f8, 1:38838 (four sites in one function). Count in bytes. */
void fill_bytes(u8 *destination, u32 value, u32 count);
#pragma aux fill_bytes = \
 "cld" \
 "mov ecx,ebx" \
 "and ecx,3" \
 "je short fill_bytes_dwords" \
 "rep stosb" \
 "fill_bytes_dwords:" \
 "mov ecx,ebx" \
 "shr ecx,2" \
 "je short fill_bytes_end" \
 "mov ebx,eax" \
 "mov ah,al" \
 "mov bh,bl" \
 "shl eax,16" \
 "mov ax,bx" \
 "rep stosd" \
 "fill_bytes_end:" \
 parm [edi] [eax] [ebx] modify exact [eax ebx ecx edi]
void fill_words(u32 value, u16 *destination, u32 count);
#pragma aux fill_words = \
 "cld" \
 "mov ecx,eax" \
 "shl eax,16" \
 "mov ax,cx" \
 "mov ecx,ebx" \
 "and ecx,1" \
 "je short fill_words_dwords" \
 "rep stosw" \
 "fill_words_dwords:" \
 "mov ecx,ebx" \
 "shr ecx,1" \
 "je short fill_words_end" \
 "rep stosd" \
 "fill_words_end:" \
 parm [eax] [edi] [ebx] modify exact [eax ebx ecx edi]
void fill_zero(u8 *destination, u32 count);
#pragma aux fill_zero = \
 "cld" \
 "xor eax,eax" \
 "mov ebx,ecx" \
 "and ecx,3" \
 "je short fill_zero_dwords" \
 "rep stosb" \
 "fill_zero_dwords:" \
 "mov ecx,ebx" \
 "shr ecx,2" \
 "je short fill_zero_end" \
 "rep stosd" \
 "fill_zero_end:" \
 parm [edi] [ecx] modify exact [eax ebx ecx edi]

/* copy_rect: sub_3AA08 1:2aa27..2aa45, WIDTH x ROWS packed pixels to a 320-pixel surface.
 * copy_rect320: sub_3ABE4 1:2aed8..2aef8, the same with a 320-pixel source as well. Both save all registers (PUSHAD/POPAD). ROWS is
 * tested after the row, so it must not be 0. */
void copy_rect(u8 *destination, const u8 *source, u32 width, u32 rows);
#pragma aux copy_rect = \
 "cld" \
 "pushad" \
 "mov ebp,320" \
 "sub ebp,edx" \
 "mov eax,edx" \
 "and eax,3" \
 "shr edx,2" \
 "copy_rect_row:" \
 "mov ecx,edx" \
 "rep movsd" \
 "mov ecx,eax" \
 "rep movsb" \
 "add edi,ebp" \
 "dec ebx" \
 "jne short copy_rect_row" \
 "popad" \
 parm [edi] [esi] [edx] [ebx] modify exact []
void copy_rect320(const u8 *source, u8 *destination, u32 width, u32 rows);
#pragma aux copy_rect320 = \
 "cld" \
 "pushad" \
 "mov ebp,320" \
 "sub ebp,edx" \
 "mov eax,edx" \
 "and eax,3" \
 "shr edx,2" \
 "copy_rect320_row:" \
 "mov ecx,edx" \
 "rep movsd" \
 "mov ecx,eax" \
 "rep movsb" \
 "add esi,ebp" \
 "add edi,ebp" \
 "dec ebx" \
 "jne short copy_rect320_row" \
 "popad" \
 parm [esi] [edi] [edx] [ebx] modify exact []

/* Counts in dwords, loaded outside the sequence: fill_cld_count effect_helper_63838 1:63855..6385a, copy_cld_count 1:638bd..638c0. */
void fill_cld_count(void *destination, u32 count);
#pragma aux fill_cld_count = \
 "cld" \
 "xor eax,eax" \
 "rep stosd" \
 parm [edi] [ecx] modify exact [eax ecx edi]
void copy_cld_count(void *destination, const void *source, u32 count);
#pragma aux copy_cld_count = \
 "cld" \
 "rep movsd" \
 parm [edi] [esi] [ecx] modify exact [ecx esi edi]

/* Port output. clear_planes: DO_MAIN_LOOP_PC_X 1:07995..079ac, GC index 4 (read map) = 0x0a, then 16,000 bytes cleared.
 * mask_keyboard_irq: PC_keyboard_interrupt_handler 1:325b1..325b7, sets bit 1 (IRQ 1) of the interrupt controller mask. */
void clear_planes(void *destination);
#pragma aux clear_planes = \
 "mov edx,3ceh" \
 "mov ax,0a04h" \
 "out dx,ax" \
 "mov eax,0" \
 "mov ecx,4000" \
 "rep stosd" \
 parm [edi] modify exact [eax ecx edx edi]
void mask_keyboard_irq(void);
#pragma aux mask_keyboard_irq = \
 "in al,21h" \
 "or al,2" \
 "out 21h,al" \
 modify exact [al]

#endif
