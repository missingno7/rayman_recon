#include "inline_helpers.h"
/* box.c: DOS v1.21 object 1:13f30..1:14e90. Names RAYVERSE/ANDROID.
 * Worker g_box: nine STRICT functions; five remain NEAR.
 * Recovered source-shape evidence and negative results are in NOTES.md. */
#include "game.h"
#include "rtypes.h"
#include <conio.h>
#include <math.h>
#include <string.h>
/* CalcTab calls the software intrinsic register entries IF@DSQRT/IF@DSIN
 * (DOS 1:13f66 / 1:13f93), as declared by the historical <math.h>.
 * CalcTab stays NEAR by one byte: DOS multiplies by 3fbaf286bca1af28 (exact 1/9.5), a value stock Watcom 10.x
 * cannot emit from any literal or folded expression (docs/COMPILER.md "Double constants", BLOCKERS B17). */

#define SCREEN_WIDTH 320
#define SCREEN_HEIGHT 200
#define MODE_X 1

extern u8 *draw_buffer;
extern u8 *EffetBufferNormal;
extern u8 byte_DA43C[128 * 128];
/* Android p1: 42000 bytes; DOS InitFire 1:14491 has a 600-byte row stride. */
extern s16 p1[70][300];
extern rgb_palette_t rvb[3];
extern rgb_palette_t MenuPalette;
extern rgb_t PalPlasma[16];
extern rgb_t PalFire[16];
extern u8 plasma_palette_color_index;
extern u8 menuEtape;
extern u8 ModeVideoActuel;
extern u8 current_pal_id;
extern u8 dans_la_map_monde;
extern u8 OptionGame;
extern s16 word_95FA0;
extern s16 word_95FA2;
extern s16 word_95FA4;
extern s16 word_95FA6;
extern s16 word_95FA8;
extern s16 word_95FAA;
extern s16 word_95FAC;
extern s16 word_95FAE;
extern s16 word_95FB0;
extern s16 word_DE73E;
extern s16 word_DE740;
extern s16 word_DE742;
extern s16 word_DE744;
extern s16 word_DE746;
extern s16 word_DE748;
extern s16 word_DE74A;
extern s16 word_DE74C;

extern void DrawBlackBoxNormal(u8 *buffer, s32 x, s32 y, s32 height, s32 width);
#pragma aux DrawBlackBoxNormal parm [edi] [eax] [ebx] [ecx] [edx] modify []
extern void DrawBorderBoxNormal(u8 *buffer, s32 x, s32 y, s32 height, s32 width, s32 colors);
#pragma aux DrawBorderBoxNormal parm [edi] [esi] [ebx] [ecx] [edx] [eax] modify [eax ebx ecx edx]
extern s16 cosinus(s16 x);
extern s16 sinus(s16 x);
extern void MakeMyRand(int set_seed);
extern s16 myRand(s16 max);

#define BOX_SET_PALETTE(first,last) palette_output(first, last, &rvb[0])

void CalcTab(void)
{
    s16 j;
    for (j = 0; j < 128; ++j) {
        s16 i;
        for (i = 0; i < 128; ++i) {
            byte_DA43C[128 * j + i] =
                (sin((u8)sqrt((64 - j) * (64 - j) + (64 - i) * (64 - i))
                     * (1.0 / 9.5)) + 1.0) * 40.0;
        }
    }
}

void InitPlasma(u8 need_set_palette)
{
    s16 i;
    if (menuEtape == 0)
        plasma_palette_color_index = 74;
    else
        plasma_palette_color_index = 112;
    for (i = 0; i < 16; ++i) {
        rvb[0].colors[plasma_palette_color_index + i].r = PalPlasma[i].b;
        rvb[0].colors[plasma_palette_color_index + i].g = PalPlasma[i].g;
        rvb[0].colors[plasma_palette_color_index + i].b = PalPlasma[i].r;
    }
    if (need_set_palette)
        BOX_SET_PALETTE(plasma_palette_color_index, plasma_palette_color_index + 15);
}

