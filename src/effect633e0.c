#include "inline_helpers.h"
/* DOS v1.21 1:633e0..1:63b80, partial worker candidate.
 * Public/state/field names are INVENTED and retain the canonical bindings.
 * DOS evidence and rejected hypotheses: NOTES.md. No shared headers changed.
 */
#include <string.h>
#include <math.h>
#define MIN(a,b) ((a) < (b) ? (a) : (b))
#define ABS(x) ((x) < 0 ? -(x) : (x))
#include "rtypes.h"

typedef struct effect_column_state {
    s16 pos_x;
    s16 delta;
    s32 field_04;
    s32 field_08;
    s32 field_0c;
    s32 field_10;
    s32 field_14;
    u8 mode;
    u8 initialized;
    u16 field_1a;
    u16 width;
    u16 span;
    u16 period1;
    u16 period2;
    s32 *table;
    u8 *source;
    u8 *destination;
} effect_column_state_t;

extern effect_column_state_t *effect_state_55760;
extern u8 *EffetBufferNormal;
extern void *sub_6FBB4(s32 size);
extern void JumelleFreeArray(void **array);
/* 1:75b4a implements acos; retain the existing INVENTED binding name. */
extern double effect_math_curve(double value);

/* effect_state_t -> effect_column_state_t. See docs/semantics/effect633e0.json. */
void effect_update_table_633e0(s16 amount)
{
    effect_column_state_t *state;
    s32 width;
    s16 y;

    state = effect_state_55760;
    state->pos_x = 0;
    /* DOS 1:633fa..6341a: shared max helper; keep the short step in amount. */
    if (amount >= 0) {
        amount = max32(1, amount);
        amount = -amount;
    } else {
        amount = max32(1, -(s32)amount);
    }
    state->delta = amount;
    state->mode = state->delta > 0 ? 0 : 3;
    state->initialized = 0;

    for (y = -state->width; y < state->width; y++) {
        double scale;
        width = state->width;
        scale = (double)width;
        state->table[width + y] = (s32)(effect_math_curve((double)y / scale) * scale);
    }
}

/* effect_state_t -> effect_column_state_t. See docs/semantics/effect633e0.json. */
void effect_cleanup_634c4(void)
{
    effect_column_state_t *state = effect_state_55760;
    if (state != 0) {
        if (state->table != 0)
            JumelleFreeArray((void **)&state->table);
        if (effect_state_55760 != 0)
            JumelleFreeArray((void **)&effect_state_55760);
    }
}

/* effect_state_t -> effect_column_state_t. See docs/semantics/effect633e0.json. */
u8 effect_helper_634f0(u16 width, s16 amount, u8 *source, u8 *destination)
{
    effect_column_state_t *state;
    u8 success;

    success = 0;
    if (source != 0 && destination != 0) {
        state = (effect_column_state_t *)sub_6FBB4(0x30);
        effect_state_55760 = state;
        if (state != 0) {
            state->width = max32(8, min32(width, 40));
            state->span = state->width * 2;
            state->period1 = (u16)((double)state->width * 3.14159265359);
            state->period2 = (u16)(3.14159265359 * (double)state->width * 0.5);
            copy(source, EffetBufferNormal, 64000);
            state->source = EffetBufferNormal;
            state->destination = destination;
            state->table = (s32 *)sub_6FBB4((u32)state->span * 4);
            if (state->table != 0)
                success = 1;
        }
    }

    if (success != 0)
        effect_update_table_633e0(amount);
    else
        effect_cleanup_634c4();
    return success;
}

/* effect_state_t -> effect_column_state_t. See docs/semantics/effect633e0.json. */
s16 effect_helper_63614(void)
{
    effect_column_state_t *state;

    state = effect_state_55760;
    switch (state->mode) {
    case 0:
        if (state->initialized == 0) {
            if (state->delta > 0) {
                state->field_04 = 319;
                state->field_14 = state->field_04;
                state->field_08 = 319 - state->period2;
            } else {
                state->field_08 = state->field_14;
                state->field_04 = 319;
            }
            state->initialized = 1;
        }
        state->field_0c = (s32)(sin((double)(state->field_04 - state->field_14) / (double)state->width) * (double)state->width);
        state->field_10 = state->field_14 - state->period2;
        break;
    case 1:
    {
        /* COMPILER_STEERED: comparison operand stays in the DOS stack slot;
         * later arithmetic uses a separate scalar to avoid redundant stores. */
        double difference[1];
        double quotient;
        if (state->initialized == 0) {
            if (state->delta > 0) {
                state->field_04 = state->field_14;
                state->field_08 = state->width;
            } else {
                state->field_08 = state->field_14;
                state->field_04 = 319 - state->period2;
            }
            state->initialized = 1;
        }
        difference[0] = (double)(state->field_04 - state->field_14);
        if (difference[0] <= (double)state->period1) {
            quotient = difference[0] / (double)state->width;
            quotient = cos(quotient);
            state->field_0c = (s32)(quotient * (double)state->width);
        } else {
            state->field_0c = -(s32)state->width;
        }
        state->field_10 = 319 - (state->field_04 - state->field_14);
        break;
    }
    case 2:
        if (state->initialized == 0) {
            if (state->delta > 0) {
                state->field_04 = state->field_14;
                state->field_08 = -(s32)state->width;
            } else {
                state->field_04 = (s32)state->width - 1;
                state->field_14 = -(s32)state->width;
                state->field_08 = state->field_14;
            }
            state->initialized = 1;
        }
        state->field_0c = -state->field_14;
        state->field_10 = state->field_14 + state->period2;
        break;
    }

    {
        s32 step = state->delta;
        if (step < 0)
            step = -step;
        state->pos_x = step + state->pos_x;
    }
    if (state->delta > 0) {
        if (state->mode == 4)
            state->pos_x = 0;
    } else if ((s8)state->mode == -1) {
        state->pos_x = 0;
    }
    return state->pos_x;
}

