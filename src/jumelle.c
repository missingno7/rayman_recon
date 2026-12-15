/* jumelle.c (DOS v1.21, 1:32930..1:34580): binoculars/world-map zoom; -fpc. */
/* Worker candidate. Compile wc106 -zq -oaxt -s -5r -fpc; see NOTES.md.
 * Shared ORIGINAL_INLINE helpers are declared in inline_helpers.h.
 * Local match: 12/19 STRICT; _TEXT remains non-contiguous.
 * DisplayJumellesNormal: explicit guarded midpoint-circle recurrences are STRICT.
 * Function/global names RAYVERSE except ChangeRealPosJumelle (ANDROID).
 * Descriptive locals INVENTED. No shared types changed.
 */
#include "obj.h"
#include "game.h"
#include "map.h"
#include "lowlevel.h"
#include "inline_helpers.h"
#include <string.h>
#include <math.h>

typedef int bool;
#define SCREEN_WIDTH 320
#define SCREEN_HEIGHT 200
#define Abs(x) abs32_inline(x)

extern u8 ChangeJumelleSizeOK;
extern s32 HauteurJumelle;
extern s32 JumAmpDefMul;
extern s32 JumAmpDefPlus;
extern u8 JumelleEffetAutorise;
extern s32 JumellePosX;
extern s32 JumellePosY;
extern s32 JumelleXMin;
extern s32 JumelleYMin;
extern u8 JumelleZoomActif;
extern s32 JumelleZoomAmp;
extern s32 LargeurJumelle;
extern u8 ModeAutoJumelle;
extern s32 ModeAutoJumelleZoomAmp;
extern u8 ParamZoomChange;
extern s32 PositionJumelleDemandeX;
extern s32 PositionJumelleDemandeY;
extern s32 PositionJumelleX16;
extern s32 PositionJumelleY16;
extern u8 PositionStageNameCalcule;
extern s32 RayonJumelle;
extern s32 XSpeedJumelle;
extern s32 Xmap16;
extern s32 YSpeedJumelle;
extern s32 Ymap16;
extern s16 decalage_en_cours;
extern s16 h_scroll_speed;
extern obj_t ray;
extern s16 scroll_end_x;
extern s16 scroll_end_y;
extern s16 scroll_start_x;
extern s16 scroll_start_y;
extern s16 v_scroll_speed;
extern s16 xmap;
extern s16 ymap;

extern s32 *DistPointX;
extern s32 *DistPointY;
extern s32 *ExpPoint;
extern s32 *JumelleZoomDef;
extern s16 scroll_x;
extern s16 scroll_y;
extern s16 dhspeed;
extern s16 dvspeed;
extern u16 WidthNworld;
extern u16 HeightNworld;
extern s32 CompteurJumelle;
extern s32 ModeAutoRayonJumelle;
extern s32 ModeAutoPosXJumelle;
extern s32 ModeAutoPosYJumelle;
extern u8 *EffetBufferNormal;
extern u8 *PLAN2BIT;

void FatalError(char *message);
void *JumelleCalloc(s32 count, s32 size);
void JumelleFreeArray(s32 **array);
s16 myRand(s16 max);
s32 ChangeDeltaPosXJumelleWithLimit(s32 delta_pos_x);
s32 ChangeDeltaPosYJumelleWithLimit(s32 delta_pos_y);
void DefaultJumelleVariable(void);
void ChangeDeltaSizeJumelle(s32 delta_size);
void CalculVitesseJumelle(void);
void ChangeDeltaPosXJumelleWithoutLimit(s32 delta_pos_x);
void ChangeDeltaPosYJumelleWithoutLimit(s32 delta_pos_y);
void ChangeDeltaZoomAmpJumelle(s32 a1);
void CalcObjPosInWorldMap(obj_t* obj);
void MoveRayInWorldMap(void);