/* Local meanings: docs/semantics/box.json, function:Plasma. */
void Plasma(s16 x, s16 y, s16 width, s16 height,
            s16 phase_x0, s16 phase_y0, s16 phase_x1, s16 phase_y1, s16 phase_x2, s16 phase_y2, s16 phase_x3, s16 phase_y3, s16 phase_bias)
{
    union phases { u32 packed; u8 channel[4]; };
    u8 intensity;
    u8 *sum = &intensity;
    u16 j;
    u32 *yy_packed;
    u32 color;
    s16 columns;
    union phases xx;
    u8 *pos;
    union phases yy;
    u16 skip;
    u32 *xx_packed;

    yy.channel[0] = phase_y0; yy.channel[1] = phase_y1; yy.channel[2] = phase_y2; yy.channel[3] = phase_y3;
    xx_packed = &xx.packed;
    yy_packed = &yy.packed;
    pos = x + draw_buffer + SCREEN_WIDTH * y;
    skip = SCREEN_WIDTH;
    skip -= width;
    columns = width;
    for (j = 0; j < height; ++j) {
        u16 i;
        *yy_packed += 0x01010101;
        *yy_packed &= 0x7f7f7f7f;
        xx.channel[0] = phase_x0; xx.channel[1] = phase_x1; xx.channel[2] = phase_x2; xx.channel[3] = phase_x3;
        for (i = 0; i < columns; ++i) {
            *xx_packed += 0x01010101;
            *xx_packed &= 0x7f7f7f7f;
            *sum = phase_bias + byte_DA43C[yy.channel[0] * 128 + xx.channel[0]];
            *sum += byte_DA43C[xx.channel[1] + (yy.channel[1] << 7)];
            *sum += byte_DA43C[xx.channel[2] + (yy.channel[2] << 7)];
            *sum += byte_DA43C[xx.channel[3] + (yy.channel[3] << 7)];
            color = (*sum >> 4) + plasma_palette_color_index;
            *pos++ = color;
        }
        pos += skip;
    }
}

/* Local meanings: docs/semantics/box.json, function:PlasmaBox. */
void PlasmaBox(s16 x, s16 y, s16 width, s16 height, u8 advance_phases)
{
    if (advance_phases != 0) {
        word_95FA0 += 1;
        word_95FA2 -= 2;
        word_95FA4 += 1;
        word_95FA6 -= 2;
        word_95FA8 += 3;
        word_95FAA -= 2;
        word_95FAC += 1;
        word_95FAE -= 3;
        word_95FB0 += 5;
        word_DE748 = (sinus(word_95FA0) + 32) >> 4;
        word_DE746 = (cosinus(word_95FA2) + 32) >> 4;
        word_DE74C = (cosinus(word_95FA4) + 32) >> 4;
        word_DE74A = (sinus(word_95FA6) + 32) >> 4;
        word_DE744 = (cosinus(word_95FA8) + 32) >> 4;
        word_DE742 = (sinus(word_95FAA) + 32) >> 4;
        word_DE740 = (cosinus(word_95FAC) + 32) >> 4;
        word_DE73E = (sinus(word_95FAE) + 32) >> 4;
    }
    x -= 3;
    y -= 3;
    width += 6;
    height += 6;
    if (x < 0) {
        width += x;
        x = 0;
    } else if (x + width > SCREEN_WIDTH) {
        width = SCREEN_WIDTH - x;
    }
    if (y < 0) {
        y = 0;
        height += x;
    } else if (y + height > SCREEN_WIDTH) {
        height = SCREEN_HEIGHT - y;
    }
    Plasma(x, y, width, height, word_DE74C, word_DE74A, word_DE748, word_DE746,
           word_DE744, word_DE742, word_DE740, word_DE73E, word_95FB0);
}

