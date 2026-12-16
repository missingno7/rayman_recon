#include "type_island_abi.h"
/* Local DOS declarations; see docs/semantics/display.json and docs/port/ASM_SPEC.md. */
#ifndef GFIN_DISPLAY_LOCAL_H
#define GFIN_DISPLAY_LOCAL_H
extern s16 SizeScreen;
extern poing_t poing;
extern world_info_t t_world_info[24];

/* Font resources: DOS loads sprite table at +0 and atlas at +4; Android alpha/alpha2 each 12 bytes. */
extern font_t alpha, alpha2;
extern s32 PositionXStageNameWorld[50], PositionYStageNameWorld[50];
extern s32 PositionXStageNameLevel[50], PositionYStageNameLevel[50];
extern s32 LongueurStageNameWorld, LongueurStageNameLevel;
extern s32 TailleStageNameWorld, TailleStageNameLevel, CouleurStageNameWorld, CouleurStageNameLevel;
extern char TexteStageNameWorld[], TexteStageNameLevel[];
extern s32 deter_num_let(u8 c, char *next);
extern s32 calc_let_Width(u8 font, u32 letter);
typedef void stage_draw_t(u8 color, u8 *pixels, u8 *dest, u16 size, s32 x, s32 y);
#pragma aux stage_draw_t parm [edx] [esi] [edi] [ecx] [eax] [ebx]
extern island_draw_t *DrawSpriteColorNormalEtX;

#endif