void plot2linejumelle(s32 jumelle_x, s32 jumelle_y, s32 plot_x, s32 plot_y, s32 circle2_offset, u8* effet_buf, u8* draw_buf) {
    u8 *effect_origin;
    s32 circle_offset;
    s32 buffer_offset;
    s32 count;
    s32 zoom_top;
    s32 screen_offset;
    u8 *dest;
    s32 *zoom;
    s32 buffer_origin;
    s32 left_x;
    s32 zoom_left;
    u8 *src;

    circle_offset = circle2_offset;
    buffer_origin = JumelleXMin + SCREEN_WIDTH * JumelleYMin;
    effect_origin = effet_buf;
    zoom_left = jumelle_x - 112;
    left_x = jumelle_x - plot_x - circle_offset;
    zoom_top = jumelle_y - 64;
    if (plot_x > circle_offset) {
        // Draw middle part of both circles
        s32 center_width = 2 * (plot_x + circle_offset);
        if (left_x < 0) {
            center_width += left_x;
            left_x = 0;
        }
        if (left_x + center_width >= SCREEN_WIDTH) {
            center_width = SCREEN_WIDTH - left_x - 1;
        }
        if (center_width > 0) {
            s32 top_y = jumelle_y - plot_y;
            s32 lower_y;
            if (top_y >= 0 && top_y < SCREEN_HEIGHT) {
                screen_offset = left_x + SCREEN_WIDTH * top_y;
                buffer_offset = screen_offset - buffer_origin;
                dest = draw_buf + screen_offset;
                src = effect_origin + buffer_offset;
                if (JumelleZoomActif) {
                    /* DOS zoom lookup; local names INVENTED. */
                    zoom = JumelleZoomDef + ((448 * (top_y - zoom_top)) / 2 + (left_x - zoom_left));
                    count = center_width;
                    do {
                        s32 offset = *zoom;
                        *dest = src[offset];
                        ++zoom;
                        ++src;
                        ++dest;
                    } while (--count);
                } else {
                    copy(src, dest, center_width);
                }
            }

            lower_y = jumelle_y + plot_y;
            if (lower_y >= 0 && lower_y < SCREEN_HEIGHT) {
                screen_offset = left_x + SCREEN_WIDTH * lower_y;
                buffer_offset = screen_offset - buffer_origin;
                dest = draw_buf + screen_offset;
                src = effect_origin + buffer_offset;
                if (JumelleZoomActif) {
                    /* DOS zoom lookup; local names INVENTED. */
                    count = center_width;
                    zoom = JumelleZoomDef + ((448 * (lower_y - zoom_top)) / 2 + (left_x - zoom_left));
                    do {
                        s32 offset = *zoom++;
                        *dest = src[offset];
                        ++dest;
                        ++src;
                    } while (--count);
                } else {
                    copy(src, dest, center_width);
                }
            }
        }
    } else {
        s32 left_width = 2 * plot_x;
        s32 right_width;
        s32 upper_y;
        s32 right_x;
        s32 bottom_y;
        if (left_x < 0) {
            left_width += left_x;
            left_x = 0;
        }
        if (left_x + left_width >= SCREEN_WIDTH) {
            left_width = SCREEN_WIDTH - left_x - 1;
        }
        right_x = jumelle_x - plot_x + circle_offset;
        right_width = 2 * plot_x;
        if (right_x < 0) {
            right_width += right_x;
            right_x = 0;
        }
        if (right_width + right_x >= SCREEN_WIDTH) {
            right_width = SCREEN_WIDTH - right_x - 1;
        }

        // Draw top segments
        upper_y = jumelle_y - plot_y;
        if (upper_y >= 0 && upper_y < SCREEN_HEIGHT) {
            // Top segment of left circle
            if (left_width > 0) {
                screen_offset = left_x + SCREEN_WIDTH * upper_y;
                buffer_offset = screen_offset - buffer_origin;
                src = effect_origin + buffer_offset;
                dest = draw_buf + screen_offset;
                if (JumelleZoomActif) {
                    /* DOS zoom lookup; local names INVENTED. */
                    count = left_width;
                    zoom = JumelleZoomDef + ((448 * (upper_y - zoom_top)) / 2 + (left_x - zoom_left));
                    do {
                        s32 offset = *zoom++;
                        *dest = src[offset];
                        ++dest;
                        ++src;
                    } while (--count);
                } else {
                    copy(src, dest, left_width);
                }
            }

            // Top segment of right circle
            if (right_width > 0) {
                screen_offset = right_x + SCREEN_WIDTH * upper_y;
                buffer_offset = screen_offset - buffer_origin;
                src = effect_origin + buffer_offset;
                dest = draw_buf + screen_offset;
                if (JumelleZoomActif) {
                    /* DOS zoom lookup; local names INVENTED. */
                    zoom = JumelleZoomDef + ((448 * (upper_y - zoom_top)) / 2 + (right_x - zoom_left));
                    count = right_width;
                    do {
                        *dest = src[*zoom];
                        ++zoom;
                        ++src;
                        ++dest;
                    } while (--count);
                } else {
                    copy(src, dest, right_width);
                }
            }
        }

        // Draw bottom segments
        bottom_y = plot_y + jumelle_y;
        if (bottom_y >= 0 && bottom_y < SCREEN_HEIGHT) {
            // Bottom segment of left circle
            if (left_width > 0) {
                screen_offset = left_x + SCREEN_WIDTH * bottom_y;
                buffer_offset = screen_offset - buffer_origin;
                dest = draw_buf + screen_offset;
                src = effect_origin + buffer_offset;
                if (JumelleZoomActif) {
                    /* DOS zoom lookup; local names INVENTED. */
                    count = left_width;
                    zoom = JumelleZoomDef + ((448 * (bottom_y - zoom_top)) / 2 + (left_x - zoom_left));
                    do {
                        s32 offset = *zoom++;
                        *dest = src[offset];
                        ++dest;
                        ++src;
                    } while (--count);
                } else {
                    copy(src, dest, left_width);
                }
            }

            if (right_width > 0) {
                screen_offset = right_x + SCREEN_WIDTH * bottom_y;
                buffer_offset = screen_offset - buffer_origin;
                src = effect_origin + buffer_offset;
                dest = draw_buf + screen_offset;
                if (JumelleZoomActif) {
                    /* DOS zoom lookup; local names INVENTED. */
                    zoom = JumelleZoomDef + ((448 * (bottom_y - zoom_top)) / 2 + (right_x - zoom_left));
                    count = right_width;
                    do {
                        s32 offset = *zoom;
                        *dest = src[offset];
                        ++zoom;
                        ++dest;
                        ++src;
                    } while (--count);
                } else {
                    copy(src, dest, right_width);
                }
            }
        }
    }
}