void InitFire(void)
{
    /* Reuse i for the palette and row loops: DOS 1:1448e..144af. */
    s16 i, j;

    MakeMyRand(1);
    if (menuEtape == 0)
        plasma_palette_color_index = 74;
    else
        plasma_palette_color_index = 112;
    for (i = 0; i < 16; ++i) {
        rvb[0].colors[plasma_palette_color_index + i].r = PalFire[i].r >> 2;
        rvb[0].colors[plasma_palette_color_index + i].g = PalFire[i].b >> 2;
        rvb[0].colors[plasma_palette_color_index + i].b = PalFire[i].g >> 2;
    }
    BOX_SET_PALETTE(plasma_palette_color_index, plasma_palette_color_index + 15);
    for (i = 0; i < 70; ++i) {
        for (j = 0; j < 300; ++j)
            p1[i][j] = plasma_palette_color_index;
    }
}

void Fire(s16 x, s16 y, s16 width, s16 height)
{
    /* COMPILER_STEERED: narrow each completed average before its store.
     * Four s16 terms fit s32; the negated boundary test preserves the DOS branch order.
     * The local name result is INVENTED. */
    u8 *pos = (u8 *)((u32)draw_buffer + x + SCREEN_WIDTH * y);
    s16 color = plasma_palette_color_index;
    s16 i;
    s16 column;
    MakeMyRand(0);
    for (column = 0; column < width; ++column) {
        if (myRand(10) < 5)
            color = 15 * myRand(1) + plasma_palette_color_index;
        p1[height][column] = color;
        p1[height + 1][column] = color;
    }
    for (i = 1; i < height + 2; ++i) {
        s16 j;
        for (j = 0; j < width; ++j) {
            /* DOS 1:145be and 1:14684 accumulate into the second load. */
            if (j == 0) {
                s16 result = (p1[i][j] + p1[i - 1][width - 1] + p1[i][j + 1] + p1[i + 1][j]) >> 2;
                p1[i - 1][j] = result;
            } else if (!(j != width - 1)) {
                s16 result = (p1[i][j - 1] + p1[i][j] + p1[i + 1][0] + p1[i + 1][j]) >> 2;
                p1[i - 1][j] = result;
            } else {
                s16 result = (p1[i][j] + p1[i][j - 1] + p1[i][j + 1] + p1[i + 1][j]) >> 2;
                p1[i - 1][j] = result;
            }
        }
    }
    /* DOS 1:146f7 reads the low byte of each little-endian s16. */
    for (i = 0; i < height; ++i) {
        s16 j;
        for (j = 0; j < width; ++j) {
            s32 line_offset = i * sizeof(p1[0]);
            s32 pixel = j;
            u8 shade = ((const u8 *)&p1)[pixel * sizeof(p1[0][0]) + line_offset];
            *pos++ = shade;
        }
        pos += SCREEN_WIDTH - width;
    }
}

void FireBox(s16 x, s16 y, s16 width, s16 height)
{
    x -= 3;
    y -= 3;
    width += 6;
    height += 6;
    if (x < 0) {
        width += x;
        x = 0;
    } else if (x + width > SCREEN_WIDTH) {
        width = SCREEN_WIDTH - x;
    }
    if (y < 0) {
        y = 0;
        height += x;
    } else if (y + height > SCREEN_WIDTH) {
        height = SCREEN_HEIGHT - y;
    }
    Fire(x, y, width, height);
}