/* effect_state_t -> effect_column_state_t. See docs/semantics/effect633e0.json. */
void effect_helper_63838(void)
{
    effect_column_state_t *state;
    u8 *destination_row;
    s32 x;
    u8 *source_row;
    s32 y;
    state = effect_state_55760;
    if (state->mode == 3) {
        fill_cld_count(state->destination, 16000);
        {
            u8 next_mode;
            if (state->delta > 0)
                next_mode = state->mode + 1;
            else
                next_mode = state->mode - 1;
            state->initialized = 0;
            state->mode = next_mode;
        }
    } else {
        destination_row = state->destination;
        source_row = state->source;
        switch (state->mode) {
        case 0:
        {
            if (state->delta > 0 && state->initialized == 1) {
                copy_cld_count(destination_row, source_row, 16000);
                state->initialized = 2;
            }
            y = 0;
            for (; y < 200; ++y) {
                for (x = 0; x < state->field_0c; ++x) {
                    s32 source_x;
                    s32 destination_x = state->field_14 + x;
                    source_x = state->field_10 + state->table[state->width - x];
                    destination_row[destination_x] = source_row[source_x];
                }
                if (state->delta > 0) {
                    for (x = state->field_0c; x < abs32_inline(state->delta) + state->field_0c; ++x) {
                        if (state->field_14 + x < 320)
                            destination_row[state->field_14 + x] = 0;
                    }
                } else {
                    for (x = -1; x < abs32_inline(state->delta) - 1; ++x)
                        destination_row[state->field_14 - x] = source_row[state->field_14 - x];
                }
                source_row += 320;
                destination_row += 320;
            }
            break;
        }
        case 1:
        {
            y = 0;
            for (; y < 200; ++y) {
                for (x = state->field_0c; x < state->width; ++x) {
                    s32 source_x;
                    s32 destination_x = state->field_14 + x;
                    source_x = min32(319, state->field_10 + state->table[state->width + x]);
                    if (source_row[source_x] == 0) {
                        if (x <= 0)
                            source_x = destination_x;
                        else
                            source_x = state->field_10 - state->table[state->width + x] - 1;
                    }
                    destination_row[destination_x] = source_row[source_x];
                }
                if (state->delta > 0) {
                    for (x = state->width; x < abs32_inline(state->delta) + state->width; ++x)
                        destination_row[state->field_14 + x] = 0;
                } else if (state->width < state->field_14) {
                    for (x = -state->width - abs32_inline(state->delta); x < state->field_0c; ++x)
                        destination_row[state->field_14 + x] = source_row[state->field_14 + x];
                }
                source_row += 320;
                destination_row += 320;
            }
            break;
        }
        case 2:
        {
            y = 0;
            while (y < 200) {
                for (x = state->field_0c; x < state->width; ++x) {
                    s32 source_x;
                    s32 destination_x;
                    source_x = state->field_10 + state->table[state->width + x];
                    destination_x = state->field_14 + x;
                    if (source_row[source_x] == 0) {
                        if (x < 0)
                            source_x = destination_x;
                        else
                            source_x = state->field_10 - state->table[state->width + x];
                    }
                    destination_row[destination_x] = source_row[source_x];
                }
                if (state->delta > 0) {
                    for (x = state->width; x < abs32_inline(state->delta) + state->width; ++x)
                        destination_row[state->field_14 + x] = 0;
                }
                source_row += 320;
                destination_row += 320;
                ++y;
            }
            break;
        }
        }
        state->field_14 = state->field_14 - state->delta;
        if (state->delta > 0) {
            if (state->field_14 < state->field_08) {
                state->mode = state->mode + 1;
                state->initialized = 0;
            }
        } else if (state->field_14 > state->field_04) {
            state->mode = state->mode - 1;
            state->initialized = 0;
        }
    }
}
