#ifndef TYPE_ISLAND_ABI_H
#define TYPE_ISLAND_ABI_H
#include "rtypes.h"
/* Existing external assembly contracts only; no inline code. */
/* PROVEN order and widths of the sprite routines (assembly 1:063e6..06d50; DOS passes the six registers): wcc386 evaluates the arguments
   right to left and extends each to its parameter type. With this prototype display_sprite, display_sprite_NoClip, DISPLAY_CYMBALE and
   display_etoile are exact; none was with another order or width (docs/COMPILER.md "Prototypes of assembly routines"). */
typedef void island_draw_t(u8 color, u8 *image, u8 *dest, u16 size, s32 x, s32 y);
#pragma aux island_draw_t parm [edx] [esi] [edi] [ecx] [eax] [ebx]
typedef void island_snow_t(u8 *, s32, s32);
#pragma aux island_snow_t parm [edi] [eax] [ebx]
typedef void island_copy_t(u8 *, u8 *, u16, s16, s16);
#pragma aux island_copy_t parm [esi] [edi] [edx] [ebx] [ecx]
typedef s32 island_swap_t(u8 *, u8 *, s32, s32);
#pragma aux island_swap_t parm [esi] [edi] [ecx] [eax]
#endif