void DisplayJumellesNormal(s32 x, s32 y, s32 rayon, s32 circle2_offset, u8* effet_buf, u8* draw_buf) {
    s32 plot_x = 0;
    s32 decision = 0;
    s32 plot_y = rayon;
    /* First differences of the midpoint-circle decision variable.
     * The guarded declarations also reproduce the DOS induction slots. */
    if (plot_x <= plot_y) {
        s32 east_step = 2 * plot_x + 1;
        s32 south_step = 2 * plot_y - 1;
        do {
            plot2linejumelle(x, y, plot_x, plot_y, circle2_offset, effet_buf, draw_buf);
            plot2linejumelle(x, y, plot_y, plot_x, circle2_offset, effet_buf, draw_buf);
            decision += east_step;
            east_step += 2;
            ++plot_x;
            if (decision >= plot_y) {
                decision -= south_step;
                south_step -= 2;
                --plot_y;
            }
        } while (plot_x <= plot_y);
    }
    if (ParamZoomChange) PrepareJumelleZoom();
}


void InitMatriceJumelle(void) {
    if (JumelleEffetAutorise) {
        DistPointX = (s32*)JumelleCalloc(161, sizeof(s32));
        DistPointY = (s32*)JumelleCalloc(65, sizeof(s32));
        ExpPoint = (s32*)JumelleCalloc(5120, sizeof(s32));
        JumelleZoomDef = (s32*)JumelleCalloc(29025, sizeof(s32));
        if (!DistPointX || !DistPointY || !ExpPoint || !JumelleZoomDef) {
            if (DistPointX) {
                JumelleFreeArray(&DistPointX);
            }
            if (DistPointY) {
                JumelleFreeArray(&DistPointY);
            }
            if (ExpPoint) {
                JumelleFreeArray(&ExpPoint);
            }
            if (JumelleZoomDef) {
                JumelleFreeArray(&JumelleZoomDef);
            }
            JumelleEffetAutorise = 0;
            FatalError("Pas de Jumelle");
        } else {
            s32 y;
            s32 x;
            s32 i;
            for (y = 0; y <= 64; ++y) {
                DistPointY[y] = y * y;
                for (x = 0; x <= 160; ++x) {
                    DistPointX[x] = x * x;
                }
            }
            for (i = 0; i < 5120; ++i) {
                ExpPoint[i] = (s32)(exp(-(double)i / 1024.0) * 65536.0);
            }
        }
    }
    DefaultJumelleVariable();
}