void InitMenuPalette(void)
{
    s16 i;
    for (i = 0; i < 80; ++i) {
        MenuPalette.colors[i].r = rvb[current_pal_id].colors[i].r;
        MenuPalette.colors[i].g = rvb[current_pal_id].colors[i].g;
        MenuPalette.colors[i].b = rvb[current_pal_id].colors[i].b;
    }
    for (i = 70; i < 102; ++i) {
        MenuPalette.colors[i].r = 10 - i * 2;
        MenuPalette.colors[i].g = i * 2 - 140;
        MenuPalette.colors[i].b = 0;
    }
    for (i = 102; i < 112; ++i) {
        MenuPalette.colors[i].r = rvb[current_pal_id].colors[i].r;
        MenuPalette.colors[i].g = rvb[current_pal_id].colors[i].g;
        MenuPalette.colors[i].b = rvb[current_pal_id].colors[i].b;
    }
    for (i = 112; i < 128; ++i) {
        MenuPalette.colors[i].r = PalPlasma[i - 112].b;
        MenuPalette.colors[i].g = PalPlasma[i - 112].g;
        MenuPalette.colors[i].b = PalPlasma[i - 112].r;
    }
    for (i = 128; i < 192; ++i) {
        MenuPalette.colors[i].r = i - 128;
        MenuPalette.colors[i].g = i - 128;
        MenuPalette.colors[i].b = i - 128;
    }
    for (i = 192; i < 256; ++i) {
        MenuPalette.colors[i].r = 0;
        MenuPalette.colors[i].g = 0;
        {
            u8 c = i - 192 > 3 ? i - 192 : 3;
            MenuPalette.colors[i].b = c;
        }
    }
    if (dans_la_map_monde) {
        MenuPalette.colors[32].r = 16;
        MenuPalette.colors[32].g = 14;
        MenuPalette.colors[32].b = 13;
        MenuPalette.colors[38].r = 49;
        MenuPalette.colors[38].g = 47;
        MenuPalette.colors[38].b = 45;
    }
}

void CaptureVideo(u8 *source_buf, u8 grayscale)
{
    u16 plane;
    u8 *source_pos;
    u16 i;
    u8 *dest_pos;
    if (ModeVideoActuel == MODE_X) {
        union { u16 word; u8 bytes[2]; } reg;
        for (plane = 0; plane < 4; ++plane) {
            source_pos = source_buf;
            {
                u16 plane_index = (u8)plane;
                reg.bytes[1] = plane_index;
            }
            dest_pos = plane + EffetBufferNormal;
            {
                u8 *register_bytes = reg.bytes;
                register_bytes[0] = 4;
            }
            outpw(0x3ce, reg.word);
            i = 0;
            do {
                u8 c = *source_pos;
                if (grayscale) {
                    s16 sum = rvb[current_pal_id].colors[c].r;
                    sum += rvb[current_pal_id].colors[c].g;
                    {
                        s32 blue = rvb[current_pal_id].colors[c].b;
                        sum += blue;
                    }
                    c = sum / 3 + 128;
                }
                *dest_pos = c;
                ++source_pos;
                dest_pos += 4;
            } while (++i < 16000);
        }
    } else {
        source_pos = source_buf;
        dest_pos = EffetBufferNormal;
        if (grayscale) {
            for (i = 0; i < 0xfa00; ++i) {
                u8 c = *source_pos++;
                *dest_pos++ = (rvb[current_pal_id].colors[c].g + rvb[current_pal_id].colors[c].b + rvb[current_pal_id].colors[c].r) / 3 + 128;
            }
        } else {
            memcpy(dest_pos, source_pos, 0xfa00);
        }
    }
}

void CadreTrans(s16 x, s16 y, s16 w, s16 h)
{
    u32 *pos;
    s16 skip;
    s16 j;
    s16 old_w;
    x += 4 - (x & 3);
    w += 4 - (w & 3);
    skip = (320 - w) >> 2;
    /* Integer address arithmetic: DOS 1:14ad9..14b0d. */
    pos = (u32 *)((u32)draw_buffer + x + SCREEN_WIDTH * y);
    old_w = w;
    w >>= 2;
    for (j = 0; j < h; ++j) {
        s16 i;
        for (i = 0; i < w; ++i) {
            if (*pos)
                *pos += 0x40404040;
            else
                *pos = 0xc8c8c8c8;
            ++pos;
        }
        pos += skip;
    }
    DrawBorderBoxNormal(draw_buffer, x, y, h, old_w, 0x2026);
}

