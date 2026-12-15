/* Candidate for obj1:34580..34d90. The DOS switch table at 34580 belongs to the
 * first function; these are PC-only screen-wipe helpers (INVENTED names). */
#include "effect_types.h"
#include "inline_helpers.h"

extern effect_rows_t *dword_E0D14;
extern u8 *EffetBufferNormal;
extern void *sub_6FBB4(u32 size);
extern void JumelleFreeArray(void **p);

#define current_rows() (dword_E0D14)

void effect_prepare_rows(u8 mode, s16 direction)
{
    effect_rows_t *state = current_rows();
    effect_span_t *span = state->entries;
    s16 amount;
    u8 i;

    state->position = 0;
    if (direction >= 0)
        amount = max32(1, direction);
    else
        amount = -max32(1, -direction);
    state->direction = amount;
    state->mode = min32(max32(1, mode), 12);
    for (i = 0; i < state->count; ++i, ++span) {
        span->width = 0;
        span->destination_y = i;
        span->destination_x = span->source_x = span->source_y = span->width;
    }
    switch (state->mode) {
    case 3:
    case 7:
    case 11:
        state->position_limit = 320;
        break;
    case 12:
        state->position_limit = 320;
        state->direction = -state->direction;
        break;
    case 9:
        state->position_limit = 100;
        break;
    case 1: case 2: case 4: case 5: case 6: case 8: case 10:
    default:
        state->position_limit = 200;
        break;
    }
}

void effect_cleanup_34688(void)
{
    effect_rows_t *state = current_rows();
    if (state == 0) return;
    if (state->entries != 0)
        JumelleFreeArray((void **)&state->entries);
    if (dword_E0D14 != 0)
        JumelleFreeArray((void **)&dword_E0D14);
}

u8 effect_helper_346b4(u8 mode, s16 direction, u8 *screen, void *destination)
{
    effect_rows_t *state;
    u8 okay = 0;

    if (screen != 0 && destination != 0) {
        dword_E0D14 = (effect_rows_t *)sub_6FBB4(sizeof(effect_rows_t));
        state = current_rows();
        if (state != 0) {
            state->count = 200;
            copy(screen, EffetBufferNormal, 0xfa00);
            state->screen = EffetBufferNormal;
            state->destination = (u8 *)destination;
            screen = (u8 *)sub_6FBB4(state->count * sizeof(effect_span_t));
            state->entries = (effect_span_t *)screen;
            if (state->entries != 0)
                okay = 1;
        }
    }
    if (okay != 0)
        effect_prepare_rows(mode, direction);
    else
        effect_cleanup_34688();
    return okay;
}

void effect_helper_34760(void)
{
  effect_span_t *span;
  effect_rows_t *state;
  s32 index;
  state = dword_E0D14;
  index = 0;
  span = state->entries;
  for (; index < state->count; ++index, ++span)
  {
    s32 width = span->width;
    s32 destination_y = span->destination_y;
    s32 source_y = span->source_y;
    if (width > 0 && source_y >= 0 && source_y < 200 && destination_y >= 0 && destination_y < 200)
    {
      s32 source_x = span->source_x;
      if (source_x < 0)
      {
        width += source_x;
        source_x = 0;
      }
      if ((source_x + width) > 320)
      {
        width = 320 - source_x;
      }
      if (width > 0)
      {
        s32 destination_x = span->destination_x;
        if (destination_x < 0)
        {
          width += destination_x;
          destination_x = 0;
        }
        if ((destination_x + width) > 320)
        {
          width = 320 - destination_x;
        }
        if (width > 0)
        {
          u8 *source = state->screen + add_row320(source_x, source_y);
          u8 *destination = state->destination + add_row320(destination_x, destination_y);
          copy(source, destination, width);
        }
      }
    }
  }

}