void DefaultJumelleVariable(void) {
    if (JumelleEffetAutorise) {
        JumelleZoomActif = 1;
        ChangeJumelleSizeOK = 3;
    } else {
        JumelleZoomActif = 0;
        ChangeJumelleSizeOK = 3;
    }
    RayonJumelle = 25;
    LargeurJumelle = 87;
    HauteurJumelle = 50;
    JumellePosX = 160;
    JumellePosY = 100;
    PositionJumelleX16 = 2560;
    PositionJumelleY16 = 1600;
    ModeAutoJumelle = 0;
    PositionStageNameCalcule = 0;
    ChangeJumelleVariable();
    if (JumelleEffetAutorise) {
        JumelleZoomAmp = 26 * -RayonJumelle + 32150;
        PrepareJumelleZoom();
    }
}

void ChangeDeltaSizeJumelle(s32 delta_size) {
    RayonJumelle = max32(25, min32(64, RayonJumelle + delta_size));
    ChangeJumelleVariable();
    if (JumelleZoomActif)
        ChangeDeltaZoomAmpJumelle(delta_size > 0 ? -65 : 65);
}

void CalculVitesseJumelle(void) {
    s16 delta_x = PositionJumelleDemandeX - JumellePosX;
    s16 delta_y = PositionJumelleDemandeY - JumellePosY;
    /* DOS 1:3316f..33189: promoted absolute-value snapshots.
     * The remaining difference is the timing of the EDX-to-EDI copy. */
    s32 absolute_x = Abs((s32)delta_x);
    s32 absolute_y = Abs((s32)delta_y);
    s16 dist = absolute_x + absolute_y;
    s32 dx, dy;
    if (dist > 0) {
        delta_x = ashl16(delta_x, 6) / dist;
        delta_y = ashl16(delta_y, 6) / dist;
    }
    dx = delta_x - XSpeedJumelle;
    dx = sgn(dx);
    dx += XSpeedJumelle;
    dx = max32(min32(dx, 16), -16);
    XSpeedJumelle = dx;
    dy = delta_y - YSpeedJumelle;
    dy = sgn(dy);
    dy += YSpeedJumelle;
    dy = max32(min32(dy, 16), -16);
    YSpeedJumelle = dy;
}

void ChangeDeltaPosXJumelleWithoutLimit(s32 delta_pos_x) {
    delta_pos_x = max32(-16, min32(16, delta_pos_x));

    if (ModeAutoJumelle & 1) {
        Xmap16 = (Xmap16 & ~0xF) | (PositionJumelleX16 & 0xF);
        Xmap16 = max32(16 * scroll_start_x, min32(16 * scroll_end_x, delta_pos_x + Xmap16));
        xmap = Xmap16 >> 4;
    } else {
        xmap = max32(scroll_start_x, min32(scroll_end_x, xmap + (delta_pos_x >> 4)));
    }

    PositionJumelleX16 += delta_pos_x;
    JumellePosX = PositionJumelleX16 >> 4;
    ChangeJumelleVariable();
}

void ChangeDeltaPosYJumelleWithoutLimit(s32 delta_pos_y) {
    delta_pos_y = max32(-16, min32(16, delta_pos_y));

    if (ModeAutoJumelle & 1) {
        Ymap16 = (Ymap16 & ~0xF) | (PositionJumelleY16 & 0xF);
        Ymap16 = max32(16 * scroll_start_y, min32(16 * scroll_end_y, delta_pos_y + Ymap16));
        ymap = Ymap16 >> 4;
    } else {
        ymap = max32(scroll_start_y, min32(scroll_end_y, ymap + (delta_pos_y >> 4)));
    }

    PositionJumelleY16 += delta_pos_y;
    JumellePosY = PositionJumelleY16 >> 4;
    ChangeJumelleVariable();
}

/* DOS 1:333d0: the radius margin and position are used directly in both tests (no locals).
 * Initializing the result before the entry clamp reproduces ESI at entry. */
s32 ChangeDeltaPosXJumelleWithLimit(s32 delta_pos_x) {
    bool changed = 0;
    delta_pos_x = max32(-16, min32(16, delta_pos_x));

    if ((xmap != scroll_start_x && xmap != scroll_end_x) ||
        (xmap == scroll_start_x && delta_pos_x > 0) ||
        (xmap == scroll_end_x && delta_pos_x < 0)) {
        if (RayonJumelle / 3 < JumellePosX && 320 - RayonJumelle / 3 > JumellePosX) {
            if (ModeAutoJumelle & 1) {
                Xmap16 = (Xmap16 & ~0xF) | (PositionJumelleX16 & 0xF);
                Xmap16 = max32(16 * scroll_start_x,
                    min32(16 * scroll_end_x, delta_pos_x + Xmap16));
                xmap = Xmap16 >> 4;
            } else {
                xmap = max32(scroll_start_x,
                    min32(scroll_end_x, xmap + (delta_pos_x >> 4)));
            }
            PositionJumelleX16 += delta_pos_x;
            JumellePosX = PositionJumelleX16 >> 4;
            changed = 1;
        }
    }
    ChangeJumelleVariable();
    return changed;
}

