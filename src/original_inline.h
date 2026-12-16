#ifndef PCMAIN_ORIGINAL_INLINE_H
#define PCMAIN_ORIGINAL_INLINE_H
/* ORIGINAL_INLINE protection sequences, INVENTED names; whole sequences under the rule of 2026-10-23 (AGENTS.md).
 * clear_debug_state: 1:083c0..083ed (main). Clears the trap and resume flags, DR0-DR3, DR6 and DR7. Besides PUSHFD/POPFD and the DR moves it
 * has AND EAX,0FFFF1FF0h in full width, which Watcom C always narrows to AND AX. */
void clear_debug_state(void);
#pragma aux clear_debug_state = \
    "pushfd" \
    "pop eax" \
    "and eax,0fffefeffh" \
    "push eax" \
    "popfd" \
    "xor eax,eax" \
    "mov dr0,eax" \
    "mov dr1,eax" \
    "mov dr2,eax" \
    "mov dr3,eax" \
    "mov eax,dr6" \
    "and eax,0ffff1ff0h" \
    "mov dr6,eax" \
    "mov eax,dr7" \
    "and eax,0de00h" \
    "mov dr7,eax" \
    modify exact [eax]
/* watch_bios_tick: the same 61 bytes at 1:08447..08484 (PcMain) and 1:34e10..34e4d (load_world). Sets a debug watch on ADDRESS (the BIOS
 * tick at 46Ch, passed by C), waits for two ticks with STI and removes the watch. MOV EAX,0 is never selected by Watcom C
 * (docs/COMPILER.md). */
void watch_bios_tick(u32 address);
#pragma aux watch_bios_tick = \
    "mov dr0,eax" \
    "mov eax,dr7" \
    "or eax,30003h" \
    "mov dr7,eax" \
    "sti" \
    "mov esi,46ch" \
    "mov ah,[esi]" \
    "first_tick:" \
    "mov al,[esi]" \
    "cmp ah,al" \
    "je short first_tick" \
    "sti" \
    "mov esi,46ch" \
    "mov ah,[esi]" \
    "second_tick:" \
    "mov al,[esi]" \
    "cmp ah,al" \
    "je short second_tick" \
    "mov eax,0" \
    "mov dr0,eax" \
    "mov eax,dr7" \
    "and eax,0de00h" \
    "mov dr7,eax" \
    parm [eax] modify exact [eax esi]
#endif