u16 effect_helper_348a4(void)
{
    effect_rows_t *state = current_rows();
    effect_span_t *span = state->entries;
    /* Modes 9 to 11 reuse the offset variables as paired row indices. */
    s16 row_shift;
    s16 dst_shift;
    s16 row_offset;
    s16 src_shift;
    s16 distance;
    s16 offset;
    s16 i;

    if (state->direction >= 0) distance = state->position_limit - state->position;
    else distance = state->position;
    switch (state->mode) {
    case 1: case 2: case 3: case 4: case 5: case 6: case 7: case 8:
        {
            if (state->mode == 1 || state->mode == 2 || state->mode == 8)
                row_shift = distance;
            else row_shift = 0;
            if (state->mode == 5 || state->mode == 4 || state->mode == 6)
                row_shift = -distance;
            row_offset = row_shift;
            if (state->mode == 3 || state->mode == 2 || state->mode == 4)
                dst_shift = distance;
            else dst_shift = 0;
            if (state->mode == 7 || state->mode == 8 || state->mode == 6)
                src_shift = distance;
            else src_shift = 0;
            offset = src_shift;
            if (state->mode == 1 || state->mode == 5) distance = 0;
            else distance = -distance;
            distance += 320;
            span = state->entries;
            for (i = 0; i < 200; ++span, ++i) {
                span->destination_x = dst_shift;
                span->destination_y = i;
                span->source_x = offset;
                span->width = distance;
                span->source_y = i + row_offset;
            }
        }
        break;
    case 10:
        {
            for (i = 0; i < 200; i += 2) {
                dst_shift = i + 1;
                span[i].destination_x = span[dst_shift].destination_x =
                    span[i].source_x = span[dst_shift].source_x = 0;
                span[i].destination_y = i;
                span[dst_shift].destination_y = dst_shift;
                span[i].source_y = i + distance;
                span[dst_shift].source_y = -distance + i;
                span[i].width = span[dst_shift].width = 320;
            }
        }
        break;
    case 11:
        {
            for (i = 0; i < 200; i += 2) {
                row_shift = i + 1;
                span[i].destination_x = span[row_shift].source_x = 0;
                span[i].destination_y = span[i].source_y = i;
                span[i].source_x = span[row_shift].destination_x = distance;
                span[i].width = span[row_shift].width = 320 - distance;
                span[row_shift].destination_y = span[row_shift].source_y = row_shift;
            }
        }
        break;
    case 9:
        span = state->entries;
        for (i = 0; i < 200; ++i) (span++)->width = 0;
        span = state->entries;
        {
            for (row_offset = 199, i = 0; i < 100 - distance; --row_offset, ++i) {
                span[i].destination_x = span[i].source_x = span[i].source_y =
                    span[row_offset].destination_x = span[row_offset].source_x = i + distance;
                span[i].destination_y = i;
                span[row_offset].destination_y = row_offset;
                span[row_offset].source_y = 199 - (i + distance);
                span[i].width = span[row_offset].width = 320 - 2 * (i + distance);
            }
        }
        effect_helper_34760();
        {
            for (row_offset = 199, i = 0; i < 100; --row_offset, ++i) {
                offset = i - distance;
                span[i].destination_x = span[row_offset].destination_x = 0;
                span[i].source_x = span[row_offset].source_x = distance;
                span[i].destination_y = span[i].source_y = i;
                span[i].width = span[row_offset].width = offset;
                span[row_offset].destination_y = span[row_offset].source_y = row_offset;
            }
        }
        effect_helper_34760();
        {
            for (i = 0, dst_shift = 199; i < 100; --dst_shift, ++i) {
                src_shift = i - distance;
                span[i].destination_x = span[dst_shift].destination_x = 320 - src_shift;
                span[i].destination_y = span[i].source_y = i;
                span[dst_shift].destination_y = dst_shift;
                span[i].source_x = span[dst_shift].source_x = 320 - i;
                span[dst_shift].source_y = 200 - i;
                span[i].width = span[dst_shift].width = src_shift;
            }
        }
        break;
    case 12:
        {
            /* Here i is the top margin and offset is the scanline. */
            span = state->entries;
            i = (200 - distance) >> 1;
            src_shift = (320 - distance) >> 1;
            for (offset = 0; offset < 200; ++span, ++offset) {
                span->destination_y = span->source_y = offset;
                span->destination_x = span->source_x = src_shift;
                if (offset >= i && offset <= 200 - i) span->width = distance;
                else span->width = 0;
            }
        }
        break;
    default:
        span = state->entries;
        for (i = 0; i < state->count; ++span, ++i) {
            span->destination_x = span->source_x = 0;
            span->destination_y = span->source_y = i;
            span->width = 320;
        }
        break;
    }
    state->position += abs32_inline(state->direction);
    if (state->position > state->position_limit) state->position = 0;
    return state->position;
}