/* DOS 1:33520: the radius margin and position are used directly in both tests (no locals).
 * Initializing the result before the entry clamp reproduces ESI at entry. */
s32 ChangeDeltaPosYJumelleWithLimit(s32 delta_pos_y) {
    bool changed = 0;
    delta_pos_y = max32(-16, min32(16, delta_pos_y));

    if ((ymap != scroll_start_y && ymap != scroll_end_y) ||
        (ymap == scroll_start_y && delta_pos_y > 0) ||
        (ymap == scroll_end_y && delta_pos_y < 0)) {
        if (RayonJumelle / 3 < JumellePosY && 200 - RayonJumelle / 3 > JumellePosY) {
            if (ModeAutoJumelle & 1) {
                Ymap16 = (Ymap16 & ~0xF) | (PositionJumelleY16 & 0xF);
                Ymap16 = max32(16 * scroll_start_y,
                    min32(16 * scroll_end_y, delta_pos_y + Ymap16));
                ymap = Ymap16 >> 4;
            } else {
                ymap = max32(scroll_start_y,
                    min32(scroll_end_y, ymap + (delta_pos_y >> 4)));
            }
            PositionJumelleY16 += delta_pos_y;
            JumellePosY = PositionJumelleY16 >> 4;
            changed = 1;
        }
    }
    ChangeJumelleVariable();
    return changed;
}

/* Name ANDROID; recovered DOS entry 1:33670. */
void ChangeRealPosJumelle(s32 x, s32 y) {
    JumellePosX = x;
    JumellePosY = y;
    PositionJumelleX16 = x << 4;
    PositionJumelleY16 = y << 4;
    ChangeJumelleVariable();
}

/* W-TEMP: use the dimensions directly; -oa caches the globals and defers
 * HauteurJumelle's store. DOS 1:3368c..1:33730, all 164 bytes STRICT. */
void ChangeJumelleVariable(void) {
    LargeurJumelle = (7 * RayonJumelle) / 2;
    HauteurJumelle = 2 * RayonJumelle;
    JumelleXMin = JumellePosX - LargeurJumelle / 2;
    JumelleYMin = JumellePosY - HauteurJumelle / 2;
    scroll_start_x = LargeurJumelle / 2 + 2;
    scroll_start_y = HauteurJumelle / 2 + 2;
    scroll_end_x = WidthNworld - LargeurJumelle / 2 - 4;
    scroll_end_y = HeightNworld - HauteurJumelle / 2 - 4;
}

/* Local meanings: docs/semantics/jumelle.json, function:ChangeDeltaZoomAmpJumelle. */
void ChangeDeltaZoomAmpJumelle(s32 delta_amplitude) {
    if ((-RayonJumelle * JumAmpDefMul + JumAmpDefPlus != JumelleZoomAmp ||
         ((ModeAutoJumelle & 2) && JumelleZoomAmp != ModeAutoJumelleZoomAmp)) && JumelleEffetAutorise) {
        s32 amplitude = delta_amplitude + JumelleZoomAmp;
        s32 bound = 26 * -RayonJumelle + 32150;
        JumelleZoomAmp = max32(0, min32(bound, amplitude));
        JumelleZoomActif = 1;
        ParamZoomChange = 1;
        ChangeJumelleVariable();
    } else {
        if (JumelleZoomAmp != 0 && JumelleEffetAutorise) {
            JumelleZoomActif = 1;
            ParamZoomChange = 0;
        } else {
            JumelleZoomActif = 0;
            ParamZoomChange = 0;
        }
    }
}