/* Local meanings: docs/semantics/box.json, function:DrawBlackBorderBox. */
void DrawBlackBorderBox(s16 x, s16 y, s16 width, s16 height, u8 border_color_order)
{
    s16 colors;
    if (border_color_order)
        colors = 0x2026;
    else
        colors = 0x2620;
    DrawBlackBoxNormal(draw_buffer, x, y, height, width);
    DrawBorderBoxNormal(draw_buffer, x, y, height, width, colors);
}

void InitGauge(void)
{
    if (menuEtape != 0 && OptionGame == 0) {
        u8 i = 0;
        u8 r = 63;
        for (; i < 32; ++i) {
            u8 g = i + i;
            rvb[current_pal_id].colors[70 + i].r = r;
            rvb[current_pal_id].colors[70 + i].g = g;
            rvb[current_pal_id].colors[70 + i].b = 0;
            r -= 2;
        }
    }
}

void gauge(s16 x, s16 y, s16 width, s16 height, s16 min_value, s16 max_value, s16 value)
{
    u8 *pos = draw_buffer;
    u8 row;
    u8 color;
    s16 step;
    u8 col;
    u8 run;
    s16 fill;
    s32 slider_height;
    s32 box_height;
    s32 left;
    s32 slider_width;
    u8 *screen;
    s32 top;
    s32 box_width;
    pos += x;
    ++pos;
    pos += SCREEN_WIDTH * (y + 1);
    /* DOS 1:14c97..14ca9 merges the two subtractions after a three-way clamp. */
    if (value > max_value) value = max_value;
    else if (value < min_value) {
        value = 0;
        goto clamped;
    }
    value -= min_value;
clamped:
    step = max32(width >> 3, 8);
    fill = width - step - 3;
    fill = value * fill / (max_value - min_value) + (x + 1);
    box_width = width;
    screen = draw_buffer;
    box_height = height;
    DrawBorderBoxNormal(screen, x, y, box_height, box_width, 0x2026);
    for (row = 0, color = 0; row < height - 2; ++row) {
        for (col = 0, run = 0; col < width - 2; ++col, ++pos, ++run) {
            *pos = 70 + color;
            if (run > ((width - 2) >> 5)) {
                run = 0;
                ++color;
            }
        }
        pos += SCREEN_WIDTH - width + 2;
        color = 0;
    }
    left = fill;
    slider_height = height - 3;
    top = y + 1;
    slider_width = step;
    DrawBlackBoxNormal(draw_buffer, left, top, slider_height, slider_width);
    DrawBorderBoxNormal(draw_buffer, left, top, slider_height, slider_width, 0x0308);
}

void ClearBorder(s16 lim_H1, s16 lim_H2, s16 lim_W1, s16 lim_W2)
{
    /* Integer screen addresses: DOS 1:14ddf..14e3d. */
    u8 *pos = (u8 *)((u32)draw_buffer + lim_H1 * SCREEN_WIDTH);
    s16 y;
    s32 bottom_count;
    u8 *bottom;
    memset(draw_buffer, 0, lim_H1 * SCREEN_WIDTH);
    /* DOS 1:14e0b..14e3d computes the bottom count and a separate pointer. */
    bottom_count = (SCREEN_HEIGHT - lim_H2) * SCREEN_WIDTH;
    bottom = (u8 *)((u32)draw_buffer + lim_H2 * SCREEN_WIDTH);
    memset(bottom, 0, bottom_count);
    for (y = lim_H1; y < lim_H2; ++y) {
        s16 x;
        for (x = 0; x < lim_W1; ++x)
            *pos++ = 0;
        pos += lim_W2 - lim_W1;
        for (x = lim_W2; x < SCREEN_WIDTH; ++x)
            *pos++ = 0;
    }
}