void PrepareJumelleZoom(void) {
    s32 *right;
    u32 dy;
    s32 *left;
    u32 y;
    u32 distance;
    u32 factor;
    u32 dx;
    s32 row;
    s32 margin;
    s32 scale;
    u32 x;
    s32 *grid;
    u32 mirror_x;

    scale = 0x200000 / (RayonJumelle * RayonJumelle);
    grid = JumelleZoomDef;
    margin = (3 * (64 - RayonJumelle)) >> 2;
    left = grid + margin + 14400;
    right = grid + 223 - margin + 14272;
    if (JumelleEffetAutorise) {
        ParamZoomChange = 0;
        memset(grid, 0, 29025 * sizeof(s32));
        for (row = 0, y = 0; y <= RayonJumelle; y++, row += 224) {
            for (x = 0; x < LargeurJumelle - RayonJumelle; x++) {
                {
                    s32 distance_x = DistPointX[x];
                    distance = (distance_x + DistPointY[y]) * scale;
                }
                if (distance < 0x500000) {
                    factor = ((u32)JumelleZoomAmp * ExpPoint[distance >> 10]) >> 16;
                    dx = (x * factor + 0x8000) >> 16;
                    dy = 320 * ((y * factor + 0x8000) >> 16);
                    if (x) {
                        *(left - row + x) = *(left - row + x) + (dy - dx);
                        *(right + row - x) += dx - dy;
                    }
                    if (y) {
                        *(left + row + x) += -dx - dy;
                        *(right - row - x) += dx + dy;
                    }
                    if (x <= RayonJumelle) {
                        if (y) {
                            *(left - row - x) += dx + dy;
                            *(right + row + x) += -dx - dy;
                        }
                        mirror_x = x;
                        if (mirror_x) {
                            *(left + row - mirror_x) += dx - dy;
                            *(right - row + mirror_x) += dy - dx;
                        }
                    }
                }
            }
        }
    }
}


void RecaleRayPosInJumelle(void) {
    /* Local widths (s16) and branch order follow the DOS computation (semir-guided, Experiment C 2026-10-24). */
    if (scroll_y == -1) {
        s16 v13 = ((3 * HauteurJumelle) >> 2) - ray.offset_by;
        if (v_scroll_speed != 255 || decalage_en_cours != 0) {
            s16 v14 = ray.screen_y - v13;
            v_scroll_speed = ashr16(v14, 2);
            if (Abs((s32)ray.speed_y) <= Abs((s32)v_scroll_speed)) {
                s16 v16 = max32(3, Abs((s32)ray.speed_y));
                if (v_scroll_speed > 0) {
                    v_scroll_speed = min32(v_scroll_speed, v16);
                } else if (v_scroll_speed < 0) {
                    v_scroll_speed = max32(v_scroll_speed, -v16);
                } else if (v14 > 0) {
                    v_scroll_speed = 1;
                } else if (v14 < 0) {
                    v_scroll_speed = -1;
                }
            }
        } else if (ray.main_etat != 1) {
            if (ray.screen_y < v13 + 48)
                v_scroll_speed = -4;
            else
                v_scroll_speed = 0;
        }
    }

    if (scroll_x == -1) {
        s16 min_x = (3 * LargeurJumelle) / 8 - ray.offset_bx;
        s16 max_x = (5 * LargeurJumelle) / 8 - ray.offset_bx;

        if (decalage_en_cours > 0 || ray.speed_x > 0) {
            s16 unk_x_3 = ashr16(ray.screen_x - min_x, 2);
            if (dhspeed > unk_x_3) {
                dhspeed--;
            } else if (dhspeed < unk_x_3) {
                dhspeed++;
            }
        } else if (decalage_en_cours < 0 || ray.speed_x < 0) {
            s16 unk_x_3 = ashr16(ray.screen_x - max_x, 2);
            if (dhspeed < unk_x_3) {
                dhspeed++;
            } else if (dhspeed > unk_x_3) {
                dhspeed--;
            }
        } else {
            if (ray.flags.flip_x) {
                s16 unk_x_3 = ashr16(ray.screen_x - min_x, 2);
                if (dhspeed > unk_x_3) {
                    dhspeed--;
                } else if (dhspeed < unk_x_3) {
                    dhspeed++;
                }
            } else if (!ray.flags.flip_x) {
                s16 unk_x_3 = ashr16(ray.screen_x - max_x, 2);
                if (dhspeed < unk_x_3) {
                    dhspeed++;
                } else if (dhspeed > unk_x_3) {
                    dhspeed--;
                }
            }
        }

        if (Abs((s32)dhspeed) > 4) {
            dhspeed = (dhspeed > 0) ? 4 : -4;
        }
        h_scroll_speed += ashr16(dhspeed, 2);

        if ((max_x > ray.screen_x && ray.speed_x < 0) || (min_x < ray.screen_x && ray.speed_x > 0)) {
            h_scroll_speed += ray.speed_x;
        }

    }
}


void DisplayJumellesFondNormal(void) {
    s32 width = LargeurJumelle;
    s32 height = HauteurJumelle;
    width += 2;
    height += 2;
    sprite_clipping(0, width, 0, height);
    DisplayAnyPictureNormal(PLAN2BIT, EffetBufferNormal, xmap - LargeurJumelle/2, ymap - HauteurJumelle/2, 0, 0, WidthNworld, width, height);
}


void DoScrollInWorldMap(s16 h_speed, s16 v_speed) {
    s32 delta_pos_x;
    s32 delta_pos_y;
    u8 need_scroll_ymap;
    u8 need_scroll_xmap;
    need_scroll_xmap = 1;
    need_scroll_ymap = 1;
    delta_pos_x = 0;
    delta_pos_y = 0;
    if (ChangeJumelleSizeOK != 4) {
        if (ray.speed_x == 0 && ray.speed_y == 0) {
            PositionJumelleDemandeX = SCREEN_WIDTH / 2;
            PositionJumelleDemandeY = SCREEN_HEIGHT / 2;
            delta_pos_x = 16;
            delta_pos_x *= PositionJumelleDemandeX - JumellePosX;
            ChangeDeltaPosXJumelleWithoutLimit(delta_pos_x);
            delta_pos_y = 16 * (SCREEN_HEIGHT / 2 - JumellePosY);
            ChangeDeltaPosYJumelleWithoutLimit(delta_pos_y);
        } else {
            if (ray.offset_bx + ray.x > scroll_start_x && ray.offset_bx + ray.x < scroll_end_x) {
                delta_pos_x = 16 * (ray.offset_bx + ray.screen_x - LargeurJumelle / 2);
                if (ChangeDeltaPosXJumelleWithLimit(delta_pos_x)) {
                    need_scroll_xmap = 0;
                }
            } else {
                delta_pos_x = 16 * ((SCREEN_WIDTH / 2) - JumellePosX);
                ChangeDeltaPosXJumelleWithoutLimit(delta_pos_x);
            }

            {
                s32 anchor_y = ray.y + ray.offset_by;
                if (anchor_y > scroll_start_y && anchor_y < scroll_end_y) {
                    delta_pos_y = 16 * (ray.screen_y + ray.offset_by - ((3 * HauteurJumelle) >> 2));
                    if (ChangeDeltaPosYJumelleWithLimit(delta_pos_y)) {
                        need_scroll_ymap = 0;
                    }
                } else {
                    delta_pos_y = 16 * (SCREEN_HEIGHT / 2 - JumellePosY);
                    ChangeDeltaPosYJumelleWithoutLimit(delta_pos_y);
                }
            }
        }

        if (need_scroll_xmap) {
            xmap += max32(-1, min32(1, h_speed));
        }
        if (need_scroll_ymap) {
            ymap += max32(-1, min32(1, v_speed));
        }

        if (xmap < scroll_start_x) {
            xmap = scroll_start_x;
            dhspeed = 0;
            h_speed = 0;
        } else if (xmap > scroll_end_x) {
            xmap = scroll_end_x;
            dhspeed = 0;
            h_speed = 0;
        }

        if (ymap < scroll_start_y) {
            ymap = scroll_start_y;
            dvspeed = 0;
            v_speed = 0;
        } else if (ymap > scroll_end_y) {
            ymap = scroll_end_y;
            dvspeed = 0;
            v_speed = 0;
        }
    }

    CalcObjPosInWorldMap(&ray);

    if (v_speed == 0) {
        ChangeJumelleSizeOK &= ~1;
    }

    if (h_speed == 0) {
        ChangeJumelleSizeOK &= ~2;
    }

    if (delta_pos_x == 0 && delta_pos_y == 0 && ray.speed_y == 0 && ray.speed_x == 0 && !(ChangeJumelleSizeOK & 0xfb)) {
        if (RayonJumelle < 64 && !ModeAutoJumelle) {
            ChangeDeltaSizeJumelle(1);
        }

        if ((u32)(JumAmpDefPlus + JumAmpDefMul * -RayonJumelle) < (u32)JumelleZoomAmp && !ModeAutoJumelle) {
            ChangeDeltaZoomAmpJumelle(-300);
        } else if ((u32)(JumAmpDefPlus + JumAmpDefMul * -RayonJumelle) > (u32)JumelleZoomAmp && !ModeAutoJumelle) {
            ChangeDeltaZoomAmpJumelle(300);
        }

        if (JumAmpDefPlus + JumAmpDefMul * -RayonJumelle == JumelleZoomAmp && RayonJumelle == 64 && ChangeJumelleSizeOK == 0) {
            CompteurJumelle = 0;
            ModeAutoJumelle = 0;
            ChangeJumelleSizeOK = 4;
        }

    } else if (ray.speed_x != 0 || ray.speed_y != 0) {
        ChangeJumelleSizeOK &= ~4;
    }

    if (ChangeJumelleSizeOK == 4) {
        ++CompteurJumelle;
        if (CompteurJumelle == 1830) {
            ModeAutoRayonJumelle = 25;
            ModeAutoJumelle |= ChangeJumelleSizeOK;
        } else if (CompteurJumelle == 1800) {
            ModeAutoJumelle |= 2;
            ModeAutoJumelleZoomAmp = 26 * -RayonJumelle + 32150;
        } else if (ModeAutoJumelle != 0) {
            if (!(ModeAutoJumelle & 1) && RayonJumelle == 25) {
                if (26 * -RayonJumelle + 32150 == JumelleZoomAmp) {
                    ModeAutoJumelle |= 1;
                    /* DOS +0x45f and +0x55b use the radius-adjusted edges for both random spans. */
                    ModeAutoPosXJumelle = RayonJumelle / 3 + myRand(SCREEN_WIDTH + RayonJumelle / 3 - RayonJumelle / 3);
                    ModeAutoPosYJumelle = RayonJumelle / 3 + myRand(SCREEN_HEIGHT + RayonJumelle / 3 - RayonJumelle / 3);
                    PositionJumelleDemandeX = ModeAutoPosXJumelle;
                    PositionJumelleDemandeY = ModeAutoPosYJumelle;
                    Xmap16 = 16 * xmap;
                    Ymap16 = 16 * ymap;
                    PositionJumelleX16 = 16;
                    PositionJumelleX16 *= JumellePosX;
                    PositionJumelleY16 = 16 * JumellePosY;
                }
            }
        }

        if (ModeAutoJumelle & 1) {
            CalculVitesseJumelle();
            ChangeDeltaPosXJumelleWithoutLimit(XSpeedJumelle);
            ChangeDeltaPosYJumelleWithoutLimit(YSpeedJumelle);
            if (JumellePosX == ModeAutoPosXJumelle && JumellePosY == ModeAutoPosYJumelle) {
                ModeAutoPosXJumelle = RayonJumelle / 3 + myRand(SCREEN_WIDTH + RayonJumelle / 3 - RayonJumelle / 3);
                ModeAutoPosYJumelle = RayonJumelle / 3 + myRand(SCREEN_HEIGHT + RayonJumelle / 3 - RayonJumelle / 3);
                PositionJumelleDemandeX = ModeAutoPosXJumelle;
                PositionJumelleDemandeY = ModeAutoPosYJumelle;
            }
        }

        if (ModeAutoJumelle & 2) {
            if ((u32)JumelleZoomAmp < (u32)ModeAutoJumelleZoomAmp) {
                ChangeDeltaZoomAmpJumelle(300);
                if ((u32)JumelleZoomAmp > (u32)ModeAutoJumelleZoomAmp) {
                    JumelleZoomAmp = ModeAutoJumelleZoomAmp;
                }
            } else if ((u32)JumelleZoomAmp > (u32)ModeAutoJumelleZoomAmp) {
                ChangeDeltaZoomAmpJumelle(-300);
                if ((u32)JumelleZoomAmp < (u32)ModeAutoJumelleZoomAmp) {
                    JumelleZoomAmp = ModeAutoJumelleZoomAmp;
                }
            }
        }

        if (ModeAutoJumelle & 4) {
            if ((u32)RayonJumelle < (u32)ModeAutoRayonJumelle) {
                ChangeDeltaSizeJumelle(1);
                ModeAutoJumelleZoomAmp = 26 * -RayonJumelle + 32150;
            } else if ((u32)RayonJumelle > (u32)ModeAutoRayonJumelle) {
                ChangeDeltaSizeJumelle(-1);
                ModeAutoJumelleZoomAmp = 26 * -RayonJumelle + 32150;
            }
        }
    }
}


void CalcObjPosInWorldMap(obj_t* obj) {
    obj->screen_x = obj->x - xmap + 8 + JumellePosX - JumelleXMin;
    obj->screen_y = obj->y - ymap + JumellePosY - JumelleYMin;
}

void MoveRayInWorldMap(void) {
    h_scroll_speed = 0;
    v_scroll_speed = 0;
    ray.x += ray.speed_x;
    decalage_en_cours = ray.speed_x;
    ray.y += ray.speed_y;
}
